"""confida-integra-mcp - an MCP server over the Confida Integra northbound API.

Read-only by construction: every tool maps to a GET on ``/api/v1/`` and the
token it uses has ``read`` scope. See README.md for set-up and the data that
leaves the network.
"""
from __future__ import annotations

__version__ = "0.1.0"
USER_AGENT = f"confida-integra-mcp/{__version__}"

__all__ = ["__version__", "USER_AGENT"]
