"""Configuration from environment variables.

Environment variables rather than command-line arguments, so the token never
appears in an MCP client's config arguments or in a process listing.
"""
from __future__ import annotations

import os
import ssl
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping
from urllib.parse import urlparse

ENV_URL = "CONFIDA_INTEGRA_URL"
ENV_TOKEN = "CONFIDA_INTEGRA_TOKEN"
ENV_CA_BUNDLE = "CONFIDA_INTEGRA_CA_BUNDLE"
ENV_PERSONAL_DATA = "CONFIDA_INTEGRA_MCP_PERSONAL_DATA"
ENV_MAX_ITEMS = "CONFIDA_INTEGRA_MCP_MAX_ITEMS"

DEFAULT_MAX_ITEMS = 50
MAX_ITEMS_CEILING = 500

_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off", ""}


class ConfigError(Exception):
    """The environment does not describe a usable configuration."""


@dataclass(frozen=True)
class Config:
    url: str
    token: str
    ca_bundle: str | None = None
    personal_data: bool = False
    max_items: int = DEFAULT_MAX_ITEMS

    def verify(self) -> bool | ssl.SSLContext:
        """What the HTTP client should verify the server certificate against."""
        if self.ca_bundle:
            return ssl.create_default_context(cafile=self.ca_bundle)
        return True

    @property
    def plaintext_remote(self) -> bool:
        """True when the token would travel unencrypted to another machine."""
        p = urlparse(self.url)
        return p.scheme == "http" and (p.hostname or "") not in ("localhost", "127.0.0.1", "::1")


def from_env(env: Mapping[str, str] | None = None) -> Config:
    env = os.environ if env is None else env

    url = (env.get(ENV_URL) or "").strip().rstrip("/")
    if not url:
        raise ConfigError(f"{ENV_URL} is not set. Set it to the Integra base URL, "
                          "for example https://integra.example.org")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ConfigError(f"{ENV_URL} must be an http:// or https:// URL, got {url!r}")

    token = (env.get(ENV_TOKEN) or "").strip()
    if not token:
        raise ConfigError(f"{ENV_TOKEN} is not set. Create an API token in Integra "
                          "(Admin panel, API tokens) and put it in this variable.")

    ca_bundle = (env.get(ENV_CA_BUNDLE) or "").strip() or None
    if ca_bundle and not Path(ca_bundle).is_file():
        raise ConfigError(f"{ENV_CA_BUNDLE} points to {ca_bundle!r}, which is not a file")

    raw_pd = (env.get(ENV_PERSONAL_DATA) or "").strip().lower()
    if raw_pd in _TRUE:
        personal = True
    elif raw_pd in _FALSE:
        personal = False
    else:
        raise ConfigError(f"{ENV_PERSONAL_DATA} must be on or off, got {raw_pd!r}")

    raw_max = (env.get(ENV_MAX_ITEMS) or "").strip()
    if raw_max:
        try:
            max_items = int(raw_max)
        except ValueError:
            raise ConfigError(f"{ENV_MAX_ITEMS} must be a whole number, got {raw_max!r}") from None
        if not 1 <= max_items <= MAX_ITEMS_CEILING:
            raise ConfigError(f"{ENV_MAX_ITEMS} must be between 1 and {MAX_ITEMS_CEILING}")
    else:
        max_items = DEFAULT_MAX_ITEMS

    return Config(url=url, token=token, ca_bundle=ca_bundle,
                  personal_data=personal, max_items=max_items)
