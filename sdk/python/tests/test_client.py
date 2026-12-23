"""Tests for the sync + async clients. Uses respx to mock the httpx transport."""
import httpx
import pytest
import respx

from confida_integra import (
    AsyncClient,
    AuthError,
    Client,
    NotFoundError,
    RateLimitError,
)

BASE = "https://host"
TOKEN = "cnf_v1_deadbeefcafef00d-secret"


def _page(items, page=1, total_pages=1, total=None):
    return {
        "data": items,
        "pagination": {"page": page, "per_page": 100,
                       "total_items": total if total is not None else len(items),
                       "total_pages": total_pages},
        "links": {"self": "", "first": "", "last": "", "prev": None, "next": None},
        "generated_at": "2026-06-09T00:00:00Z",
    }


def _node(i):
    return {"id": i, "source_system": "a", "destination_system": "b",
            "protocol": "rest-json → sql", "environment": "production",
            "status": "active", "source": "proxmox", "extra": {"criticality": "high"}}


@respx.mock
def test_token_required():
    with pytest.raises(ValueError):
        Client(BASE, token="")


@respx.mock
def test_integrations_single_page():
    respx.get(f"{BASE}/api/v1/integrations").mock(
        return_value=httpx.Response(200, json=_page([_node("x1"), _node("x2")]),
                                    headers={"ETag": '"e1"'}))
    with Client(BASE, token=TOKEN) as c:
        out = list(c.integrations(env="production", source="proxmox"))
    assert [i.id for i in out] == ["x1", "x2"]
    assert out[0].criticality == "high"
    # filters forwarded
    req = respx.calls.last.request
    assert "env=production" in str(req.url)
    assert "source=proxmox" in str(req.url)


@respx.mock
def test_integrations_paginates():
    route = respx.get(f"{BASE}/api/v1/integrations")
    route.side_effect = [
        httpx.Response(200, json=_page([_node("a")], page=1, total_pages=2, total=2)),
        httpx.Response(200, json=_page([_node("b")], page=2, total_pages=2, total=2)),
    ]
    with Client(BASE, token=TOKEN) as c:
        out = [i.id for i in c.integrations()]
    assert out == ["a", "b"]


@respx.mock
def test_etag_304_returns_cached():
    route = respx.get(f"{BASE}/api/v1/integrations")
    route.side_effect = [
        httpx.Response(200, json=_page([_node("a")]), headers={"ETag": '"v1"'}),
        httpx.Response(304),
    ]
    with Client(BASE, token=TOKEN) as c:
        first = [i.id for i in c.integrations()]
        second = [i.id for i in c.integrations()]
    assert first == second == ["a"]
    assert respx.calls.last.request.headers.get("If-None-Match") == '"v1"'


@respx.mock
def test_single_and_errors():
    respx.get(f"{BASE}/api/v1/integrations/x1").mock(
        return_value=httpx.Response(200, json={"data": _node("x1"), "generated_at": "t"}))
    respx.get(f"{BASE}/api/v1/integrations/missing").mock(
        return_value=httpx.Response(404, json={"detail": "not found"}))
    with Client(BASE, token=TOKEN) as c:
        assert c.integration("x1").id == "x1"
        with pytest.raises(NotFoundError):
            c.integration("missing")


@respx.mock
def test_auth_and_ratelimit():
    respx.get(f"{BASE}/api/v1/meta").mock(return_value=httpx.Response(401, json={"detail": "bad token"}))
    respx.get(f"{BASE}/api/v1/stats").mock(return_value=httpx.Response(429, json={"detail": "slow down"}))
    with Client(BASE, token=TOKEN) as c:
        with pytest.raises(AuthError):
            c.meta()
        with pytest.raises(RateLimitError):
            c.stats()


@respx.mock
def test_stats_and_meta():
    respx.get(f"{BASE}/api/v1/stats").mock(return_value=httpx.Response(
        200, json={"data": {"total_integrations": 3, "total_systems": 2,
                            "by_status": {"active": 3}}, "generated_at": "t"}))
    respx.get(f"{BASE}/api/v1/meta").mock(return_value=httpx.Response(
        200, json={"api_version": "1.0", "schema_version": 10,
                   "product_version": "0.9.6", "data_source": "live", "node_count": 3}))
    with Client(BASE, token=TOKEN) as c:
        assert c.stats().total_integrations == 3
        assert c.meta().product_version == "0.9.6"


@respx.mock
async def test_async_client():
    respx.get(f"{BASE}/api/v1/integrations").mock(
        return_value=httpx.Response(200, json=_page([_node("z")])))
    async with AsyncClient(BASE, token=TOKEN) as c:
        out = [i.id async for i in c.integrations()]
    assert out == ["z"]


# ── systems, paging, missing, user agent, Retry-After ────────────────────────

_SYSTEMS = [
    {"name": "Peppi", "source": "openshift", "inbound_count": 2, "outbound_count": 1},
    {"name": "SAP ERP", "source": "openshift", "inbound_count": 0, "outbound_count": 3},
]


@respx.mock
def test_systems_list():
    respx.get(f"{BASE}/api/v1/systems").mock(
        return_value=httpx.Response(200, json={"data": _SYSTEMS, "generated_at": "t"}))
    with Client(BASE, token=TOKEN) as c:
        out = c.systems()
    assert [s.name for s in out] == ["Peppi", "SAP ERP"]
    assert out[1].outbound_count == 3
    assert out[0].inbound_ids == []  # the list endpoint carries counts only


@respx.mock
def test_system_detail_escapes_the_name():
    route = respx.get(f"{BASE}/api/v1/systems/SAP%20ERP%3F").mock(
        return_value=httpx.Response(200, json={"data": {
            "name": "SAP ERP?", "source": "openshift", "environments": ["production"],
            "inbound_count": 0, "outbound_count": 1,
            "inbound_ids": [], "outbound_ids": ["x1"]}, "generated_at": "t"}))
    with Client(BASE, token=TOKEN) as c:
        s = c.system("SAP ERP?")
    assert route.called
    assert s.outbound_ids == ["x1"]
    assert s.environments == ["production"]


@respx.mock
def test_system_not_found():
    respx.get(f"{BASE}/api/v1/systems/nope").mock(
        return_value=httpx.Response(404, json={"detail": "System not found"}))
    with Client(BASE, token=TOKEN) as c:
        with pytest.raises(NotFoundError):
            c.system("nope")


@respx.mock
def test_integrations_page_reports_totals_and_forwards_missing():
    respx.get(f"{BASE}/api/v1/integrations").mock(
        return_value=httpx.Response(200, json=_page([_node("a")], page=2, total_pages=3, total=51)))
    with Client(BASE, token=TOKEN) as c:
        p = c.integrations_page(page=2, missing=True, per_page=25)
    assert [i.id for i in p.items] == ["a"]
    assert (p.page, p.total_pages, p.total_items) == (2, 3, 51)
    url = str(respx.calls.last.request.url)
    assert "missing=true" in url and "page=2" in url and "per_page=25" in url


@respx.mock
def test_missing_false_is_sent_not_dropped():
    respx.get(f"{BASE}/api/v1/integrations").mock(
        return_value=httpx.Response(200, json=_page([])))
    with Client(BASE, token=TOKEN) as c:
        list(c.integrations(missing=False))
    assert "missing=false" in str(respx.calls.last.request.url)


@respx.mock
def test_user_agent_default_and_override():
    respx.get(f"{BASE}/api/v1/stats").mock(return_value=httpx.Response(
        200, json={"data": {"total_integrations": 0}, "generated_at": "t"}))
    with Client(BASE, token=TOKEN) as c:
        c.stats()
    assert respx.calls.last.request.headers["User-Agent"].startswith("confida-integra-client/")
    with Client(BASE, token=TOKEN, user_agent="confida-integra-mcp/0.1.0") as c:
        c.stats()
    assert respx.calls.last.request.headers["User-Agent"] == "confida-integra-mcp/0.1.0"


@respx.mock
def test_rate_limit_carries_retry_after():
    respx.get(f"{BASE}/api/v1/stats").mock(return_value=httpx.Response(
        429, json={"detail": "slow down"}, headers={"Retry-After": "7"}))
    respx.get(f"{BASE}/api/v1/meta").mock(return_value=httpx.Response(429))
    with Client(BASE, token=TOKEN) as c:
        with pytest.raises(RateLimitError) as ei:
            c.stats()
        assert ei.value.retry_after == 7.0
        with pytest.raises(RateLimitError) as ei:
            c.meta()
        assert ei.value.retry_after is None


@respx.mock
async def test_async_systems_and_page():
    respx.get(f"{BASE}/api/v1/systems").mock(
        return_value=httpx.Response(200, json={"data": _SYSTEMS, "generated_at": "t"}))
    respx.get(f"{BASE}/api/v1/systems/Peppi").mock(
        return_value=httpx.Response(200, json={"data": {"name": "Peppi", "inbound_ids": ["a", "b"]},
                                               "generated_at": "t"}))
    respx.get(f"{BASE}/api/v1/integrations").mock(
        return_value=httpx.Response(200, json=_page([_node("a")], total=1)))
    async with AsyncClient(BASE, token=TOKEN) as c:
        assert len(await c.systems()) == 2
        assert (await c.system("Peppi")).inbound_ids == ["a", "b"]
        assert (await c.integrations_page()).total_items == 1


# ── API 1.1: search, standalone systems, dependencies ───────────────────────

@respx.mock
def test_q_is_forwarded_to_integrations_and_systems():
    respx.get(f"{BASE}/api/v1/integrations").mock(
        return_value=httpx.Response(200, json=_page([_node("x1")])))
    respx.get(f"{BASE}/api/v1/systems").mock(return_value=httpx.Response(200, json={
        "data": [{"name": "Lonely VM", "source": "proxmox", "inbound_count": 0,
                  "outbound_count": 0, "standalone": True}], "generated_at": "t"}))
    with Client(BASE, token=TOKEN) as c:
        list(c.integrations(q="student register"))
        assert respx.calls.last.request.url.params["q"] == "student register"
        systems = c.systems(q="lonely", include_standalone=True)
        params = respx.calls.last.request.url.params
        assert params["q"] == "lonely" and params["include"] == "standalone"
        assert systems[0].standalone is True
        c.systems()
        assert "include" not in respx.calls.last.request.url.params


def _deps():
    return {"data": {"root": "Student Register", "direction": "downstream", "depth": 2,
                     "levels": [
                         {"depth": 1, "systems": ["Moodle", "Peppi"], "integration_ids": ["a", "b"],
                          "integrations": [_node("a"), _node("b")]},
                         {"depth": 2, "systems": ["Data Warehouse"], "integration_ids": ["c"]}],
                     "truncated": True},
            "generated_at": "2026-12-23T00:00:00Z"}


@respx.mock
def test_dependencies():
    route = respx.get(f"{BASE}/api/v1/systems/Student%20Register/dependencies").mock(
        return_value=httpx.Response(200, json=_deps()))
    with Client(BASE, token=TOKEN) as c:
        d = c.dependencies("Student Register", direction="downstream", depth=2,
                           env=["production", "qa"], status="active",
                           fields=["id", "extra.criticality"])
    assert route.called
    url = str(respx.calls.last.request.url)
    for part in ("direction=downstream", "depth=2", "env=production", "env=qa",
                 "status=active", "fields=id%2Cextra.criticality"):
        assert part in url
    assert d.root == "Student Register" and d.truncated and d.depth == 2
    assert d.systems == ["Moodle", "Peppi", "Data Warehouse"]
    assert d.levels[0].integration_ids == ["a", "b"]
    assert d.levels[0].integrations[1].id == "b" and d.levels[1].integrations == []


@respx.mock
def test_dependencies_unknown_system():
    respx.get(f"{BASE}/api/v1/systems/nope/dependencies").mock(
        return_value=httpx.Response(404, json={"detail": "System not found"}))
    with Client(BASE, token=TOKEN) as c, pytest.raises(NotFoundError):
        c.dependencies("nope")


@pytest.mark.asyncio
async def test_async_dependencies():
    with respx.mock:
        respx.get(f"{BASE}/api/v1/systems/Peppi/dependencies").mock(
            return_value=httpx.Response(200, json=_deps()))
        async with AsyncClient(BASE, token=TOKEN) as c:
            d = await c.dependencies("Peppi", direction="both")
        assert "direction=both" in str(respx.calls.last.request.url) and len(d.levels) == 2
