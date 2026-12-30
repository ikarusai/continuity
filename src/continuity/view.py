"""A privacy-filtered read model for status, bundles and the dashboard."""

from __future__ import annotations

from . import experience
from .base import Json, canonical, digest
from .git import Git
from .privacy import Policy
from .state import ACTIVE, State, checkpoint_checks, finding, memory_views, session_findings

PROSE = {
    "detail",
    "text",
    "why",
    "value",
    "note",
    "error",
    "attempt",
    "outcome_text",
    "cause",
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
    policy.prepare(texts, historical=True)


def public_view(policy: Policy, payload: Json) -> Json:
    """Reapply today's path rules, including to older checkpoints and notes."""
    _prepare(policy, payload)
    prose: dict[tuple[str, int], str] = {}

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
            "scope",
            "session",
            "open",
            "checks",
        }:
            policy.guard_id(value)
        if key in PROSE and isinstance(value, str):
            # Records and timeline entries often repeat the same prose.
            # A newly discovered hidden name invalidates all earlier answers.
            lookup = (value, len(policy.hidden))
            if lookup not in prose:
                prose[lookup] = policy.text(value, limit=16384)
            return prose[lookup]
        return value

    return clean(payload)


def _overlays(snapshot: Json, watched: set[str]) -> dict[str, str]:
    """Index visible dirty fingerprints under watched files and parent directories."""
    changed: dict[str, list[tuple[str, str, str]]] = {}
    for f in snapshot["files"]:
        path = f["path"]
        while path:
            if path in watched:
                changed.setdefault(path, []).append((f["path"], f["fingerprint"], f["index"]))
            path = path.rpartition("/")[0]
    return {p: digest(canonical(files)) for p, files in changed.items()}


def _overlay(paths: list[str], changes: dict[str, str]) -> str | None:
    values = [changes[p] for p in paths if p in changes]
    return digest(canonical(values)) if values else None


def observe(snapshot: Json, paths: list[str], evidence: str | None) -> Json:
    """Keep no checkout contents or duplicate private path names in the anchor."""
    return {
        "commit": snapshot["head"],
        "overlay": _overlay(paths, _overlays(snapshot, set(paths))),
        "evidence": evidence,
    }


def _changed_anchors(
    git: Git, state: State, policy: Policy, snapshot: Json, restricted_parents: set[str]
) -> set[str]:
    """Native observations and legacy imports share the batched Git comparison."""
    anchored = [
        r
        for r in state.records.values()
        if r["state"] == ACTIVE and (r.get("anchor") or r["legacy"])
    ]
    if not anchored:
        return set()
    watched = {path for row in anchored for path in row["paths"]}
    policy.consider(watched)
    changes = _overlays(snapshot, watched)
    head = snapshot["head"]
    by_commit: dict[str, list[Json]] = {}
    stale = set()
    for row in anchored:
        anchor = row.get("anchor") or row["legacy"]
        if (
            anchor.get("review")
            or restricted_parents.intersection(row["paths"])
            or _overlay(row["paths"], changes) != anchor.get("overlay")
            or any(not policy.allow(path) for path in row["paths"])
            or (anchor["commit"] is None and head is not None)
        ):
            stale.add(row["id"])
        elif anchor["commit"] != head:
            by_commit.setdefault(anchor["commit"], []).append(row)
    anchors = {
        commit: sorted({path for row in records for path in row["paths"]})
        for commit, records in by_commit.items()
    }
    for commit, changed in git.changed_anchors(anchors, head).items():
        records = by_commit[commit]
        stale.update(row["id"] for row in records if changed.intersection(row["paths"]))
    return stale


def assess(git: Git, state: State, policy: Policy, invalid: set[str]) -> Json:
    restricted_parents: set[str] = set()
    snapshot = git.snapshot(policy, restricted_parents=restricted_parents)
    wt = git.worktree
    previous = state.previous(wt)
    runs = state.run_views(wt, snapshot, invalid)
    dirty = {f["path"] for f in snapshot["files"]}
    changed_anchors = _changed_anchors(git, state, policy, snapshot, restricted_parents)
    rows, issues = memory_views(state, runs, changed_anchors)
    for name in sorted(invalid):
        issues.append(finding("invalid-check", "Review and register this command again.", name))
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
    if previous:
        changed = []
        if previous["git"]["stamp"] != snapshot["stamp"]:
            changed.append("Git state")
        if previous["seq"] < state.memory_revision:
            changed.append("project memory")
        if previous["checks"] != checkpoint_checks(runs):
            changed.append("test evidence")
        if changed:
            scope = ", ".join(changed)
            issues.append(
                finding(
                    "stale-checkpoint",
                    scope[0].upper() + scope[1:] + " changed since the last checkpoint.",
                )
            )
    if snapshot["restricted_tracked"]:
        issues.append(
            finding("incomplete-scope", "Restricted tracked changes prevent verification.")
        )
    if any("U" in f["status"] or f["status"] in ("AA", "DD") for f in snapshot["files"]):
        issues.append(finding("unmerged", "Git has unresolved merge conflicts."))
    for run in runs:
        if not run["latest"] and not run["task_latest"]:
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
    failures, actions = experience.project(state.experiences.values(), runs, rows)
    for item in (*failures, *actions):
        if item["worktree"] != wt:
            continue
        if item["status"] == "needs-review":
            issues.append(
                finding("resolution-stale", "Recheck the resolution evidence.", item["id"])
            )
        elif item.get("regression"):
            issues.append(
                finding(
                    "regression",
                    "A check failed again after resolution.",
                    item["id"],
                    item["regression"],
                )
            )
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
            "failures": failures,
            **({"actions": actions} if actions else {}),
            "checkpoints": state.checkpoints,
            "timeline": state.timeline,
            "checks": sorted(
                name for (tree, name), spec in state.configs.items() if tree == wt and spec
            ),
        },
    )
