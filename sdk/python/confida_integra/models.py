"""Lightweight, forward-compatible models.

Per the versioning policy, the API may add fields at any time. These models keep
the full original payload in ``raw`` and expose the documented fields as typed
attributes, so unknown fields never break a consumer.
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any


@dataclass
class Integration:
    """One integration record (see spec/integration-node.schema.json)."""

    id: str = ""
    name: str = ""
    namespace: str = ""
    source_system: str = ""
    destination_system: str = ""
    owner: str = ""
    owner_email: str = ""
    data_owner: str = ""
    data_model_name: str = ""
    protocol: str = ""
    environment: str = ""
    data_classification: str = ""
    gdpr_basis: str = ""
    docs_url: str = ""
    description: str = ""
    source: str = ""
    last_seen: str = ""
    status: str = ""
    # Empty unless no source currently observes this integration (F79). Kept
    # separate from `status` so a node can be both deprecated and unobserved.
    missing_since: str = ""
    extra: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Integration":
        known = {f.name for f in fields(cls)} - {"raw"}
        kwargs = {k: d[k] for k in known if k in d and d[k] is not None}
        return cls(**kwargs, raw=dict(d))

    @property
    def criticality(self) -> str:
        return (self.extra or {}).get("criticality", "")

    @property
    def missing(self) -> bool:
        """True when no configured source currently observes this integration."""
        return bool(self.missing_since)

    def __getitem__(self, key: str) -> Any:
        """Fall back to the raw payload for any field not modelled explicitly."""
        return self.raw.get(key)


@dataclass
class Stats:
    total_integrations: int = 0
    total_systems: int = 0
    by_status: dict[str, int] = field(default_factory=dict)
    by_environment: dict[str, int] = field(default_factory=dict)
    by_criticality: dict[str, int] = field(default_factory=dict)
    by_source: dict[str, int] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Stats":
        known = {f.name for f in fields(cls)} - {"raw"}
        kwargs = {k: d[k] for k in known if k in d and d[k] is not None}
        return cls(**kwargs, raw=dict(d))


@dataclass
class Meta:
    api_version: str = ""
    schema_version: int = 0
    product_version: str = ""
    data_source: str = ""
    node_count: int = 0
    generated_at: str = ""
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Meta":
        known = {f.name for f in fields(cls)} - {"raw"}
        kwargs = {k: d[k] for k in known if k in d and d[k] is not None}
        return cls(**kwargs, raw=dict(d))


@dataclass
class System:
    """One system as the northbound API aggregates it from integration endpoints.

    ``inbound_ids`` and ``outbound_ids`` are filled only by
    :meth:`Client.system`; the list endpoint carries counts alone.
    """

    name: str = ""
    source: str = ""
    environments: list[str] = field(default_factory=list)
    inbound_count: int = 0
    outbound_count: int = 0
    inbound_ids: list[str] = field(default_factory=list)
    outbound_ids: list[str] = field(default_factory=list)
    #: True for a system the register knows but no integration touches
    #: (API 1.1, listed only with ``include_standalone=True``).
    standalone: bool = False
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "System":
        known = {f.name for f in fields(cls)} - {"raw"}
        kwargs = {k: d[k] for k in known if k in d and d[k] is not None}
        return cls(**kwargs, raw=dict(d))


@dataclass
class Page:
    """One page of integrations, with the paging the API reported."""

    items: list[Integration] = field(default_factory=list)
    page: int = 1
    per_page: int = 0
    total_items: int = 0
    total_pages: int = 1
    generated_at: str = ""

    @classmethod
    def from_envelope(cls, env: dict[str, Any]) -> "Page":
        pg = env.get("pagination") or {}
        items = [Integration.from_dict(i) for i in env.get("data", [])]
        return cls(
            items=items,
            page=pg.get("page", 1),
            per_page=pg.get("per_page", len(items)),
            total_items=pg.get("total_items", len(items)),
            total_pages=pg.get("total_pages", 1),
            generated_at=env.get("generated_at", ""),
        )


@dataclass
class DependencyLevel:
    """The systems first reached at one depth, and the integrations that led there."""

    depth: int = 0
    systems: list[str] = field(default_factory=list)
    integration_ids: list[str] = field(default_factory=list)
    #: Filled only when ``fields`` was passed to :meth:`Client.dependencies`.
    integrations: list[Integration] = field(default_factory=list)


@dataclass
class Dependencies:
    """What a system feeds (downstream) or depends on (upstream). API 1.1."""

    root: str = ""
    direction: str = "downstream"
    depth: int = 1
    levels: list[DependencyLevel] = field(default_factory=list)
    #: True when the server's item cap cut the walk short.
    truncated: bool = False
    generated_at: str = ""

    @classmethod
    def from_envelope(cls, env: dict[str, Any]) -> "Dependencies":
        d = env.get("data") or {}
        levels = [DependencyLevel(
            depth=lv.get("depth", 0),
            systems=list(lv.get("systems") or []),
            integration_ids=list(lv.get("integration_ids") or []),
            integrations=[Integration.from_dict(i) for i in lv.get("integrations") or []],
        ) for lv in d.get("levels") or []]
        return cls(root=d.get("root", ""), direction=d.get("direction", "downstream"),
                   depth=d.get("depth", 1), levels=levels,
                   truncated=bool(d.get("truncated")), generated_at=env.get("generated_at", ""))

    @property
    def systems(self) -> list[str]:
        """Every system reached, nearest first."""
        return [s for lv in self.levels for s in lv.systems]
