"""Dependency traversal over integration records.

Until the API has a dependencies endpoint (F128), the adapter walks the graph
itself from one bulk fetch. Breadth-first: each system appears at the first
depth it is reached, so cycles terminate and the shortest path wins.

Direction, from the root system's point of view:

* ``downstream`` - systems that receive data from the root, directly or
  through others. "What is affected if the root fails?"
* ``upstream`` - systems the root receives data from. "What does the root
  depend on?"
* ``both`` - either.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Direction = Literal["downstream", "upstream", "both"]


@dataclass
class Level:
    depth: int
    systems: list[str] = field(default_factory=list)
    integrations: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Traversal:
    root: str
    levels: list[Level] = field(default_factory=list)
    truncated: bool = False

    @property
    def integration_count(self) -> int:
        return sum(len(lv.integrations) for lv in self.levels)


def _key(name: str) -> str:
    return (name or "").casefold()


def traverse(records: list[dict[str, Any]], root: str, direction: Direction,
             depth: int, max_items: int) -> Traversal:
    """Walk outward from ``root`` up to ``depth`` hops.

    ``records`` need ``source_system`` and ``destination_system``. Names match
    case-insensitively, as the API's ``system`` filter does; each system is
    reported with the spelling of the first record that reached it.
    """
    result = Traversal(root=root)
    seen = {_key(root)}
    frontier = {_key(root)}
    budget = max_items

    for d in range(1, depth + 1):
        reached: dict[str, str] = {}
        edges: list[tuple[dict[str, Any], str]] = []
        for r in records:
            src, dst = r.get("source_system") or "", r.get("destination_system") or ""
            ks, kd = _key(src), _key(dst)
            if direction in ("downstream", "both") and ks in frontier and kd not in seen and kd:
                edges.append((r, kd))
                reached.setdefault(kd, dst)
            elif direction in ("upstream", "both") and kd in frontier and ks not in seen and ks:
                edges.append((r, ks))
                reached.setdefault(ks, src)
        if not edges:
            break

        if len(edges) > budget:
            edges = edges[:budget]
            result.truncated = True
        kept = {far for _, far in edges}
        result.levels.append(Level(
            depth=d,
            systems=sorted((reached[k] for k in kept), key=str.casefold),
            integrations=[r for r, _ in edges],
        ))
        budget -= len(edges)
        seen |= kept
        frontier = kept
        if result.truncated:
            break
        if budget <= 0:
            # The budget ran out exactly: truncated only if a next hop exists.
            result.truncated = d < depth and _more_to_find(records, frontier, seen, direction)
            break

    return result


def _more_to_find(records: list[dict[str, Any]], frontier: set[str], seen: set[str],
                  direction: Direction) -> bool:
    for r in records:
        ks, kd = _key(r.get("source_system") or ""), _key(r.get("destination_system") or "")
        if direction in ("downstream", "both") and ks in frontier and kd and kd not in seen:
            return True
        if direction in ("upstream", "both") and kd in frontier and ks and ks not in seen:
            return True
    return False
