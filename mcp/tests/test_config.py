import pytest

from confida_integra_mcp.config import ConfigError, from_env

OK = {"CONFIDA_INTEGRA_URL": "https://integra.example.org/", "CONFIDA_INTEGRA_TOKEN": "cnf_v1_x"}


def test_defaults():
    c = from_env(OK)
    assert c.url == "https://integra.example.org"
    assert c.personal_data is False and c.max_items == 50 and c.ca_bundle is None
    assert c.verify() is True
    assert not c.plaintext_remote


@pytest.mark.parametrize("env,needle", [
    ({}, "CONFIDA_INTEGRA_URL is not set"),
    ({"CONFIDA_INTEGRA_URL": "integra.example.org", "CONFIDA_INTEGRA_TOKEN": "t"}, "http:// or https://"),
    ({"CONFIDA_INTEGRA_URL": "https://x"}, "CONFIDA_INTEGRA_TOKEN is not set"),
    ({**OK, "CONFIDA_INTEGRA_MCP_PERSONAL_DATA": "maybe"}, "on or off"),
    ({**OK, "CONFIDA_INTEGRA_MCP_MAX_ITEMS": "lots"}, "whole number"),
    ({**OK, "CONFIDA_INTEGRA_MCP_MAX_ITEMS": "0"}, "between 1 and"),
    ({**OK, "CONFIDA_INTEGRA_CA_BUNDLE": "/nonexistent/ca.pem"}, "not a file"),
])
def test_errors(env, needle):
    with pytest.raises(ConfigError, match=needle):
        from_env(env)


def test_personal_data_and_max_items(tmp_path):
    ca = tmp_path / "ca.pem"
    ca.write_text("not really a cert")
    c = from_env({**OK, "CONFIDA_INTEGRA_MCP_PERSONAL_DATA": "ON",
                  "CONFIDA_INTEGRA_MCP_MAX_ITEMS": "10", "CONFIDA_INTEGRA_CA_BUNDLE": str(ca)})
    assert c.personal_data is True and c.max_items == 10 and c.ca_bundle == str(ca)


@pytest.mark.parametrize("url,plain", [
    ("http://localhost:8000", False),
    ("http://127.0.0.1:8000", False),
    ("http://integra.example.org:8000", True),
    ("https://integra.example.org", False),
])
def test_plaintext_remote(url, plain):
    assert from_env({**OK, "CONFIDA_INTEGRA_URL": url}).plaintext_remote is plain
