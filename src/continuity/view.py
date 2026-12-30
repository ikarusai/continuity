"""A privacy-filtered read model for status, bundles and the dashboard."""

from __future__ import annotations

from .base import Json
from .git import Git
from .privacy import Policy
from .state import ACTIVE, State, finding, memory_views, session_findings

PROSE = {
    "detail",
    "text",
    "why",
    "value",
    "note",
    "error",
    "attempt",
    "outcome_text",
    "progress_note",
    "excerpt",
    "agent",
    "pending",
    "rejected",
    "branch",
    "message",
    "project_name",
}


def _prepare(policy: Policy, payload: Json) -> None:
    paths, texts = [], []

    def collect(value, key=""):
        if isinstance(value, dict):
            for name, item in value.items():
                collect(item, name)
        elif isinstance(value, list):
            for item in value:
                collect(item, key)
        elif isinstance(value, str):
            if key in {"path", "paths"}:
                paths.append(value)
            elif key in PROSE:
                texts.append(value)

    collect(payload)
    policy.consider(paths)
    policy.prepare(texts)


def public_view(policy: Policy, payload: Json) -> Json:
    """Reapply today's path rules, including to older checkpoints and notes."""
    _prepare(policy, payload)

    def clean(value, key=""):
        if isinstance(value, dict):
            return {k: clean(v, k) for k, v in value.items()}
        if isinstance(value, list):
            if key == "paths":
                return policy.paths(value)
            if key == "files":
                return [clean(f) for f in value if policy.allow(f["path"])]
            return [clean(v, key) for v in value]
        if isinstance(value, str) and key in {
            "id",
            "ids",
            "subject",
            "depends_on",
            "replaced_by",
            "supersedes",
            "name",
            "task",
            "topic",
            "session",
            "open",
            "checks",
        }:
            policy.guard_id(value)
        if key in PROSE and isinstance(value, str):
            return policy.text(value, limit=16384)
        return value

    return clean(payload)


def assess(git: Git, state: State, policy: Policy, snapshot: Json) -> Json:
    wt = git.worktree
    previous = state.previous(wt)
    runs = state.run_views(wt, snapshot)
    dirty = {f["path"] for f in snapshot["files"]}
    stale_legacy = set()
    for row in state.records.values():
        anchor = row["legacy"]
        if anchor and (
            anchor["review"]
            or dirty.intersection(row["paths"])
            or git.changed_since(anchor["commit"], row["paths"], snapshot["head"])
        ):
            stale_legacy.add(row["id"])
    rows, issues = memory_views(state, runs, stale_legacy)
    registered = git.registered_trees()
    heads = {key: row[1] for key, row in registered.items()}
    issues += session_findings(state, wt, snapshot, heads, git.ancestry)
    if dirty:
        owners = sorted({s["worktree"] for s in state.sessions.values() if not s["ended"]} - {wt})
        for owner in owners:
            if owner not in registered:
                continue
            shared = git.overlapping(registered[owner][0], policy, dirty)
            if shared and not any(
                i["code"] == "working-overlap" and set(shared) <= set(i["paths"]) for i in issues
            ):
                keys = [
                    s["id"]
                    for s in state.sessions.values()
                    if s["worktree"] == owner and not s["ended"]
                ]
                issues.append(
                    finding(
                        "working-overlap",
                        "Uncommitted edits overlap in two worktrees.",
                        *keys,
                        paths=shared,
                    )
                )
    if previous and previous["git"]["stamp"] != snapshot["stamp"]:
        issues.append(finding("stale-checkpoint", "Git state changed since the last checkpoint."))
    if snapshot["restricted_tracked"]:
        issues.append(
            finding("incomplete-scope", "Restricted tracked changes prevent verification.")
        )
    if any("U" in f["status"] or f["status"] in ("AA", "DD") for f in snapshot["files"]):
        issues.append(finding("unmerged", "Git has unresolved merge conflicts."))
    for run in runs:
        if not run["latest"]:
            continue
        if run["outcome"] == "unfinished":
            issues.append(
                finding("unfinished-check", "Check has no recorded result. Replay it.", run["id"])
            )
        elif run["outcome"] != "passed":
            issues.append(
                finding("check-failed", "Latest check did not establish a pass.", run["id"])
            )
        elif run["stale"]:
            issues.append(finding("stale-check", "Previous pass is no longer current.", run["id"]))
    for row in rows:
        if row["state"] == ACTIVE and row["status"] == "failed":
            issues.append(finding("task-failed", "Task has a reported failure.", row["id"]))
    counts = {
        status: sum(row["state"] == ACTIVE and row["status"] == status for row in rows)
        for status in ("pending", "claimed", "failed", "verified")
    }
    return public_view(
        policy,
        {
            "schema": "continuity.status/v1",
            "project_name": git.root.name,
            "revision": state.revision,
            "worktree": wt,
            "worktree_count": len(heads),
            "git": snapshot,
            "settings": state.settings,
            "records": rows,
            "tasks": counts,
            "reviews": issues,
            "runs": runs,
            "sessions": list(state.sessions.values()),
            "failures": state.failures,
            "checkpoints": state.checkpoints,
            "timeline": state.timeline,
            "checks": sorted(
                name for (tree, name), spec in state.configs.items() if tree == wt and spec
            ),
        },
    )
