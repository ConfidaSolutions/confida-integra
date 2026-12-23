"""Sync and async clients for the Confida Integra northbound API."""
from __future__ import annotations

import ssl
from typing import Any, AsyncIterator, Iterator, Optional, Union
from urllib.parse import quote

import httpx

from .exceptions import raise_for_status
from .models import Dependencies, Integration, Meta, Page, Stats, System

_DEFAULT_TIMEOUT = 30.0
_VERSION = "0.1.0"
DEFAULT_USER_AGENT = f"confida-integra-client/{_VERSION}"

# What httpx accepts for `verify`: a bool, or an SSLContext built for an
# internal CA (``ssl.create_default_context(cafile=...)``).
Verify = Union[bool, ssl.SSLContext]


def _prepare_params(filters: dict[str, Any]) -> dict[str, Any]:
    """Translate keyword filters into northbound API query parameters."""
    params: dict[str, Any] = {}
    for key in ("env", "status", "criticality"):
        v = filters.get(key)
        if v is None:
            continue
        params[key] = list(v) if isinstance(v, (list, tuple, set)) else [v]
    for key in ("source", "system", "team", "q"):
        if filters.get(key):
            params[key] = filters[key]
    missing = filters.get("missing")
    if missing is not None:
        params["missing"] = "true" if missing else "false"
    fields = filters.get("fields")
    if fields:
        params["fields"] = ",".join(fields) if isinstance(fields, (list, tuple)) else fields
    us = filters.get("updated_since")
    if us is not None:
        params["updated_since"] = us.isoformat() if hasattr(us, "isoformat") else us
    if filters.get("per_page"):
        params["per_page"] = filters["per_page"]
    if filters.get("page"):
        params["page"] = filters["page"]
    return params


def _systems_params(q: Optional[str], include_standalone: bool) -> dict[str, Any]:
    params: dict[str, Any] = {}
    if q:
        params["q"] = q
    if include_standalone:
        params["include"] = "standalone"
    return params


def _dependency_params(direction: str, depth: int, env: Any, status: Any,
                       fields: Any) -> dict[str, Any]:
    params = _prepare_params({"env": env, "status": status, "fields": fields})
    params["direction"] = direction
    params["depth"] = depth
    return params


def _cache_key(path: str, params: dict[str, Any]) -> str:
    return path + "?" + str(sorted(params.items()))


def _detail(resp: httpx.Response) -> str:
    try:
        body = resp.json()
        if isinstance(body, dict):
            return body.get("detail") or body.get("error") or body.get("message") or ""
    except Exception:
        pass
    return ""


def _retry_after(resp: httpx.Response) -> float | None:
    """The ``Retry-After`` header in seconds. The HTTP-date form is not used by
    the API, so anything that is not a number reads as absent."""
    value = resp.headers.get("Retry-After")
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None


def _system_path(name: str) -> str:
    # Every character is escaped, so a name with spaces, '?' or '#' reaches the
    # server intact. A name containing '/' still cannot be fetched individually:
    # the server decodes %2F before routing. Use systems() for those.
    return "/api/v1/systems/" + quote(name, safe="")


class _Base:
    def __init__(self, base_url: str, token: str, *, verify: Verify = True,
                 timeout: float = _DEFAULT_TIMEOUT, user_agent: str = DEFAULT_USER_AGENT):
        if not token:
            raise ValueError("an API token is required")
        self._base_url = base_url.rstrip("/")
        self._headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "User-Agent": user_agent or DEFAULT_USER_AGENT,
        }
        self._verify = verify
        self._timeout = timeout
        self._etag: dict[str, tuple[str, Any]] = {}

    def _before(self, path: str, params: dict[str, Any]) -> tuple[str, dict[str, str]]:
        key = _cache_key(path, params)
        cached = self._etag.get(key)
        return key, ({"If-None-Match": cached[0]} if cached else {})

    def _after(self, key: str, resp: httpx.Response) -> Any:
        cached = self._etag.get(key)
        if resp.status_code == 304 and cached:
            return cached[1]
        raise_for_status(resp.status_code, _detail(resp), _retry_after(resp))
        body = resp.json()
        etag = resp.headers.get("ETag")
        if etag:
            self._etag[key] = (etag, body)
        return body


class Client(_Base):
    """Synchronous client.

    >>> with Client("https://host", token="cnf_v1_...") as c:
    ...     for i in c.integrations(env="production", source="proxmox"):
    ...         print(i.id, i.source_system, "->", i.destination_system)
    """

    def __init__(self, base_url: str, token: str, **kw: Any):
        super().__init__(base_url, token, **kw)
        self._client = httpx.Client(base_url=self._base_url, headers=self._headers,
                                    verify=self._verify, timeout=self._timeout)

    def __enter__(self) -> "Client":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        params = params or {}
        key, headers = self._before(path, params)
        resp = self._client.get(path, params=params, headers=headers)
        return self._after(key, resp)

    def integrations(self, **filters: Any) -> Iterator[Integration]:
        """Yield every integration matching the filters, auto-paginating."""
        params = _prepare_params(filters)
        page = params.get("page", 1)
        while True:
            params["page"] = page
            env = self._get("/api/v1/integrations", params)
            for item in env.get("data", []):
                yield Integration.from_dict(item)
            pg = env.get("pagination", {})
            if page >= pg.get("total_pages", page):
                break
            page += 1

    def integrations_page(self, page: int = 1, **filters: Any) -> Page:
        """One page of integrations, with the totals the API reported."""
        params = _prepare_params({**filters, "page": page})
        return Page.from_envelope(self._get("/api/v1/integrations", params))

    def integration(self, integration_id: str) -> Integration:
        env = self._get(f"/api/v1/integrations/{quote(integration_id, safe='')}")
        return Integration.from_dict(env["data"])

    def systems(self, *, q: Optional[str] = None,
                include_standalone: bool = False) -> list[System]:
        """Every system that appears as a source or destination of an integration.

        ``q`` keeps the systems whose name contains every word of it, and
        ``include_standalone`` adds systems no integration touches. Both need
        API 1.1; an older server ignores them."""
        env = self._get("/api/v1/systems", _systems_params(q, include_standalone))
        return [System.from_dict(s) for s in env.get("data", [])]

    def system(self, name: str) -> System:
        """One system, with the ids of its inbound and outbound integrations.

        The name match is case-insensitive. Raises NotFoundError when no
        integration names it."""
        return System.from_dict(self._get(_system_path(name))["data"])

    def dependencies(self, name: str, *, direction: str = "downstream", depth: int = 1,
                     env: Any = None, status: Any = None, fields: Any = None) -> Dependencies:
        """The systems ``name`` feeds (``downstream``), depends on (``upstream``)
        or ``both``, up to ``depth`` hops (1-5). Needs API 1.1.

        Deprecated integrations are not walked unless ``status`` names them.
        Pass ``fields`` to get the integration records as well as their ids."""
        return Dependencies.from_envelope(self._get(
            _system_path(name) + "/dependencies",
            _dependency_params(direction, depth, env, status, fields)))

    def stats(self) -> Stats:
        return Stats.from_dict(self._get("/api/v1/stats")["data"])

    def meta(self) -> Meta:
        return Meta.from_dict(self._get("/api/v1/meta"))


class AsyncClient(_Base):
    """Asynchronous client (same surface as :class:`Client`)."""

    def __init__(self, base_url: str, token: str, **kw: Any):
        super().__init__(base_url, token, **kw)
        self._client = httpx.AsyncClient(base_url=self._base_url, headers=self._headers,
                                         verify=self._verify, timeout=self._timeout)

    async def __aenter__(self) -> "AsyncClient":
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        params = params or {}
        key, headers = self._before(path, params)
        resp = await self._client.get(path, params=params, headers=headers)
        return self._after(key, resp)

    async def integrations(self, **filters: Any) -> AsyncIterator[Integration]:
        params = _prepare_params(filters)
        page = params.get("page", 1)
        while True:
            params["page"] = page
            env = await self._get("/api/v1/integrations", params)
            for item in env.get("data", []):
                yield Integration.from_dict(item)
            pg = env.get("pagination", {})
            if page >= pg.get("total_pages", page):
                break
            page += 1

    async def integrations_page(self, page: int = 1, **filters: Any) -> Page:
        params = _prepare_params({**filters, "page": page})
        return Page.from_envelope(await self._get("/api/v1/integrations", params))

    async def integration(self, integration_id: str) -> Integration:
        env = await self._get(f"/api/v1/integrations/{quote(integration_id, safe='')}")
        return Integration.from_dict(env["data"])

    async def systems(self, *, q: Optional[str] = None,
                      include_standalone: bool = False) -> list[System]:
        env = await self._get("/api/v1/systems", _systems_params(q, include_standalone))
        return [System.from_dict(s) for s in env.get("data", [])]

    async def system(self, name: str) -> System:
        return System.from_dict((await self._get(_system_path(name)))["data"])

    async def dependencies(self, name: str, *, direction: str = "downstream", depth: int = 1,
                           env: Any = None, status: Any = None,
                           fields: Any = None) -> Dependencies:
        return Dependencies.from_envelope(await self._get(
            _system_path(name) + "/dependencies",
            _dependency_params(direction, depth, env, status, fields)))

    async def stats(self) -> Stats:
        return Stats.from_dict((await self._get("/api/v1/stats"))["data"])

    async def meta(self) -> Meta:
        return Meta.from_dict(await self._get("/api/v1/meta"))
