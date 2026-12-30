"""Pure, deterministic projections of the append-only event stream."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import cache
from graphlib import CycleError, TopologicalSorter

from . import constraints, experience
from .base import Error, Json

KINDS = ("requirement", "constraint", "convention", "decision", "dependency", "task", "issue")
PROGRESS = ("pending", "claimed", "failed", "verified")
ACTIVE = "active"
Comparison = str | bool | constraints.Bound


def _row(event: Json) -> Json:
    return {
        **event["data"],
        "seq": event["seq"],
        "time": event["time"],
        "worktree": event["worktree"],
    }


@dataclass
class State:
    revision: int = 0
    memory_revision: int = 0
    patterns: list[str] = field(default_factory=list)
    records: dict[str, Json] = field(default_factory=dict)
    sessions: dict[str, Json] = field(default_factory=dict)
    checkpoints: list[Json] = field(default_factory=list)
    runs: dict[str, Json] = field(default_factory=dict)
    experiences: dict[str, Json] = field(default_factory=dict)
    configs: dict[tuple[str, str], str | None] = field(default_factory=dict)
    config_updated: dict[tuple[str, str], int] = field(default_factory=dict)
    reviewed: dict[str, int] = field(default_factory=dict)
    settings: Json = field(default_factory=lambda: {"budget": 4000, "bytes_per_token": 4.0})
    timeline: list[Json] = field(default_factory=list)

    def record(self, key: str, *, task: bool = False) -> Json:
        row = self.records.get(key)
        if row is None or row["state"] != ACTIVE or (task and row["kind"] not in {"task", "issue"}):
            raise Error(
                "Choose an active task or issue." if task else "Choose an active memory ID."
            )
        return row

    def session(self, key: str, worktree: str | None = None) -> Json:
        row = self.sessions.get(key)
        if row is None or row["ended"]:
            raise Error("Choose an open session.")
        if worktree and worktree != row["worktree"]:
            raise Error("Session belongs to another worktree. Switch to it or explicitly close it.")
        return row

    def dependency_order(self, key: str | None = None, deps=()) -> list[str]:
        graph = {k: (deps if k == key else r["depends_on"]) for k, r in self.records.items()}
        try:
            return list(TopologicalSorter(graph).static_order())
        except CycleError as exc:
            raise Error("Prerequisite links cannot form a cycle.") from exc

    def apply(self, event: Json) -> None:
        self.revision = seq = event["seq"]
        kind, data, wt = event["type"], event["data"], event["worktree"]
        subject = ""
        if kind in {
            "memory.add",
            "memory.review",
            "memory.relink",
            "memory.anchor",
            "policy.exclude",
            "task.update",
            "failure",
            "experience.resolve",
            "experience.reopen",
        }:
            self.memory_revision = seq
        if kind == "memory.add":
            subject = key = data["id"]
            self.reviewed[key] = seq
            self.records[key] = {
                **_row(event),
                "state": ACTIVE,
                "replaced_by": None,
                "status": "pending" if data["kind"] in {"issue", "task"} else None,
                "evidence": data.get("anchor", {}).get("evidence"),
                "progress_note": "",
                "updated": seq,
            }
            if target := data["supersedes"]:
                self.records[target].update(state="superseded", replaced_by=key, updated=seq)
        elif kind == "memory.review":
            subject = key = data["id"]
            row = self.records[key]
            row["updated"] = seq
            if data["action"] == "accept":
                self.reviewed[key] = seq
                row["authority"] = "developer"
                if target := data["supersedes"]:
                    self.records[target].update(state="superseded", replaced_by=key, updated=seq)
                    row["supersedes"] = target
            else:
                row["state"] = "dismissed"
        elif kind == "memory.anchor":
            subject = data["id"]
            self.records[subject].update(
                paths=data["paths"],
                anchor=data["anchor"],
                evidence=data["anchor"]["evidence"],
                updated=seq,
            )
        elif kind == "memory.relink":
            subject = data["id"]
            self.reviewed[subject] = seq
            row = self.records[subject]
            row.update(depends_on=data["depends_on"], updated=seq)
            if row["status"] == "verified":
                row.update(status="pending", evidence=None)
        elif kind == "task.update":
            subject = data["id"]
            self.records[subject].update(
                status=data["status"],
                evidence=data["evidence"],
                progress_note=data["note"],
                updated=seq,
            )
        elif kind == "policy.exclude":
            self.patterns.append(data["pattern"])
        elif kind == "settings":
            self.settings.update(data)
        elif kind == "failure":
            subject = data["task"] or ""
            key = f"failure-{seq}"
            self.experiences[key] = {**_row(event), "id": key, "resolution": None}
        elif kind in {"experience.resolve", "experience.reopen"}:
            subject = data["id"]
            field_name = "resolution" if kind == "experience.resolve" else "reopening"
            self.experiences[subject][field_name] = {
                "seq": seq,
                **{k: v for k, v in data.items() if k != "id"},
            }
        elif kind == "checkpoint":
            subject = data["session"] or ""
            self.checkpoints.append(_row(event))
            for action in experience.actions(self.checkpoints[-1]):
                self.experiences[action["id"]] = action
            if subject:
                session = self.sessions[subject]
                session.update(
                    last_seq=seq,
                    head=data["git"]["head"],
                    stamp=data["git"]["stamp"],
                    paths=sorted(set(session["paths"]) | set(data["paths"])),
                )
        elif kind == "session.start":
            subject = data["id"]
            self.sessions[subject] = {**_row(event), "ended": None, "last_seq": seq}
        elif kind == "session.end":
            subject = data["id"]
            self.sessions[subject]["ended"] = event["time"]
        elif kind == "check.config":
            subject = data["name"]
            self.configs[wt, subject] = data["spec"]
            self.config_updated[wt, subject] = seq
        elif kind == "check.start":
            subject = f"run-{seq}"
            self.runs[subject] = {
                **_row(event),
                "id": subject,
                "results": [],
                "outcome": "unfinished",
            }
        elif kind == "check.finish":
            subject = data["run"]
            self.runs[subject].update(data, finished=event["time"])
        elif kind == "recovery":
            self.configs.clear()
            self.config_updated.clear()
        elif kind not in {"init", "migration"}:
            raise Error("Unrecognized event. Upgrade Continuity before using this state.")
        detail = ""
        if kind == "task.update":
            detail = " · ".join(filter(None, (data["status"], data["evidence"], data["note"])))
        elif kind == "memory.add":
            detail = data["text"]
        elif kind == "memory.review":
            detail = data["action"]
        elif kind == "memory.anchor":
            detail = data["why"]
        elif kind == "memory.relink":
            detail = data["why"] + " · " + (", ".join(data["depends_on"]) or "no prerequisites")
        elif kind == "failure":
            detail = data["error"]
        elif kind in {"experience.resolve", "experience.reopen"}:
            detail = " · ".join(
                filter(None, (data.get("cause"), data["why"], data.get("evidence")))
            )
        elif kind == "checkpoint":
            detail = data["note"]
        elif kind == "session.start":
            detail = data["agent"]
        elif kind == "check.finish":
            detail = data["outcome"]
        self.timeline.append(
            {
                "seq": seq,
                "time": event["time"],
                "type": kind,
                "worktree": wt,
                "subject": subject,
                "detail": detail,
            }
        )

    @classmethod
    def replay(cls, events: list[Json]) -> State:
        state = cls()
        try:
            for event in events:
                state.apply(event)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise Error("Malformed event payload. Inspect local backups.") from exc
        return state

    def previous(self, worktree: str) -> Json | None:
        return next((c for c in reversed(self.checkpoints) if c["worktree"] == worktree), None)

    def run_views(self, worktree: str, snapshot: Json, invalid: set[str]) -> list[Json]:
        latest: dict[str, str] = {}
        result = []
        latest_by_task: dict[tuple[str, str], str] = {}
        for run in reversed(self.runs.values()):
            local = run["worktree"] == worktree
            reasons = []
            if not local:
                reasons.append("different-worktree")
            if run["git"]["stamp"] != snapshot["stamp"]:
                reasons.append("files-or-head-changed")
            if snapshot["restricted_tracked"]:
                reasons.append("incomplete-scope")
            if run["outcome"] == "unstable":
                reasons.append("changed-during-check")
            newer = set()
            for check in run["checks"]:
                name = check["name"]
                config_key = (run["worktree"], name)
                if (
                    self.configs.get(config_key) != check["spec"]
                    or self.config_updated.get(config_key, 0) > run["seq"]
                ):
                    reasons.append("configuration-changed")
                    continue
                if local:
                    if name in invalid:
                        reasons.append("invalid-check")
                    if run["task"]:
                        latest_by_task.setdefault((run["task"], name), run["id"])
                    if name in latest:
                        newer.add(latest[name])
                    else:
                        latest[name] = run["id"]
            if any(self.runs[other]["outcome"] != "passed" for other in newer):
                reasons.append("newer-check-not-passing")
            result.append(
                {
                    **run,
                    "stale": sorted(set(reasons)),
                    "current": not reasons and run["outcome"] == "passed",
                    "latest": local
                    and any(latest.get(c["name"]) == run["id"] for c in run["checks"]),
                    "task_latest": local
                    and any(
                        latest_by_task.get((run["task"], c["name"])) == run["id"]
                        for c in run["checks"]
                    ),
                }
            )
        blocked = {
            task
            for (task, _), key in latest_by_task.items()
            if self.runs[key]["outcome"] != "passed"
        }
        for view in result:
            if view["current"] and view["task"] in blocked:
                view["stale"].append("task-check-not-passing")
                view["current"] = False
        return result


def finding(code: str, message: str, *ids: str, paths: list[str] | None = None) -> Json:
    return {"code": code, "message": message, "ids": list(ids), "paths": paths or []}


def _norm(text: str) -> str:
    return " ".join(re.findall(r"[\w.-]+|[<>=!≤≥≠]+", text.lower())).strip(".")


def _polarity(text: str) -> tuple[str, bool]:
    words = _norm(text).split()
    negated = any(w in {"never", "not", "avoid", "forbid", "without", "disable"} for w in words)
    base = " ".join(
        w
        for w in words
        if w
        not in {
            "not",
            "avoid",
            "never",
            "forbid",
            "without",
            "must",
            "should",
            "always",
            "do",
            "enable",
            "disable",
            "use",
            "require",
            "the",
            "a",
            "an",
        }
    )
    return base, negated


def _disagreements(group: list[tuple[str, Comparison]]) -> Iterator[tuple[str, str]]:
    """Yield unequal pairs in record order, skipping runs of equal values."""
    # Each jump passes a whole run. Two skipped runs must have at least one
    # differing row between them, so work is linear in rows plus reported pairs.
    after = [len(group)] * len(group)
    for i in range(len(group) - 2, -1, -1):
        after[i] = after[i + 1] if group[i][1] == group[i + 1][1] else i + 1
    for i, (first, value) in enumerate(group):
        j = after[i]
        while j < len(group):
            second, other = group[j]
            if value == other:
                j = after[j]
            else:
                yield first, second
                j += 1


def contradictions(rows: list[Json], *, blockers: dict[str, list[str]] | None = None) -> list[Json]:
    """Advisories include suggestions. Only proven, approved conflicts block work."""
    issues = []
    by_topic: dict[tuple[str, str], list[tuple[str, Comparison]]] = {}
    by_words: dict[tuple[str, str], list[tuple[str, Comparison]]] = {}
    numeric: dict[str, constraints.Bound] = {}
    approved = set()
    categorical = set()
    seen = set()
    for row in rows:
        if row["state"] != ACTIVE or row["kind"] in {"task", "issue"} or row.get("quarantined"):
            continue
        key, topic, scope = row["id"], row["topic"], row.get("scope", "")
        if topic:
            value = row["value"]
            if row.get("authority") == "developer":
                approved.add(key)
            if bound := constraints.parse(value):
                numeric[key] = bound
            elif constraints.label(value):
                categorical.add(key)
            # Preserve decimal points and units in mixed groups with unsupported labels.
            by_topic.setdefault((topic, scope), []).append(
                (key, bound or _norm(value or row["text"]))
            )
        base, negative = _polarity(row["text"])
        if base:
            by_words.setdefault((base, scope), []).append((key, negative))

    for groups, exact in ((by_topic, True), (by_words, False)):
        for (name, scope), group in groups.items():
            if len(group) < 2:
                continue
            message = (
                "Conflicting values for " + name + (" in " + scope if scope else "")
                if exact
                else "Possible opposite instructions. Review the wording."
            )
            bounds = [(k, numeric[k]) for k, _ in group if k in numeric] if exact else []
            same_units = len(bounds) == len(group) and len({b.dimension for _, b in bounds}) == 1
            pairs = constraints.disjoint_pairs(bounds) if same_units else _disagreements(group)
            for a, b in pairs:
                if (a, b) in seen:
                    continue
                certain = exact and a in categorical and b in categorical
                if exact and a in numeric and b in numeric:
                    left, right = numeric[a], numeric[b]
                    if left.dimension == right.dimension:
                        if not left.conflicts(right):
                            continue
                        certain = True
                if certain and blockers is not None and a in approved and b in approved:
                    blockers.setdefault(a, []).append(b)
                    blockers.setdefault(b, []).append(a)
                seen.add((a, b))
                issues.append(finding("contradiction", message, a, b))
    return issues


def memory_views(
    state: State, runs: list[Json], changed_anchors: set[str]
) -> tuple[list[Json], list[Json]]:
    by_run = {run["id"]: run for run in runs}
    issues = []
    rows = []
    stale = set(changed_anchors)
    blockers: dict[str, list[str]] = {}
    conflicts = contradictions(list(state.records.values()), blockers=blockers)
    for record_id in state.dependency_order():
        row = state.records[record_id].copy()
        key = row["id"]
        reasons = []
        if row["state"] == ACTIVE:
            reasons.extend("conflict:" + other for other in blockers.get(key, ()))
            if row.get("anchor"):
                proof = row["evidence"]
                if key in changed_anchors:
                    reasons.append("observation-changed")
                    issues.append(
                        finding(
                            "observation-changed",
                            "Recheck the implementation against its Git anchor.",
                            key,
                            paths=row["paths"],
                        )
                    )
                if proof and not by_run.get(proof, {}).get("current"):
                    reasons.append("observation-evidence-stale")
                    issues.append(
                        finding(
                            "observation-evidence-stale",
                            "The observation needs a fresh check.",
                            key,
                            proof,
                        )
                    )
            elif key in changed_anchors:
                reasons.append("legacy-anchor-changed")
                issues.append(
                    finding(
                        "legacy-review", "Revalidate the Git anchor in the original brief.", key
                    )
                )
            for dep in row["depends_on"]:
                upstream = state.records[dep]
                if (
                    upstream["state"] != ACTIVE
                    or upstream["updated"] > state.reviewed[key]
                    or dep in stale
                ):
                    reasons.append("dependency:" + dep)
                    issues.append(
                        finding(
                            "obsolete-assumption",
                            "A prerequisite changed. Review this record.",
                            key,
                            dep,
                        )
                    )
                elif row["authority"] != "suggestion" and upstream["authority"] == "suggestion":
                    reasons.append("unapproved:" + dep)
                    issues.append(
                        finding(
                            "unapproved-dependency", "A prerequisite still needs review.", key, dep
                        )
                    )
                elif (
                    row["kind"] in {"task", "issue"}
                    and upstream["kind"] in {"task", "issue"}
                    and upstream["status"] != "verified"
                ):
                    reasons.append("unfinished:" + dep)
                    issues.append(
                        finding("blocked-dependency", "Prerequisite work is still open.", key, dep)
                    )
            if row["status"] == "verified":
                run = by_run.get(row["evidence"])
                if not run or not run["current"] or run["task"] != key:
                    reasons.append("evidence-stale")
                if reasons:
                    row["status"] = "claimed"
                    issues.append(
                        finding(
                            "stale-evidence",
                            "Completion needs fresh verification.",
                            key,
                            row["evidence"],
                        )
                    )
            if reasons:
                stale.add(key)
            if row["quarantined"]:
                issues.append(finding("quarantined", "Instruction-like input withheld.", key))
        row["review"] = reasons
        rows.append(row)
    rows.sort(key=lambda row: row["seq"])
    return rows, issues + conflicts


def checkpoint_checks(runs: list[Json]) -> list[Json]:
    return [
        {"run": run["id"], "outcome": run["outcome"], "current": run["current"]}
        for run in runs
        if run["latest"]
    ]


def session_findings(
    state: State, wt: str, snapshot: Json, heads: dict[str, str | None], ancestry
) -> list[Json]:
    issues = []
    active = [s for s in state.sessions.values() if not s["ended"]]
    dirty = {f["path"] for f in snapshot["files"]}
    # Share Git answers only within this assessment. A later read may have
    # different heads or newly available history, even for the same pair.
    relation = cache(ancestry)
    owners: dict[str, list[int]] = {}
    for index, session in enumerate(active):
        paths = set(session["paths"])
        for path in paths:
            owners.setdefault(path, []).append(index)
        key = session["id"]
        owner = session["worktree"]
        if owner not in heads:
            issues.append(
                finding("missing-worktree", "Session worktree is no longer registered.", key)
            )
        elif session["head"] != heads[owner] or session["last_seq"] < state.memory_revision:
            issues.append(
                finding(
                    "stale-session", "Session started from an older revision or project state.", key
                )
            )
        if owner != wt and session["head"] != snapshot["head"]:
            direction = relation(session["head"], snapshot["head"])
            if direction in {"diverged", "unknown"}:
                issues.append(
                    finding(
                        "incompatible-revision", "Session history diverged or is unavailable.", key
                    )
                )
            else:
                issues.append(
                    finding("different-revision", "Linked session uses another Git revision.", key)
                )
        if owner != wt and (shared := paths & dirty):
            issues.append(
                finding(
                    "working-overlap",
                    "Local edits overlap another worktree's session.",
                    key,
                    paths=sorted(shared),
                )
            )
    # Only sessions sharing a path can overlap. Keep pair and path order
    # stable since equal-priority findings compete for the same handoff budget.
    for i, left in enumerate(active):
        common: dict[int, list[str]] = {}
        for path in set(left["paths"]):
            for j in owners[path]:
                if j > i:
                    common.setdefault(j, []).append(path)
        for j in sorted(common):
            issues.append(
                finding(
                    "overlap",
                    "Active sessions share files.",
                    left["id"],
                    active[j]["id"],
                    paths=sorted(common[j]),
                )
            )
    return issues
