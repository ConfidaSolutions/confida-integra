"""Turning API records into what a model is shown.

Two concerns live here, both from the design's security section (§6.2, §6.3):

* **Field values are untrusted text.** Platform teams write names, owners and
  descriptions through cluster labels and annotations. Control and format
  characters are removed (including the bidirectional overrides that can make
  text read differently from what it contains), whitespace is collapsed, and
  every string is trimmed.
* **Personal data stays home by default.** ``owner_email``, ``data_owner`` and
  any key naming an e-mail address are dropped, and e-mail addresses inside
  other text are masked, unless the operator switched personal data on.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

TEXT_LIMIT = 300
ELLIPSIS = "…"
EMAIL_MASK = "[email removed]"

PERSONAL_FIELDS = frozenset({"owner_email", "data_owner"})
_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_SPACE = re.compile(r"\s+")

# Fields requested from the API for list-style results. `extra` is needed for
# criticality: API 1.0's `fields` projection only keeps top-level keys.
# `data_model_name` is fetched for searching but not shown.
COMPACT_FIELDS = (
    "id", "name", "source_system", "destination_system", "protocol",
    "environment", "status", "owner", "missing_since", "data_model_name", "extra",
)
# API 1.1 takes dotted names and searches on the server, so only what is
# shown is fetched.
COMPACT_FIELDS_1_1 = (
    "id", "name", "source_system", "destination_system", "protocol",
    "environment", "status", "owner", "missing_since", "extra.criticality",
)
SHOWN_FIELDS = (
    "id", "name", "source_system", "destination_system", "protocol",
    "environment", "status", "owner", "missing_since",
)


def clean_text(value: str, *, personal: bool, limit: int = TEXT_LIMIT) -> str:
    out = []
    for ch in value:
        cat = unicodedata.category(ch)
        if cat == "Cc":
            out.append(" ")          # newlines and tabs become spaces
        elif cat in ("Cf", "Co", "Cs"):
            continue                 # zero-width, bidi overrides, private use
        else:
            out.append(ch)
    text = _SPACE.sub(" ", "".join(out)).strip()
    if not personal:
        text = _EMAIL.sub(EMAIL_MASK, text)
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + ELLIPSIS
    return text


def _is_personal_key(key: str) -> bool:
    return key in PERSONAL_FIELDS or "email" in key.lower()


def clean(value: Any, *, personal: bool) -> Any:
    """Recursively clean strings, and drop personal keys when personal is off."""
    if isinstance(value, str):
        return clean_text(value, personal=personal)
    if isinstance(value, dict):
        return {
            clean_text(str(k), personal=True, limit=80): clean(v, personal=personal)
            for k, v in value.items()
            if personal or not _is_personal_key(str(k))
        }
    if isinstance(value, (list, tuple)):
        return [clean(v, personal=personal) for v in value]
    return value


def compact(node: dict[str, Any], *, personal: bool) -> dict[str, Any]:
    """The short form used in every list: what answers most questions."""
    out = {k: node.get(k) or "" for k in SHOWN_FIELDS}
    out["criticality"] = (node.get("extra") or {}).get("criticality") or ""
    return clean(out, personal=personal)


def full(node: dict[str, Any], *, personal: bool) -> dict[str, Any]:
    """The whole record, cleaned. Used for a single integration."""
    return clean(dict(node), personal=personal)


def searchable(node: dict[str, Any]) -> str:
    """The text a free-text query is matched against, case-folded."""
    parts = (node.get(k) or "" for k in (
        "source_system", "destination_system", "name", "protocol", "owner", "data_model_name"))
    return " ".join(str(p) for p in parts).casefold()


def matches_query(text: str, query: str) -> bool:
    """Every whitespace-separated word of the query occurs in the text."""
    words = query.casefold().split()
    return all(w in text for w in words)


_CRIT_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}
_STATUS_ORDER = {"active": 0, "stale": 1, "deprecated": 2}


def importance(record: dict[str, Any]) -> tuple:
    """Sort key: most critical, live integrations first, then a stable order."""
    return (
        _CRIT_ORDER.get(record.get("criticality") or "", 4),
        _STATUS_ORDER.get(record.get("status") or "", 3),
        record.get("source_system") or "",
        record.get("destination_system") or "",
        record.get("id") or "",
    )
