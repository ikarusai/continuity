"""Explicit read-only adapter for the IKARUS Continuity 0.1.1 brief contract."""

from __future__ import annotations

from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from .base import Error, Json, decode, regular
from .git import OID
from .privacy import safe_id

LIMIT = 4_000_000


def read_brief(path: Path, head: str | None) -> list[Json]:
    if not regular(path) or path.stat().st_size > LIMIT:
        raise Error("Select a regular, single-link JSON brief up to 4 MB.")
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise Error("Brief exceeds 4 MB.")
    brief = decode(data)
    if not isinstance(brief, dict) or not head or brief.get("head") != head:
        raise Error("Brief HEAD does not match this checkout. Re-run the original brief.")
    rows = brief.get("entries")
    if not isinstance(rows, list) or len(rows) > 1000:
        raise Error("Expected up to 1000 entries in a Continuity brief.")
    by_id = {}
    graph = TopologicalSorter()
    for item in rows:
        if not isinstance(item, dict):
            raise Error("Invalid brief entry.")
        key = safe_id(item.get("id"))
        deps, paths = item.get("depends_on", []), item.get("paths")
        if (
            key in by_id
            or item.get("kind") not in ("requirement", "decision", "dependency", "work")
            or not isinstance(item.get("text"), str)
            or not isinstance(item.get("commit"), str)
            or not OID.fullmatch(item["commit"])
            or not isinstance(deps, list)
            or not isinstance(paths, list)
            or not 1 <= len(paths) <= 64
            or not all(isinstance(p, str) for p in paths)
            or item.get("status") not in ("review", "unchanged")
        ):
            raise Error("Invalid or duplicate legacy entry.")
        graph.add(key, *(safe_id(dep) for dep in deps))
        by_id[key] = {
            "key": key,
            "kind": "task" if item["kind"] == "work" else item["kind"],
            "text": item["text"],
            "paths": paths,
            "depends_on": deps,
            "legacy": {"commit": item["commit"], "review": item["status"] == "review"},
        }
    try:
        return [by_id[key] for key in graph.static_order()]
    except (KeyError, CycleError) as exc:
        raise Error("Missing or cyclic brief prerequisites.") from exc
