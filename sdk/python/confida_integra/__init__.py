"""confida-integra-client — Python client for the Confida Integra northbound API."""
from __future__ import annotations

from .client import _VERSION, DEFAULT_USER_AGENT, AsyncClient, Client
from .exceptions import (
    APIError,
    AuthError,
    ConfidaError,
    NotFoundError,
    RateLimitError,
)
from .models import Dependencies, DependencyLevel, Integration, Meta, Page, Stats, System

__version__ = _VERSION

__all__ = [
    "Client",
    "AsyncClient",
    "DEFAULT_USER_AGENT",
    "Integration",
    "Page",
    "System",
    "Dependencies",
    "DependencyLevel",
    "Stats",
    "Meta",
    "ConfidaError",
    "APIError",
    "AuthError",
    "NotFoundError",
    "RateLimitError",
    "__version__",
]
