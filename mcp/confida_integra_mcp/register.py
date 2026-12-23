"""The adapter's logic over the northbound API, independent of MCP wiring.

Every API failure becomes a ``ToolError`` with a message a model can act on
("call find_systems first", "the token was rejected"), never a stack trace.
Tokens and headers never appear in a message.
"""
from __future__ import annotations

import time
from typing import Any, Awaitable, Callable, Optional, TypeVar

import anyio
import httpx
from confida_integra import (
    APIError,
    AsyncClient,
    AuthError,
    NotFoundError,
    RateLimitError,
)
from mcp.server.mcpserver.exceptions import ToolError

from . import USER_AGENT
from .config import Config
from .graph import Direction, Level, traverse, trim
from .models import (
    Dependencies,
    DependencyLevel,
    IntegrationDetail,
    IntegrationList,
    IntegrationSummary,
    Overview,
    RegisterInfo,
    SystemMatches,
    SystemSummary,
    SystemView,
)
from .records import (
    COMPACT_FIELDS,
    COMPACT_FIELDS_1_1,
    compact,
    full,
    importance,
    matches_query,
    searchable,
)

T = TypeVar("T")

PAGE_SIZE = 25
META_TTL_S = 60.0
RETRY_AFTER_DEFAULT_S = 5.0
RETRY_AFTER_CAP_S = 30.0
DEMO_NOTICE = (
    "DEMO DATA: this Integra instance is serving {kind} data, not a real integration "
    "register. Do not present these systems or integrations as the organisation's own."
)


class Register:
    def __init__(self, cfg: Config, *,
                 sleep: Callable[[float], Awaitable[None]] = anyio.sleep,
                 clock: Callable[[], float] = time.monotonic):
        self.cfg = cfg
        self._sleep = sleep
        self._clock = clock
        self._client: Optional[AsyncClient] = None
        self._meta: Optional[tuple[float, RegisterInfo]] = None

    # ── plumbing ────────────────────────────────────────────────────────────

    def _api(self) -> AsyncClient:
        # Created on first use, inside the server's event loop.
        if self._client is None:
            self._client = AsyncClient(self.cfg.url, self.cfg.token,
                                       verify=self.cfg.verify(), user_agent=USER_AGENT)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _call(self, fn: Callable[[], Awaitable[T]]) -> T:
        """Run one API call, retrying a 429 once and translating failures."""
        for attempt in (1, 2):
            try:
                return await fn()
            except RateLimitError as e:
                wait = min(e.retry_after if e.retry_after is not None else RETRY_AFTER_DEFAULT_S,
                           RETRY_AFTER_CAP_S)
                if attempt == 1:
                    await self._sleep(wait)
                    continue
                raise ToolError(
                    f"Integra's API rate limit for this token is exhausted. Try again in about "
                    f"{int(wait) or 1} seconds, and ask for fewer or narrower results.") from None
            except AuthError:
                raise ToolError(
                    "Integra rejected the API token (HTTP 401). It may have expired or been "
                    "revoked. The user needs a new token from the Integra admin.") from None
            except NotFoundError:
                raise
            except APIError as e:
                if e.status_code == 402:
                    raise ToolError("Integra's licence does not allow this request: "
                                    f"{e.message or 'licence expired or feature not included'}.") from None
                if e.status_code == 400:
                    raise ToolError(f"Integra refused the request as invalid: {e.message}") from None
                raise ToolError(f"Integra answered HTTP {e.status_code}"
                                + (f": {e.message}" if e.message else ".")) from None
            except httpx.TimeoutException:
                raise ToolError(f"Integra at {self.cfg.url} did not answer in time.") from None
            except httpx.TransportError as e:
                raise ToolError(f"Integra is not reachable at {self.cfg.url} "
                                f"({type(e).__name__}).") from None
        raise AssertionError("unreachable")  # pragma: no cover

    async def info(self) -> RegisterInfo:
        """Where the data comes from; cached for a minute."""
        now = self._clock()
        if self._meta and now - self._meta[0] < META_TTL_S:
            return self._meta[1]
        m = await self._call(lambda: self._api().meta())
        kind = m.data_source or "unknown"
        info = RegisterInfo(
            notice=None if kind == "live" else DEMO_NOTICE.format(kind=kind),
            data_source=kind,
            generated_at=m.generated_at,
            product_version=m.product_version,
            api_version=m.api_version,
        )
        self._meta = (now, info)
        return info

    async def _has(self, major: int, minor: int) -> bool:
        """Whether the server's API is at least this version (from the cached /meta).

        API 1.1 added search, dotted field names, standalone systems and the
        dependencies endpoint; against 1.0 the adapter does that work itself."""
        try:
            got = tuple(int(p) for p in (await self.info()).api_version.split(".")[:2])
        except (ValueError, AttributeError):
            return False
        return got >= (major, minor)

    async def _fields(self) -> list[str]:
        return list(COMPACT_FIELDS_1_1 if await self._has(1, 1) else COMPACT_FIELDS)

    async def _systems(self) -> list[SystemSummary]:
        # From 1.1 the register's systems without integrations are listed too,
        # so "is there a system called X" gets a true answer.
        standalone = await self._has(1, 1)
        systems = await self._call(lambda: self._api().systems(include_standalone=standalone))
        # The list endpoint carries no environments; None says "not known"
        # rather than an empty list a model would read as "none".
        return [SystemSummary(name=s.name, environments=list(s.environments) or None,
                              inbound_count=s.inbound_count, outbound_count=s.outbound_count)
                for s in systems]

    async def _all(self, **filters: Any) -> list[dict[str, Any]]:
        """Every integration matching the filters, as raw dicts with the compact fields."""
        fields = await self._fields()

        async def fetch() -> list[dict[str, Any]]:
            return [i.raw async for i in self._api().integrations(fields=fields, **filters)]
        return await self._call(fetch)

    def _summary(self, node: dict[str, Any]) -> IntegrationSummary:
        return IntegrationSummary(**compact(node, personal=self.cfg.personal_data))

    async def _resolve(self, name: str) -> SystemSummary:
        """The system with this exact name (case-insensitive), or a helpful error."""
        systems = await self._systems()
        want = name.strip().casefold()
        for s in systems:
            if s.name.casefold() == want:
                return s
        close = _rank(systems, name)[:5]
        hint = (" Closest names: " + ", ".join(repr(s.name) for s in close) + ".") if close else ""
        raise ToolError(f"No system is named {name!r} in the register.{hint} "
                        "Call find_systems to look up the exact name.")

    # ── tools ───────────────────────────────────────────────────────────────

    async def overview(self) -> Overview:
        info = await self.info()
        st = await self._call(lambda: self._api().stats())
        return Overview(provenance=info, total_integrations=st.total_integrations,
                        total_systems=st.total_systems, by_status=st.by_status,
                        by_environment=st.by_environment, by_criticality=st.by_criticality,
                        by_source=st.by_source)

    async def find_systems(self, query: str, limit: int) -> SystemMatches:
        info = await self.info()
        limit = max(1, min(limit, self.cfg.max_items))
        ranked = _rank(await self._systems(), query)
        shown = ranked[:limit]
        hint = None
        if not ranked:
            hint = ("No system name contains every word of the query. Try a shorter or "
                    "different word, or call find_systems with an empty query to see the "
                    "most connected systems.")
        elif len(ranked) > limit:
            hint = f"{len(ranked)} systems match; showing {limit}. Add a word to narrow the query."
        return SystemMatches(provenance=info, query=query, total_matches=len(ranked),
                             systems=shown, truncated=len(ranked) > limit, hint=hint)

    async def get_system(self, name: str, env: Optional[list[str]]) -> SystemView:
        info = await self.info()
        system = await self._resolve(name)
        nodes = await self._all(system=system.name, env=env or None)
        system = system.model_copy(update={
            "environments": sorted({n.get("environment") or "" for n in nodes} - {""})})
        want = system.name.casefold()
        summaries = sorted((self._summary(n) for n in nodes), key=lambda s: importance(s.model_dump()))
        limit = self.cfg.max_items
        shown = summaries[:limit]
        inbound = [s for s in shown if s.destination_system.casefold() == want]
        outbound = [s for s in shown if s.source_system.casefold() == want and s not in inbound]
        truncated = len(summaries) > limit
        hint = None
        if truncated:
            hint = (f"{system.name} has {len(summaries)} integrations; showing the {limit} most "
                    "critical. Use list_integrations with system="
                    f"{system.name!r} and env, criticality or status to page through the rest.")
        return SystemView(provenance=info, system=system, inbound=inbound, outbound=outbound,
                          truncated=truncated, hint=hint)

    async def list_integrations(self, *, query: Optional[str], page: int,
                                **filters: Any) -> IntegrationList:
        info = await self.info()
        filters = {k: v for k, v in filters.items() if v not in (None, [], "")}
        size = min(PAGE_SIZE, self.cfg.max_items)

        fields = await self._fields()
        searching = bool(query and query.strip())
        if searching and await self._has(1, 1):
            filters["q"] = query.strip()
            searching = False

        if searching:
            # API 1.0 has no free-text search: fetch the filtered set and
            # match and page it here.
            nodes = [n for n in await self._all(**filters) if matches_query(searchable(n), query)]
            total = len(nodes)
            total_pages = max(1, -(-total // size))
            items = nodes[(page - 1) * size: page * size]
        else:
            p = await self._call(lambda: self._api().integrations_page(
                page=page, per_page=size, fields=fields, **filters))
            total, total_pages = p.total_items, p.total_pages
            items = [i.raw for i in p.items]

        hint = None
        if total == 0:
            hint = ("Nothing matches. Remove a filter, or check system names with find_systems "
                    "(the system filter needs the exact name).")
        elif page > total_pages:
            hint = f"There are only {total_pages} pages."
        elif page < total_pages:
            hint = f"Page {page} of {total_pages}; call again with page={page + 1} for more."
        return IntegrationList(provenance=info, page=page, total_pages=total_pages,
                               total_items=total, integrations=[self._summary(n) for n in items],
                               hint=hint)

    async def get_integration(self, integration_id: str) -> IntegrationDetail:
        info = await self.info()
        try:
            node = await self._call(lambda: self._api().integration(integration_id.strip()))
        except NotFoundError:
            raise ToolError(f"No integration has the id {integration_id!r}. Ids come from the "
                            "results of list_integrations, get_system or dependencies.") from None
        return IntegrationDetail(provenance=info,
                                 integration=full(node.raw, personal=self.cfg.personal_data))

    async def dependencies(self, system: str, direction: Direction, depth: int,
                           env: Optional[list[str]], include_deprecated: bool) -> Dependencies:
        info = await self.info()
        root = await self._resolve(system)
        by_importance = lambda n: importance(compact(n, personal=True))  # noqa: E731
        if await self._has(1, 1):
            fields = await self._fields()
            status = ["active", "stale", "deprecated"] if include_deprecated else None
            try:
                d = await self._call(lambda: self._api().dependencies(
                    root.name, direction=direction, depth=depth, env=env or None,
                    status=status, fields=fields))
            except NotFoundError:
                raise ToolError(f"No system is named {root.name!r} in the register. "
                                "Call find_systems to look up the exact name.") from None
            walked = [Level(depth=lv.depth, systems=lv.systems,
                            integrations=sorted((i.raw for i in lv.integrations),
                                                key=by_importance))
                      for lv in d.levels]
            t = trim(walked, root.name, self.cfg.max_items, d.truncated)
        else:
            nodes = await self._all(env=env or None)
            if not include_deprecated:
                nodes = [n for n in nodes if (n.get("status") or "") != "deprecated"]
            nodes.sort(key=by_importance)
            t = traverse(nodes, root.name, direction, depth, self.cfg.max_items)
        levels = [DependencyLevel(depth=lv.depth, systems=lv.systems,
                                  integrations=[self._summary(n) for n in lv.integrations])
                  for lv in t.levels]
        reached = sum(len(lv.systems) for lv in levels)
        hint = None
        if t.truncated:
            hint = (f"Stopped after {t.integration_count} integrations. Narrow with env, a "
                    "smaller depth, or a single direction.")
        elif not levels:
            hint = (f"No {'' if direction == 'both' else direction + ' '}dependencies found for "
                    f"{root.name}" + (" in that environment." if env else "."))
        return Dependencies(provenance=info, root=root.name, direction=direction, depth=depth,
                            systems_reached=reached, levels=levels, truncated=t.truncated,
                            hint=hint)


def _rank(systems: list[SystemSummary], query: str) -> list[SystemSummary]:
    """Systems whose name contains every word of the query, best first.

    Exact name, then prefix, then a word starting with the query, then any
    substring; ties broken by how connected the system is. An empty query
    returns every system, most connected first.
    """
    q = query.strip().casefold()
    words = q.split()

    def score(s: SystemSummary) -> tuple:
        n = s.name.casefold()
        if not q:
            tier = 0
        elif n == q:
            tier = 0
        elif n.startswith(q):
            tier = 1
        elif any(part.startswith(words[0]) for part in _parts(n)):
            tier = 2
        else:
            tier = 3
        return (tier, -(s.inbound_count + s.outbound_count), n)

    hits = [s for s in systems if all(w in s.name.casefold() for w in words)]
    return sorted(hits, key=score)


def _parts(name: str) -> list[str]:
    for sep in "-_./()":
        name = name.replace(sep, " ")
    return name.split()
