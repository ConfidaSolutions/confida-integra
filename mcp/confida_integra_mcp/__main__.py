"""Entry point: ``confida-integra-mcp`` (or ``python -m confida_integra_mcp``).

Stdout belongs to the MCP protocol, so every human-readable line goes to
stderr. The configuration and the connection are checked before the server
starts, so a wrong URL or token fails at once with a plain message rather than
on the model's first tool call.
"""
from __future__ import annotations

import argparse
import sys

import httpx
from confida_integra import APIError, AuthError, Client

from . import USER_AGENT, __version__
from .config import ConfigError, from_env


def _err(msg: str) -> None:
    print(f"confida-integra-mcp: {msg}", file=sys.stderr, flush=True)


def preflight(cfg) -> str:
    """One GET /api/v1/meta. Returns a one-line description, or raises SystemExit."""
    try:
        with Client(cfg.url, cfg.token, verify=cfg.verify(), user_agent=USER_AGENT,
                    timeout=15.0) as c:
            m = c.meta()
    except AuthError:
        _err("Integra rejected the API token (HTTP 401). Check CONFIDA_INTEGRA_TOKEN; "
             "it may have expired or been revoked.")
        raise SystemExit(1) from None
    except APIError as e:
        hint = " Is the northbound API enabled in Integra's settings?" if e.status_code == 404 else ""
        _err(f"Integra answered HTTP {e.status_code} to /api/v1/meta.{hint}")
        raise SystemExit(1) from None
    except httpx.TransportError as e:
        _err(f"cannot reach Integra at {cfg.url}: {type(e).__name__}: {e}")
        raise SystemExit(1) from None
    except ValueError:
        # A reverse proxy or login page answered instead of the API.
        _err(f"{cfg.url} did not answer like an Integra API. Check CONFIDA_INTEGRA_URL.")
        raise SystemExit(1) from None
    demo = "" if m.data_source == "live" else " (DEMO DATA)"
    return (f"connected to {cfg.url}: Integra {m.product_version or '?'}, API {m.api_version or '?'}, "
            f"data source {m.data_source or '?'}{demo}, {m.node_count} integrations")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="confida-integra-mcp",
        description="MCP server (stdio) over the Confida Integra northbound API. "
                    "Configured through CONFIDA_INTEGRA_URL and CONFIDA_INTEGRA_TOKEN; "
                    "see the README for the optional variables.")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    ap.add_argument("--check", action="store_true",
                    help="check the configuration and the connection, then exit")
    args = ap.parse_args(argv)

    try:
        cfg = from_env()
    except ConfigError as e:
        _err(str(e))
        return 2
    if cfg.plaintext_remote:
        _err("warning: CONFIDA_INTEGRA_URL uses http:// to another machine; "
             "the API token travels unencrypted.")

    try:
        line = preflight(cfg)
    except SystemExit as e:
        return int(e.code or 1)
    _err(line)
    if not cfg.personal_data:
        _err("personal data (owner e-mail, data owner) is withheld; "
             "set CONFIDA_INTEGRA_MCP_PERSONAL_DATA=on to include it")
    if args.check:
        return 0

    from .register import Register
    from .server import build_server

    build_server(Register(cfg)).run("stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
