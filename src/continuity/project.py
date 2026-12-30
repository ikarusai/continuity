"""Application service shared by the CLI, offline dashboard and Python clients."""

from __future__ import annotations

import math
from pathlib import Path

from . import checks, experience
from .base import Error, Json, canonical, digest
from .git import Git
from .legacy import read_brief
from .privacy import Policy, private_terms, safe_id, scrub, suspicious
from .state import KINDS, PROGRESS, State, checkpoint_checks
from .store import SCHEMA, Store, Transaction
from .view import assess
from .view import observe as capture_anchor


def _confirm(approved: bool) -> None:
    if approved is not True:
        raise Error("Review the operation first. Explicit approval is required.")


def _replacement(state: State, target: str | None, kind: str, key: str, deps: list[str]) -> None:
    if not target:
        return
    old = state.record(target)
    if old["kind"] != kind or target == key or target in deps or kind in {"task", "issue"}:
        raise Error(
            "Replace a different, active non-task record of the same kind without depending on it."
        )


def _record(
    tx: Transaction,
    state: State,
    policy: Policy,
    key: str,
    kind: str,
    text: str,
    *,
    paths=(),
    depends_on=(),
    developer: bool = False,
    topic: str = "",
    value: str = "",
    scope: str = "",
    why: str = "",
    rejected=(),
    supersedes: str | None = None,
    legacy: Json | None = None,
    anchor: Json | None = None,
) -> Json:
    safe_id(key)
    policy.guard_id(key)
    policy.guard_id(topic)
    if key in state.records:
        raise Error("Memory ID already exists. Use a new ID and explicit supersession.")
    if kind not in KINDS:
        raise Error("Unknown memory kind.")
    if topic:
        safe_id(topic)
    if scope:
        safe_id(scope)
        policy.guard_id(scope)
    if (value or scope) and not topic:
        raise Error("Provide a topic for the comparison value or scope.")
    if kind == "decision" and not why.strip() and not legacy:
        raise Error("Explain the decision with --why.")
    if supersedes and not developer:
        raise Error("Only a developer can supersede a record.")
    if len(rejected) > 16 or len(depends_on) > 64:
        raise Error("Limit rejected options to 16 and dependencies to 64.")
    deps = sorted(set(depends_on))
    for dep in deps:
        state.record(dep)
    _replacement(state, supersedes, kind, key, deps)
    quarantined = any(suspicious(s) for s in (text, value, why, *rejected))
    if quarantined and developer:
        raise Error("Instruction-like text cannot be authoritative. Rephrase it as a project fact.")
    record = {
        "id": key,
        "kind": kind,
        "text": policy.text(text, required=True),
        "authority": "developer"
        if developer
        else ("agent" if kind in {"task", "issue"} and not legacy else "suggestion"),
        "paths": policy.paths(paths, strict=True),
        "depends_on": deps,
        "topic": topic,
        "value": policy.text(value, limit=256),
        **({"scope": scope} if scope else {}),
        "why": policy.text(why),
        "rejected": [policy.text(x, required=True) for x in rejected],
        "supersedes": supersedes,
        "legacy": legacy,
        **({"anchor": anchor} if anchor else {}),
        "quarantined": quarantined,
    }
    event = tx.append("memory.add", record, version=2 if anchor or scope else 1)
    state.apply(event)
    return event


class Project:
    def __init__(self, path: Path | str = "."):
        self.git = Git(path)
        self.terms = private_terms(self.git.root)
        self.store = Store(self.git.project, self.git.worktree, self.git.root)

    def _policy(self, state: State) -> Policy:
        return Policy(state.patterns, self.git.ignored, self.terms)

    def _view(self, state: State, policy: Policy, registered: dict[str, Json]) -> Json:
        invalid = set()
        for (tree, name), checksum in state.configs.items():
            if tree == self.git.worktree and checksum is not None:
                try:
                    checks.validate(registered.get(name, {}), checksum, observation=True)
                except (Error, OSError):
                    invalid.add(name)
        return assess(self.git, state, policy, invalid)

    def status(self) -> Json:
        with self.store.transaction() as tx:
            state = State.replay(tx.events)
            registered = tx.checks()
        return self._view(state, self._policy(state), registered)

    def doctor(self) -> Json:
        events = self.store.inspect()
        view = self.status()
        warnings = [
            issue["code"]
            if issue["code"] != "invalid-check"
            else "invalid-check:" + issue["ids"][0]
            for issue in view["reviews"]
        ]
        with self.store.transaction() as tx:
            state = State.replay(tx.events)
            specs = tx.checks()
            for name, spec in specs.items():
                try:
                    checks.validate(spec, state.configs.get((self.git.worktree, name)))
                except (Error, OSError):
                    if "invalid-check:" + name not in warnings:
                        warnings.append("invalid-check:" + name)
            if set(view["checks"]) != specs.keys():
                warnings.append("missing-check-registration")
        return {
            "storage": "ok",
            "schema": SCHEMA,
            "events": len(events),
            "head": view["git"]["head"],
            "branch": view["git"]["branch"],
            "worktrees": view["worktree_count"],
            "checks": view["checks"],
            "reviews": warnings,
            "legacy_ledger": (self.git.root / ".ikarus-continuity.json").is_file(),
            "backups": len(self.store.backups()),
            "adapters": ["codex", "claude-code", "chatgpt", "local", "generic"],
            "integration": "offline text and JSON only",
            "configuration": view["settings"],
        }

    def _anchor(
        self, tx: Transaction, state: State, policy: Policy, paths: list[str], evidence: str | None
    ) -> Json:
        if not paths:
            raise Error("Supply at least one visible path for an implementation observation.")
        if evidence is None:
            snapshot = self.git.snapshot(policy)
        else:
            view = self._view(state, policy, tx.checks())
            if not any(r["id"] == evidence and r["current"] for r in view["runs"]):
                raise Error("Use a current passing check as observation evidence.")
            snapshot = view["git"]
        if snapshot["restricted_tracked"]:
            raise Error("Restricted tracked changes prevent a complete observation.")
        return capture_anchor(snapshot, paths, evidence)

    def record(
        self,
        key: str,
        kind: str,
        text: str,
        *,
        expected: int | None = None,
        observe: bool | None = None,
        evidence: str | None = None,
        **fields,
    ) -> Json:
        if "legacy" in fields or "anchor" in fields:
            raise Error("Use import-brief for legacy records or observe for a new Git anchor.")
        with self.store.transaction(expected) as tx:
            state = State.replay(tx.events)
            policy = self._policy(state)
            paths = policy.paths(fields.get("paths", ()), strict=True)
            fields["paths"] = paths
            if observe is None:
                observe = (kind == "dependency" and bool(paths)) or evidence is not None
            if observe:
                if kind in {"task", "issue"}:
                    raise Error("Link task evidence with the task command.")
                fields["anchor"] = self._anchor(tx, state, policy, paths, evidence)
            elif evidence is not None:
                raise Error("Observation evidence requires a Git anchor.")
            return _record(tx, state, policy, key, kind, text, **fields)

    def reanchor(
        self,
        key: str,
        why: str,
        *,
        paths=(),
        evidence: str | None = None,
        approved: bool = False,
        expected: int | None = None,
    ) -> Json:
        """Explicitly attest or refresh an observation without rewriting its source."""
        _confirm(approved)
        with self.store.transaction(expected) as tx:
            state = State.replay(tx.events)
            row = state.record(key)
            if row["authority"] != "developer" or row["status"]:
                raise Error("Choose an active developer observation, not a task or suggestion.")
            policy = self._policy(state)
            selected = policy.paths(paths or row["paths"], strict=True)
            old_proof = row["evidence"]
            if old_proof and not evidence:
                raise Error("Supply current evidence for this check-backed observation.")
            anchor = self._anchor(tx, state, policy, selected, evidence)
            return tx.append(
                "memory.anchor",
                {
                    "id": key,
                    "paths": selected,
                    "anchor": anchor,
                    "why": policy.text(why, required=True),
                },
                version=2,
            )

    def review(
        self,
        key: str,
        action: str,
        *,
        supersedes: str | None = None,
        approved: bool = False,
        expected: int | None = None,
    ) -> Json:
        _confirm(approved)
        with self.store.transaction(expected) as tx:
            state = State.replay(tx.events)
            item = state.record(key)
            if item["authority"] != "suggestion" or action not in ("accept", "dismiss"):
                raise Error("Only an active suggestion can be accepted or dismissed.")
            if action == "accept":
                if item["quarantined"] or (item["legacy"] and item["legacy"]["review"]):
                    raise Error("Write a fresh developer record after reviewing this input.")
                if item["kind"] == "decision" and not item["why"]:
                    raise Error(
                        "Record a new decision with its reason before dismissing the suggestion."
                    )
                _replacement(state, supersedes, item["kind"], key, item["depends_on"])
                # Review the proposed transition, including the current prerequisite
                # versions. Accepting a prerequisite after import is normal. It
                # cannot retroactively authorize its downstream suggestions.
                state.reviewed[key] = state.revision + 1
                item["authority"] = "developer"
                if supersedes:
                    state.records[supersedes].update(
                        state="superseded", replaced_by=key, updated=state.revision + 1
                    )
                view = self._view(state, self._policy(state), tx.checks())
                if any(r["id"] == key and r["review"] for r in view["records"]):
                    raise Error("Resolve stale evidence or prerequisites before accepting.")
            elif supersedes:
                raise Error("Dismissal cannot supersede other records.")
            return tx.append(
                "memory.review", {"id": key, "action": action, "supersedes": supersedes}
            )

    def relink(
        self,
        key: str,
        depends_on: list[str],
        why: str,
        *,
        approved: bool = False,
        expected: int | None = None,
    ) -> Json:
        """Explicitly re-review a record after an upstream change. Preserve its old links."""
        _confirm(approved)
        with self.store.transaction(expected) as tx:
            state = State.replay(tx.events)
            row = state.record(key)
            if len(depends_on) > 64 or row["authority"] == "suggestion":
                raise Error("Choose an accepted record and up to 64 prerequisites.")
            deps = sorted(set(depends_on))
            for dep in deps:
                if state.record(dep)["authority"] == "suggestion":
                    raise Error("Resolve prerequisite suggestions first.")
            state.dependency_order(key, deps)
            return tx.append(
                "memory.relink",
                {
                    "id": key,
                    "depends_on": deps,
                    "why": self._policy(state).text(why, required=True),
                },
            )

    def import_brief(
        self, path: Path, *, approved: bool = False, expected: int | None = None
    ) -> list[str]:
        _confirm(approved)
        with self.store.transaction(expected) as tx:
            state = State.replay(tx.events)
            policy = self._policy(state)
            head = self.git.ref()[0]
            entries = read_brief(path, head)
            policy.consider(path for row in entries for path in row["paths"])
            policy.prepare(
                policy.mask(scrub(row["text"]))
                for row in entries
                if len(row["text"]) <= 2000 and not suspicious(row["text"])
            )
            for row in entries:
                _record(tx, state, policy, **row)
            if head != self.git.ref()[0]:
                raise Error("HEAD changed during import. Nothing imported.")
            return [row["key"] for row in entries]

    def task(
        self,
        key: str,
        status: str,
        *,
        evidence: str | None = None,
        note: str = "",
        expected: int | None = None,
    ) -> Json:
        if status not in PROGRESS or (status == "verified") != bool(evidence):
            raise Error("Only verified tasks require --evidence run-N.")
        with self.store.transaction(expected) as tx:
            state = State.replay(tx.events)
            item = state.record(key, task=True)
            policy = self._policy(state)
            if status == "verified":
                view = self._view(state, policy, tx.checks())
                run = next((r for r in view["runs"] if r["id"] == evidence), None)
                if (
                    not run
                    or not run["current"]
                    or run["task"] != key
                    or run["seq"] < item["updated"]
                ):
                    raise Error("Use a current, passing check for this task after its last update.")
                if item["authority"] == "suggestion" or item["quarantined"]:
                    raise Error("Review the suggested task before completing it.")
                row = next(r for r in view["records"] if r["id"] == key)
                if any(reason != "evidence-stale" for reason in row["review"]):
                    raise Error("Review task prerequisites first.")
            return tx.append(
                "task.update",
                {"id": key, "status": status, "evidence": evidence, "note": policy.text(note)},
            )

    def exclude(self, pattern: str) -> Json:
        if (
            not pattern
            or len(pattern) > 256
            or scrub(pattern) != pattern
            or pattern.startswith(("/", "!"))
            or ".." in pattern.split("/")
        ):
            raise Error("Use a relative exclusion path or glob without personal data.")
        with self.store.transaction() as tx:
            return tx.append("policy.exclude", {"pattern": pattern})

    def settings(self, *, budget: int | None = None, bytes_per_token: float | None = None) -> Json:
        if budget is not None and not 64 <= budget <= 1_000_000:
            raise Error("Budget must be between 64 and 1,000,000.")
        if bytes_per_token is not None and (
            not math.isfinite(bytes_per_token) or not 0.5 <= bytes_per_token <= 16
        ):
            raise Error("Bytes per estimated token must be between 0.5 and 16.")
        with self.store.transaction() as tx:
            current = State.replay(tx.events).settings
            updated = {
                "budget": budget or current["budget"],
                "bytes_per_token": bytes_per_token or current["bytes_per_token"],
            }
            if current != updated:
                tx.append("settings", updated)
            return updated

    def failure(
        self,
        error: str,
        attempt: str,
        outcome: str,
        *,
        task: str | None = None,
        paths=(),
        run: str | None = None,
        expected: int | None = None,
    ) -> Json:
        with self.store.transaction(expected) as tx:
            state = State.replay(tx.events)
            policy = self._policy(state)
            if run is not None:
                source = state.runs.get(run)
                if (
                    not source
                    or source["outcome"] != "failed"
                    or source["worktree"] != self.git.worktree
                    or (task is not None and source["task"] != task)
                ):
                    raise Error("Link a failed run for this task in this checkout.")
                task = source["task"]
            if task is not None:
                state.record(task, task=True)
            return tx.append(
                "failure",
                {
                    "task": task,
                    "paths": policy.paths(paths, strict=True),
                    "error": policy.text(error, required=True),
                    "attempt": policy.text(attempt, required=True),
                    "outcome_text": policy.text(outcome, required=True),
                    **({"failed_run": run} if run else {}),
                },
                version=2 if run else 1,
            )

    def _experience(self, state: State, key: str) -> Json:
        row = state.experiences.get(key)
        if not row or row["worktree"] != self.git.worktree:
            raise Error("Choose a failure or action ID from this checkout.")
        return row

    def resolve(
        self,
        key: str,
        why: str,
        *,
        cause: str = "",
        evidence: str | None = None,
        approved: bool = False,
        expected: int | None = None,
    ) -> Json:
        """Record a reviewed fix. A manual resolution never marks the task verified."""
        _confirm(approved)
        with self.store.transaction(expected) as tx:
            state = State.replay(tx.events)
            entry = self._experience(state, key)
            policy = self._policy(state)
            view = self._view(state, policy, tx.checks())
            rows = view["failures"] if "error" in entry else view["actions"]
            current = next(r for r in rows if r["id"] == key)
            if current["status"] == "resolved":
                raise Error("This item is already resolved. Reopen it before another resolution.")
            if evidence is not None:
                runs = {r["id"]: r for r in view["runs"]}
                records = {r["id"]: r for r in view["records"]}
                if evidence not in runs or not experience.supports(
                    current, runs[evidence], runs, records
                ):
                    raise Error(
                        "Use a newer current pass for this task covering the failed checks."
                    )
            if cause and "error" not in entry:
                raise Error("Only failures have a cause.")
            return tx.append(
                "experience.resolve",
                {
                    "id": key,
                    "cause": policy.text(cause),
                    "why": policy.text(why, required=True),
                    "evidence": evidence,
                },
                version=2,
            )

    def reopen(
        self, key: str, why: str, *, approved: bool = False, expected: int | None = None
    ) -> Json:
        _confirm(approved)
        with self.store.transaction(expected) as tx:
            state = State.replay(tx.events)
            entry = self._experience(state, key)
            resolution = entry["resolution"]
            if not resolution or entry.get("reopening", entry)["seq"] > resolution["seq"]:
                raise Error("Only a previously resolved item can be reopened.")
            return tx.append(
                "experience.reopen",
                {"id": key, "why": self._policy(state).text(why, required=True)},
                version=2,
            )

    def start(self, key: str, agent: str, paths=(), *, expected: int | None = None) -> Json:
        safe_id(key)
        with self.store.transaction(expected) as tx:
            state = State.replay(tx.events)
            if key in state.sessions:
                raise Error("Session IDs are unique. Choose another ID.")
            policy = self._policy(state)
            snapshot = self.git.snapshot(policy)
            policy.guard_id(key)
            selected = policy.paths(paths, strict=True) or [f["path"] for f in snapshot["files"]]
            return tx.append(
                "session.start",
                {
                    "id": key,
                    "agent": policy.text(agent, limit=80, required=True),
                    "paths": selected,
                    "head": snapshot["head"],
                    "stamp": snapshot["stamp"],
                },
            )

    def end(self, key: str, *, other_worktree: bool = False) -> Json:
        with self.store.transaction() as tx:
            State.replay(tx.events).session(key, None if other_worktree else self.git.worktree)
            return tx.append("session.end", {"id": key})

    def checkpoint(
        self,
        *,
        session: str | None = None,
        task: str | None = None,
        note: str = "",
        pending=(),
        paths=(),
        milestones=(),
        expected: int | None = None,
    ) -> Json:
        with self.store.transaction(expected) as tx:
            state = State.replay(tx.events)
            if session:
                state.session(session, self.git.worktree)
            if task is not None:
                state.record(task, task=True)
            policy = self._policy(state)
            view = self._view(state, policy, tx.checks())
            verified = {
                r["id"]: r["evidence"] for r in view["records"] if r["status"] == "verified"
            }
            if set(milestones) - verified.keys():
                raise Error("Milestones must reference tasks with current passing evidence.")
            selected = policy.paths(paths, strict=True) or [f["path"] for f in view["git"]["files"]]
            return tx.append(
                "checkpoint",
                {
                    "session": session,
                    **({"task": task} if task else {}),
                    "git": view["git"],
                    "paths": selected,
                    "note": policy.text(note),
                    "milestones": {k: verified[k] for k in (milestones or sorted(verified))},
                    "pending": [policy.text(t, required=True) for t in pending],
                    "open": [
                        r["id"]
                        for r in view["records"]
                        if r["state"] == "active"
                        and r["status"] in {"pending", "claimed", "failed"}
                    ],
                    "checks": checkpoint_checks(view["runs"]),
                    "reviews": sorted({r["code"] for r in view["reviews"]} - {"stale-checkpoint"}),
                },
                version=2 if task else 1,
            )

    def register(
        self,
        name: str,
        argv: list[str],
        *,
        timeout: int = 120,
        capture: bool = False,
        replace: bool = False,
    ) -> Json:
        safe_id(name)
        policy = Policy((), self.git.ignored, self.terms)
        policy.guard_id(name)
        if any(policy.mask(a) != a for a in argv[1:]):
            raise Error("Remove private terms from the check arguments.")
        spec = checks.configuration(argv, timeout, capture, self.git.root)
        with self.store.transaction() as tx:
            if (name in tx.checks()) != replace:
                raise Error("Use --replace only when changing a registered check.")
            tx.set_check(name, spec)
        return {
            "name": name,
            "spec": digest(canonical(spec)),
            "capture": capture,
            "timeout": timeout,
        }

    def remove_check(self, name: str) -> None:
        with self.store.transaction() as tx:
            if name not in tx.checks():
                raise Error("Unknown check.")
            tx.set_check(name, None)

    def plan(self, names=()) -> dict[str, Json]:
        with self.store.transaction() as tx:
            return self._plan(tx, State.replay(tx.events), names)

    def preview(self, plan: dict[str, Json]) -> dict[str, Json]:
        """Present the executable identity even when its home directory is private."""
        with self.store.transaction() as tx:
            policy = self._policy(State.replay(tx.events))
        preview = {}
        for name, spec in plan.items():
            policy.guard_id(name)
            executable, *arguments = spec["argv"]
            shown = policy.mask(scrub(executable))
            if shown != executable:
                shown = "[private directory]/" + policy.text(Path(executable).name)
            visible = [policy.text(arg, limit=4096) for arg in arguments]
            preview[name] = {
                "argv": [shown, *visible],
                "executable_sha256": spec["binary"],
                "masked_arguments": visible != arguments,
                "timeout": spec["timeout"],
                "capture": spec["capture"],
            }
        return preview

    def _plan(self, tx: Transaction, state: State, names) -> dict[str, Json]:
        registered = tx.checks()
        if not registered:
            raise Error(
                "No checks registered here. Use continuity check add NAME -- PROGRAM ARG ..."
            )
        if set(names) - registered.keys():
            raise Error("Unknown check in this worktree.")
        chosen = {n: registered[n] for n in sorted(set(names) or registered)}
        for name, spec in chosen.items():
            checks.validate(spec, state.configs.get((self.git.worktree, name)))
        return chosen

    def verify(
        self,
        names=(),
        *,
        task: str | None = None,
        approved: bool = False,
        expected: int | None = None,
        plan_digest: str | None = None,
    ) -> Json:
        _confirm(approved)
        with self.store.transaction(expected) as tx:
            state = State.replay(tx.events)
            policy = self._policy(state)
            if task:
                state.record(task, task=True)
            plan = self._plan(tx, state, names)
            if plan_digest and plan_digest != digest(canonical(plan)):
                raise Error("Check plan changed after review. Review the commands again.")
            before = self.git.snapshot(policy)
            if before["restricted_tracked"]:
                raise Error("Restricted tracked changes prevent a reliable pass.")
            if any("U" in f["status"] or f["status"] in ("AA", "DD") for f in before["files"]):
                raise Error("Resolve unmerged files before running checks.")
            event = tx.append(
                "check.start",
                {
                    "task": task,
                    "git": before,
                    "checks": [
                        {"name": name, "spec": digest(canonical(spec))}
                        for name, spec in plan.items()
                    ],
                },
            )
            run_id = f"run-{event['seq']}"
        # No database lock while running arbitrary developer-authorized programs.
        results = []
        for name, spec in plan.items():
            checks.validate(spec, state.configs.get((self.git.worktree, name)))
            results.append(checks.execute(name, spec, self.git.root, policy))
        unchanged_executables = True
        for name, spec in plan.items():
            try:
                checks.validate(
                    spec, state.configs.get((self.git.worktree, name)), observation=True
                )
            except (Error, OSError):
                unchanged_executables = False
        with self.store.transaction() as tx:
            fresh = State.replay(tx.events)
            if run_id not in fresh.runs or tx.events[event["seq"] - 1]["hash"] != event["hash"]:
                raise Error("History changed during verification. Discarding this run.")
            current_policy = self._policy(fresh)
            after = self.git.snapshot(current_policy)
            registered = tx.checks()
            stable = (
                unchanged_executables
                and before["stamp"] == after["stamp"]
                and state.patterns == fresh.patterns
                and all(
                    registered.get(k) == v
                    and fresh.config_updated.get((self.git.worktree, k))
                    == state.config_updated.get((self.git.worktree, k))
                    for k, v in plan.items()
                )
                and (not task or fresh.records[task]["updated"] == state.records[task]["updated"])
            )
            for result in results:
                result["excerpt"] = current_policy.text(result["excerpt"])
            passed = all(result["outcome"] == "passed" for result in results)
            outcome = ("passed" if passed else "failed") if stable else "unstable"
            prior = next(
                (
                    run
                    for run in reversed(state.runs.values())
                    if run["worktree"] == self.git.worktree
                    and run["task"] == task
                    and [c["name"] for c in run["checks"]] == list(plan)
                ),
                None,
            )
            comparison = None
            if prior:
                comparison = {
                    "id": prior["id"],
                    "outcome": prior["outcome"],
                    "same_tree": before["stamp"] == prior["git"]["stamp"],
                    "same_commands": prior["checks"] == event["data"]["checks"],
                    "same_output": [r["output_hash"] for r in prior["results"]]
                    == [r["output_hash"] for r in results],
                }
            body = {
                "run": run_id,
                "results": results,
                "after": after["stamp"],
                "outcome": outcome,
                "previous": comparison,
            }
            tx.append("check.finish", body)
            return body

    def presentation(self, task: str, **options):
        from .compiler import compile_bundle

        with self.store.transaction() as tx:
            state = State.replay(tx.events)
            registered = tx.checks()
        policy = self._policy(state)
        view = self._view(state, policy, registered)
        return view, compile_bundle(view, task, policy=policy, **options)

    def bundle(self, task: str, **options):
        return self.presentation(task, **options)[1]
