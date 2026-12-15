"""The MCP surface: what a client sees in tools/list, and tool calls end to end
through the protocol (in-process), against the fake API."""
import json

import pytest
from mcp import Client

from confida_integra_mcp.server import INSTRUCTIONS, UNTRUSTED, build_server

TOOLS = {"register_overview", "find_systems", "get_system", "list_integrations",
         "get_integration", "dependencies"}


@pytest.fixture
def server(register):
    return build_server(register)


async def test_tools_list(fake, server):
    async with Client(server) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
    assert set(tools) == TOOLS
    for name, t in tools.items():
        a = t.annotations
        assert a.read_only_hint is True and a.destructive_hint is False, name
        assert a.open_world_hint is False, name
        assert t.output_schema and t.output_schema["properties"]["provenance"], name
        assert t.description and len(t.description) > 60, name
        if name != "register_overview":
            assert UNTRUSTED in t.description, name


async def test_enums_are_published(fake, server):
    async with Client(server) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
    env = tools["list_integrations"].input_schema["properties"]["env"]
    assert "production" in json.dumps(env) and "dev" in json.dumps(env)
    depth = tools["dependencies"].input_schema["properties"]["depth"]
    assert depth["maximum"] == 3


async def test_instructions_reach_the_client(fake, server):
    async with Client(server) as c:
        assert c.instructions == INSTRUCTIONS
        assert c.server_info.name == "confida-integra"


async def test_call_find_and_dependencies(fake, server):
    async with Client(server) as c:
        r = await c.call_tool("find_systems", {"query": "student"})
        assert not r.is_error
        assert r.structured_content["systems"][0]["name"] == "Student Register"

        r = await c.call_tool("dependencies", {"system": "Student Register",
                                               "direction": "downstream", "depth": 2})
        assert not r.is_error
        levels = r.structured_content["levels"]
        assert [lv["systems"] for lv in levels] == [["Moodle", "Peppi"], ["Data Warehouse"]]


async def test_demo_notice_leads_the_text(fake, server):
    fake.data_source = "fallback"
    async with Client(server) as c:
        r = await c.call_tool("register_overview", {})
    text = r.content[0].text
    first_key = next(iter(json.loads(text)))
    assert first_key == "provenance"
    assert text.index("DEMO DATA") < text.index("total_integrations")


async def test_tool_errors_are_readable(fake, server):
    async with Client(server) as c:
        r = await c.call_tool("get_system", {"name": "SAP"})
        assert r.is_error and "find_systems" in r.content[0].text
        r = await c.call_tool("list_integrations", {"env": ["staging"]})
        assert r.is_error and "env" in r.content[0].text
        r = await c.call_tool("dependencies", {"system": "Peppi", "depth": 9})
        assert r.is_error


async def test_personal_data_never_in_any_result(fake, server):
    calls = [("register_overview", {}), ("find_systems", {"query": ""}),
             ("get_system", {"name": "SAP ERP"}), ("list_integrations", {}),
             ("get_integration", {"id": "i06"}),
             ("dependencies", {"system": "SAP ERP", "direction": "both", "depth": 3})]
    async with Client(server) as c:
        for name, args in calls:
            r = await c.call_tool(name, args)
            assert not r.is_error, (name, r.content)
            blob = r.content[0].text + json.dumps(r.structured_content)
            for secret in ("owner@example.org", "contact@example.org", "Dana Owner",
                           "evil@example.com"):
                assert secret not in blob, (name, secret)
