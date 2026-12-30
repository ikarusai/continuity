"""Project reported attempts, open actions and explicit resolutions from events."""

from __future__ import annotations

from collections.abc import Iterable

from .base import Json


def actions(checkpoint: Json) -> Iterable[Json]:
    """Derive stable IDs for old checkpoints too, even when two lines are identical."""
    for pos, text in enumerate(checkpoint["pending"], 1):
        yield {
            "id": f"action-{checkpoint['seq']}-{pos}",
            "text": text,
            "task": checkpoint.get("task"),
            "paths": checkpoint["paths"],
            "worktree": checkpoint["worktree"],
            "seq": checkpoint["seq"],
            "time": checkpoint["time"],
            "resolution": None,
        }


def signatures(run: Json) -> set[tuple[str, str]]:
    """When a suite failed, only the failed components must be replayed."""
    names = {r["name"] for r in run["results"] if r["outcome"] != "passed"}
    return {(c["name"], c["spec"]) for c in run["checks"] if not names or c["name"] in names}


def supports(entry: Json, run: Json, runs: dict[str, Json], records: dict[str, Json]) -> bool:
    """A check result is evidence for a resolution, never a resolution by itself."""
    if (
        not run["current"]
        or run["worktree"] != entry["worktree"]
        or run["task"] != entry["task"]
        or run["seq"] <= entry.get("reopening", entry)["seq"]
        or (entry.get("regression") and run["seq"] <= runs[entry["regression"]]["seq"])
    ):
        return False
    if entry["task"]:
        task = records[entry["task"]]
        if task["review"] or task["state"] != "active":
            return False
        if task["updated"] > run["seq"] and task["evidence"] != run["id"]:
            return False
    if failed := entry.get("failed_run"):
        return signatures(runs[failed]) <= signatures(run)
    return True


def project(
    entries: Iterable[Json], runs: list[Json], records: list[Json]
) -> tuple[list[Json], list[Json]]:
    """Keep historical evidence, differentiating stale proof from a repeat failure."""
    by_id = {r["id"]: r for r in runs}
    tasks = {r["id"]: r for r in records if r["status"]}
    failed = {}
    for run in runs:  # most recent first
        if run["outcome"] == "failed":
            for signature in signatures(run):
                failed.setdefault((run["worktree"], run["task"], signature), run)
    attempts = []
    pending = []
    for entry in entries:
        row = dict(entry, status="open")
        resolution = row["resolution"]
        if resolution:
            row["status"] = "resolved"
            proof = resolution["evidence"]
            if proof and not supports(entry, by_id[proof], by_id, tasks):
                row["status"] = "needs-review"
            source = row.get("failed_run") or proof
            if source:
                for signature in signatures(by_id[source]):
                    newer = failed.get((row["worktree"], row["task"], signature))
                    previous = by_id.get(row.get("regression"), resolution)
                    if newer and newer["seq"] > previous["seq"]:
                        row["status"] = "reopened"
                        row["regression"] = newer["id"]
        if row.get("reopening"):
            if row["reopening"]["seq"] > (resolution or row)["seq"]:
                row["status"] = "reopened"
            else:
                # The earlier reason is still in the timeline. It must not
                # be presented as the explanation for a later regression.
                row.pop("reopening")
        if row["status"] != "resolved" and row.get("failed_run") and row["task"]:
            # A verified task can suggest a possible fix without fabricating causality.
            witness = tasks[row["task"]]["evidence"]
            if witness and supports(row, by_id[witness], by_id, tasks):
                row["retested_by"] = witness
        (attempts if "error" in row else pending).append(row)
    return attempts, pending
