import httpx
import pytest
import respx
from mcp.server.mcpserver.exceptions import ToolError

from confida_integra_mcp.config import Config
from confida_integra_mcp.register import Register

from conftest import BASE, TOKEN


# ── provenance ───────────────────────────────────────────────────────────────

async def test_live_data_has_no_notice(fake, register):
    o = await register.overview()
    assert o.provenance.data_source == "live" and o.provenance.notice is None
    assert o.total_integrations == 9
    assert o.by_status["deprecated"] == 1


async def test_demo_data_carries_the_notice(fake, register):
    fake.data_source = "mock_openshift"
    o = await register.overview()
    assert o.provenance.notice and "DEMO DATA" in o.provenance.notice
    assert "mock_openshift" in o.provenance.notice


async def test_meta_is_cached_for_a_minute(fake, cfg, sleeps):
    now = [1000.0]
    r = Register(cfg, sleep=sleeps, clock=lambda: now[0])
    await r.overview()
    await r.overview()
    assert fake.calls.count("meta") == 1
    now[0] += 61
    await r.overview()
    assert fake.calls.count("meta") == 2


# ── find_systems ─────────────────────────────────────────────────────────────

async def test_find_ranks_exact_then_prefix_then_word(fake, register):
    r = await register.find_systems("peppi", 20)
    assert r.systems[0].name == "Peppi"
    assert r.systems[0].environments is None      # not known from the list endpoint
    r = await register.find_systems("SAP", 20)
    assert {s.name for s in r.systems} == {"SAP ERP", "sap-hr"}
    r = await register.find_systems("register", 20)
    assert [s.name for s in r.systems] == ["Student Register"]


async def test_find_needs_every_word(fake, register):
    r = await register.find_systems("data warehouse", 20)
    assert [s.name for s in r.systems] == ["Data Warehouse"]
    r = await register.find_systems("data peppi", 20)
    assert r.total_matches == 0 and r.hint


async def test_find_empty_query_lists_most_connected_first(fake, register):
    r = await register.find_systems("", 3)
    assert r.systems[0].name == "Peppi"           # 5 integrations
    assert r.truncated and r.total_matches == 8 and "showing 3" in r.hint


async def test_find_limit_is_capped_by_max_items(fake, sleeps):
    r = Register(Config(url=BASE, token=TOKEN, max_items=2), sleep=sleeps)
    assert len((await r.find_systems("", 100)).systems) == 2


# ── get_system ───────────────────────────────────────────────────────────────

async def test_get_system_splits_inbound_and_outbound(fake, register):
    v = await register.get_system("peppi", None)
    assert v.system.name == "Peppi"
    assert v.system.environments == ["production", "qa"]
    assert {s.id for s in v.inbound} == {"i01", "i08"}
    assert {s.id for s in v.outbound} == {"i03", "i09"}
    # Most critical first.
    assert v.inbound[0].id == "i01" and v.inbound[0].criticality == "critical"


async def test_get_system_env_filter(fake, register):
    v = await register.get_system("Peppi", ["qa"])
    assert [s.id for s in v.outbound] == ["i09"] and v.inbound == []
    assert "env=qa" in fake.last_url


async def test_get_system_unknown_suggests_names(fake, register):
    with pytest.raises(ToolError) as ei:
        await register.get_system("SAP", None)
    msg = str(ei.value)
    assert "No system is named 'SAP'" in msg and "'SAP ERP'" in msg and "find_systems" in msg


async def test_get_system_truncates_to_max_items(fake, sleeps):
    r = Register(Config(url=BASE, token=TOKEN, max_items=2), sleep=sleeps)
    v = await r.get_system("Peppi", None)
    assert len(v.inbound) + len(v.outbound) == 2
    assert v.truncated and "has 4 integrations" in v.hint


async def test_get_system_withholds_personal_data(fake, register):
    v = await register.get_system("SAP ERP", None)
    dumped = v.model_dump_json()
    assert "owner@example.org" not in dumped and "Dana Owner" not in dumped


# ── list_integrations ────────────────────────────────────────────────────────

async def test_list_forwards_filters(fake, register):
    r = await register.list_integrations(query=None, page=1, env=["production"],
                                         criticality=["high", "critical"], status=None,
                                         missing=False)
    assert {i.id for i in r.integrations} == {"i01", "i02", "i06"}
    url = fake.last_url
    assert "criticality=high" in url and "criticality=critical" in url and "missing=false" in url
    assert "per_page=25" in url and "fields=" in url


async def test_list_missing_only(fake, register):
    r = await register.list_integrations(query=None, page=1, missing=True)
    assert [i.id for i in r.integrations] == ["i09"]
    assert r.integrations[0].missing_since


async def test_list_query_is_matched_and_paged_locally(fake, sleeps):
    r = Register(Config(url=BASE, token=TOKEN, max_items=2), sleep=sleeps)
    first = await r.list_integrations(query="peppi", page=1)
    assert first.total_items == 4 and first.total_pages == 2 and len(first.integrations) == 2
    assert "page=2" in first.hint
    last = await r.list_integrations(query="peppi", page=2)
    assert [i.id for i in last.integrations] == ["i08", "i09"] and last.hint is None
    beyond = await r.list_integrations(query="peppi", page=9)
    assert beyond.integrations == [] and "only 2 pages" in beyond.hint


async def test_list_query_searches_the_data_model(fake, register):
    r = await register.list_integrations(query="enrolment", page=1)
    assert [i.id for i in r.integrations] == ["i02"]


async def test_list_nothing_found_hints(fake, register):
    r = await register.list_integrations(query=None, page=1, system="SAP")
    assert r.total_items == 0 and "exact name" in r.hint


async def test_list_bad_timestamp_is_reported(fake, register):
    fake.router["integrations"].side_effect = lambda request: httpx.Response(
        400, json={"detail": "Invalid updated_since: 'yesterday'"})
    with pytest.raises(ToolError, match="refused the request as invalid: Invalid updated_since"):
        await register.list_integrations(query=None, page=1, updated_since="yesterday")


# ── get_integration ──────────────────────────────────────────────────────────

async def test_get_integration_full_and_clean(fake, register):
    d = await register.get_integration("i06")
    rec = d.integration
    assert rec["source_system"] == "SAP ERP"
    assert "owner_email" not in rec and "data_owner" not in rec
    assert "contact_email" not in rec["extra"]
    assert "‮" not in rec["description"] and len(rec["description"]) <= 300


async def test_get_integration_personal_data_on(fake, sleeps):
    r = Register(Config(url=BASE, token=TOKEN, personal_data=True), sleep=sleeps)
    rec = (await r.get_integration("i06")).integration
    assert rec["owner_email"] == "owner@example.org"


async def test_get_integration_unknown(fake, register):
    with pytest.raises(ToolError, match="No integration has the id 'nope'"):
        await register.get_integration("nope")


# ── dependencies ─────────────────────────────────────────────────────────────

async def test_downstream_impact(fake, register):
    d = await register.dependencies("student register", "downstream", 2, None, False)
    assert d.root == "Student Register"
    assert [lv.systems for lv in d.levels] == [["Moodle", "Peppi"], ["Data Warehouse"]]
    assert d.systems_reached == 3 and not d.truncated
    # Critical first within a level.
    assert d.levels[0].integrations[0].id == "i01"


async def test_deprecated_skipped_unless_asked(fake, register):
    up = await register.dependencies("Peppi", "upstream", 1, None, False)
    assert up.levels[0].systems == ["Student Register"]
    up = await register.dependencies("Peppi", "upstream", 1, None, True)
    assert up.levels[0].systems == ["Legacy OPS", "Student Register"]


async def test_dependencies_env_and_nothing_found(fake, register):
    d = await register.dependencies("Payroll", "downstream", 3, ["production"], False)
    assert d.levels == [] and "No downstream dependencies found for Payroll" in d.hint


async def test_dependencies_unknown_system(fake, register):
    with pytest.raises(ToolError, match="find_systems"):
        await register.dependencies("Nonexistent", "downstream", 1, None, False)


async def test_dependencies_truncate(fake, sleeps):
    r = Register(Config(url=BASE, token=TOKEN, max_items=1), sleep=sleeps)
    d = await r.dependencies("Student Register", "downstream", 3, None, False)
    assert d.truncated and d.levels[0].integrations[0].id == "i01" and "Stopped after 1" in d.hint


# ── failures ─────────────────────────────────────────────────────────────────

async def test_bad_token(fake, sleeps):
    r = Register(Config(url=BASE, token="cnf_v1_wrong"), sleep=sleeps)
    with pytest.raises(ToolError, match="rejected the API token") as ei:
        await r.overview()
    assert "cnf_v1_wrong" not in str(ei.value)


async def test_rate_limit_retried_once(fake, register, sleeps):
    first = [True]

    def stats(request):
        if first.pop() if first else False:
            return httpx.Response(429, headers={"Retry-After": "3"})
        return fake.stats(request)
    fake.router["stats"].side_effect = stats
    o = await register.overview()
    assert o.total_integrations == 9 and sleeps.calls == [3.0]


async def test_rate_limit_twice_is_reported(fake, register, sleeps):
    fake.router["stats"].side_effect = lambda request: httpx.Response(
        429, headers={"Retry-After": "120"})
    with pytest.raises(ToolError, match="rate limit"):
        await register.overview()
    assert sleeps.calls == [30.0]          # the wait is capped


async def test_licence_refusal(fake, register):
    fake.router["stats"].side_effect = lambda request: httpx.Response(
        402, json={"error": "license_expired"})
    with pytest.raises(ToolError, match="licence does not allow"):
        await register.overview()


async def test_unreachable(cfg, sleeps):
    with respx.mock() as router:
        router.get(f"{BASE}/api/v1/meta").mock(side_effect=httpx.ConnectError("refused"))
        with pytest.raises(ToolError, match="not reachable at https://integra.test"):
            await Register(cfg, sleep=sleeps).overview()


async def test_timeout(cfg, sleeps):
    with respx.mock() as router:
        router.get(f"{BASE}/api/v1/meta").mock(side_effect=httpx.ReadTimeout("slow"))
        with pytest.raises(ToolError, match="did not answer in time"):
            await Register(cfg, sleep=sleeps).overview()


async def test_user_agent_identifies_the_adapter(fake, register):
    await register.overview()
    assert fake.last_request.headers["User-Agent"].startswith("confida-integra-mcp/")
