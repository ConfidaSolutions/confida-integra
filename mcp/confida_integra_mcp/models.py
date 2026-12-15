"""Tool results. Each is a pydantic model, so every tool publishes an output
schema and returns structured content alongside the JSON text rendering.

``provenance`` comes first in every result: when the instance serves demo data,
its ``notice`` is the first thing in the text a model reads.
"""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class RegisterInfo(BaseModel):
    notice: Optional[str] = Field(
        None, description="Present when the data is not a real register (demo or fallback data).")
    data_source: str = Field("", description='"live" for a real register; anything else is demo or fallback data.')
    generated_at: str = ""
    product_version: str = ""
    api_version: str = ""


class SystemSummary(BaseModel):
    name: str
    environments: Optional[list[str]] = Field(
        None, description="Environments of the system's integrations. Filled by get_system; "
                          "null in find_systems results, where it is not known.")
    inbound_count: int = 0
    outbound_count: int = 0


class IntegrationSummary(BaseModel):
    id: str = ""
    name: str = ""
    source_system: str = ""
    destination_system: str = ""
    protocol: str = ""
    environment: str = ""
    status: str = ""
    criticality: str = ""
    owner: str = ""
    missing_since: str = Field("", description="Set when no source currently observes the integration.")


class Overview(BaseModel):
    provenance: RegisterInfo
    total_integrations: int = 0
    total_systems: int = 0
    by_status: dict[str, int] = Field(default_factory=dict)
    by_environment: dict[str, int] = Field(default_factory=dict)
    by_criticality: dict[str, int] = Field(default_factory=dict)
    by_source: dict[str, int] = Field(default_factory=dict)


class SystemMatches(BaseModel):
    provenance: RegisterInfo
    query: str
    total_matches: int
    systems: list[SystemSummary]
    truncated: bool = False
    hint: Optional[str] = None


class SystemView(BaseModel):
    provenance: RegisterInfo
    system: SystemSummary
    inbound: list[IntegrationSummary] = Field(
        default_factory=list, description="Integrations where this system is the destination.")
    outbound: list[IntegrationSummary] = Field(
        default_factory=list, description="Integrations where this system is the source.")
    truncated: bool = False
    hint: Optional[str] = None


class IntegrationList(BaseModel):
    provenance: RegisterInfo
    page: int
    total_pages: int
    total_items: int
    integrations: list[IntegrationSummary]
    hint: Optional[str] = None


class IntegrationDetail(BaseModel):
    provenance: RegisterInfo
    integration: dict[str, Any]


class DependencyLevel(BaseModel):
    depth: int
    systems: list[str]
    integrations: list[IntegrationSummary]


class Dependencies(BaseModel):
    provenance: RegisterInfo
    root: str
    direction: str
    depth: int
    systems_reached: int
    levels: list[DependencyLevel]
    truncated: bool = False
    hint: Optional[str] = None
