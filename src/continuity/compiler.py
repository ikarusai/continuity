"""Budget the complete serialized payload, including wrappers, paths and final newline."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .adapters import (
    ADAPTERS,
    SAFETY,
    ByteEstimate,
    Counter,
    Lexical,
    ModelAdapter,
    Portable,
    Retrieval,
    render_item,
)
from .associations import Focus, resolve
from .base import Error, Json, canonical
from .privacy import Policy
from .state import KINDS

SCHEMA = "continuity.handoff/v1"


@dataclass(frozen=True)
class Bundle:
    document: Json
    text: str
    tokens: int


def candidates(view: Json):
    def item(priority, kind, key, text, *, paths=(), status="", authority="observation", **fields):
        return priority, {
            "kind": kind,
            "id": key,
            "text": text,
            "paths": list(paths),
            "status": status,
            "authority": authority,
            **fields,
        }

    for review in view["reviews"]:
        detail = " ".join(review["ids"]) + " " + review["message"]
        # Critical codes are always in the header. Spend the remaining budget
        # on actionable details such as conflicting file names and evidence.
        priority = (
            76
            if review["code"]
            in {"overlap", "working-overlap", "contradiction", "incompatible-revision"}
            else 42
        )
        yield item(
            priority,
            "review",
            review["code"],
            detail.strip(),
            paths=review["paths"],
            refs=review["ids"],
        )
    for row in reversed(view["records"]):
        if row["state"] != "active" or row["quarantined"]:
            continue
        score = {
            "requirement": 90,
            "constraint": 88,
            "decision": 83,
            "convention": 53,
            "dependency": 50,
            "task": 74,
            "issue": 72,
        }[row["kind"]]
        if row["authority"] == "suggestion":
            score = 15
        if row["status"] == "verified":
            score = 37
        text = row["text"]
        fields = {}
        if anchor := row.get("anchor"):
            fields["anchor"] = anchor
            text += " · Observed at " + (anchor["commit"] or "unborn")[:12]
            if anchor["overlay"]:
                text += " with local changes"
        if row["topic"]:
            fields.update(topic=row["topic"], value=row["value"])
            if row.get("scope"):
                fields["scope"] = row["scope"]
            scope = "/" + row["scope"] if row.get("scope") else ""
            text += f" · {row['topic']}{scope} {row['value']}".rstrip()
        if row["evidence"]:
            fields["evidence"] = row["evidence"]
        if row["depends_on"]:
            fields["depends_on"] = row["depends_on"]
        for field, label in (
            ("why", "Why"),
            ("progress_note", "Update"),
            ("supersedes", "Replaces"),
            ("evidence", "Evidence"),
            ("rejected", "Rejected"),
            ("depends_on", "Requires"),
            ("review", "Review"),
        ):
            value = row[field]
            if value:
                text += (
                    " · " + label + " " + (", ".join(value) if isinstance(value, list) else value)
                )
        yield item(
            score,
            row["kind"],
            row["id"],
            text,
            paths=row["paths"],
            status=row["status"] or "",
            authority=row["authority"],
            **fields,
        )
    cited = {
        row["evidence"] for row in view["records"] if row["state"] == "active" and row["evidence"]
    }
    for episode in (*view["failures"], *view.get("actions", [])):
        resolution = episode["resolution"]
        if resolution and resolution["evidence"]:
            cited.add(resolution["evidence"])
    for run in view["runs"]:
        referenced = run["id"] in cited
        # A shared check name may be used for several tasks in the same tree.
        latest = run["latest"] or run.get("task_latest", False)
        if not latest and not referenced and run["outcome"] == "passed":
            continue
        body = run["task"] or "unscoped"
        if run["results"]:
            body += " · " + ", ".join(
                f"{r['name']} {r['outcome']} (exit {r['exit']})" for r in run["results"]
            )
        if run["stale"]:
            body += " · " + ", ".join(run["stale"])
        relevant = latest or (referenced and run["current"])
        label = run["outcome"] if relevant else "historical " + run["outcome"]
        if run["stale"]:
            label = "stale " + label
        yield item(95 if relevant else 20, "check", run["id"], body, status=label)
        # An optional log excerpt must never price the exit status out of a
        # small handoff. It remains untrusted, even for a reviewed executable.
        for result in run["results"]:
            if result["excerpt"] and result["outcome"] != "passed":
                yield item(
                    60 if latest else 10,
                    "diagnostic",
                    run["id"],
                    result["name"] + " · " + result["excerpt"],
                    authority="reported",
                    status=label,
                )
    for f in view["git"]["files"]:
        yield item(
            45, "file", "", f"{f['status'].strip()} · {f['fingerprint'][:13]}", paths=[f["path"]]
        )
    for row in reversed(view["failures"]):
        text = " · ".join((row["error"], "Tried " + row["attempt"], row["outcome_text"]))
        fields = {"event_id": row["id"]}
        if failed := row.get("failed_run"):
            text += " · Failed " + failed
            fields["failed_run"] = failed
        if resolution := row["resolution"]:
            if resolution["cause"]:
                text += " · Cause " + resolution["cause"]
            text += " · Fix " + resolution["why"]
            fields["resolution"] = resolution
            if resolution["evidence"]:
                fields["evidence"] = resolution["evidence"]
                text += " · Evidence " + resolution["evidence"]
            else:
                text += " · Developer review"
        if row["status"] == "reopened":
            if regression := row.get("regression"):
                text += " · Failed again " + regression
                fields["regression"] = regression
            elif row.get("reopening"):
                text += " · Reopened " + row["reopening"]["why"]
        if retest := row.get("retested_by"):
            text += " · Retested by " + retest + ", resolution unconfirmed"
            fields["retested_by"] = retest
        yield item(
            82 if row["status"] != "resolved" else 52,
            "failure",
            row["task"] or row["id"],
            text,
            paths=row["paths"],
            authority="reported",
            status=row["status"],
            **fields,
        )
    for row in reversed(view.get("actions", [])):
        if row["worktree"] != view["worktree"] or row["status"] == "resolved":
            continue
        text = (row["task"] + " · " if row["task"] else "") + row["text"]
        fields = {}
        if row["resolution"] and (proof := row["resolution"]["evidence"]):
            text += " · Prior evidence " + proof
            fields["evidence"] = proof
        if regression := row.get("regression"):
            text += " · Failed again " + regression
            fields["regression"] = regression
        if row.get("reopening") and row["status"] == "reopened":
            text += " · Reopened " + row["reopening"]["why"]
        yield item(
            70,
            "action",
            row["id"],
            text,
            paths=row["paths"],
            status=row["status"],
            authority="reported",
            task=row["task"],
            **fields,
        )
    for row in view["sessions"]:
        if not row["ended"]:
            yield item(45, "session", row["id"], row["agent"], status="open", paths=row["paths"])
    for checkpoint in reversed(view["checkpoints"]):
        if checkpoint["worktree"] != view["worktree"]:
            continue
        if checkpoint["note"]:
            status = (
                "stale"
                if any(r["code"] == "stale-checkpoint" for r in view["reviews"])
                else "recorded"
            )
            yield item(
                64,
                "checkpoint",
                f"event-{checkpoint['seq']}",
                checkpoint["note"],
                status=status,
                authority="reported",
                paths=checkpoint["paths"],
            )
        break


def _ranked(view: Json, task: str, retrieval: Retrieval | None) -> tuple[Focus, list[Json]]:
    scorer = retrieval or Lexical(task)
    candidates_with_scores = []
    signals: dict[str, float] = {}
    for priority, item in candidates(view):
        score = scorer.score(task, item)
        if not math.isfinite(score):
            raise Error("Retrieval score must be finite.")
        score = min(4, max(0, score))
        if retrieval and score and item["kind"] in KINDS:
            signals[item["id"]] = score
        candidates_with_scores.append((priority, item, score))

    focus = resolve(view, task, signals)
    failing = {
        r["id"]
        for r in view["runs"]
        if r.get("task_latest", r["latest"]) and r["outcome"] != "passed"
    }
    linked = any(r["id"] in focus.related and r["depends_on"] for r in view["records"])
    governing = {
        "requirement": 370,
        "constraint": 365,
        "decision": 340,
        "dependency": 330,
        "convention": 320,
    }
    ranked = []
    attempts = set()
    for priority, item, score in candidates_with_scores:
        kind, key = item["kind"], item["id"]
        if kind == "review" and focus.related.intersection(item.pop("refs")):
            priority = 425 if key == "contradiction" else 305
        elif kind == "check" and key in focus.proofs:
            priority = 540 if key in failing else 510
        elif kind in governing and key in focus.related:
            priority = governing[kind]
        elif (
            not linked
            and focus.targets
            and item["authority"] == "developer"
            and kind in {"requirement", "constraint", "decision"}
            and (not item["paths"] or focus.paths.intersection(item["paths"]))
        ):
            # With no dependency links, reserve space for rules applying to the
            # same files and project-wide rules before any reported progress.
            priority = governing[kind] - 40
        elif kind in {"task", "issue"} and key in focus.targets[1:]:
            priority = 175
        elif kind == "action" and item["task"] in focus.related:
            priority = 225
        elif kind == "action" and not item["task"] and focus.paths.intersection(item["paths"]):
            priority = 190
        elif kind in {"task", "issue", "failure"} and key in focus.related:
            if kind == "failure":
                priority = 210 if key in attempts else 280
                attempts.add(key)
            else:
                priority = 245
        elif kind == "check" and focus.targets and key not in focus.proofs:
            priority = min(priority, 55)
        if focus.paths.intersection(item["paths"]):
            priority += 7
        # Keep each evidence group above unrelated lexical hits, even on shared paths.
        bonus = min(12, score * 18) if priority >= 200 else score * 18
        ranked.append((priority + bonus, item))
    ranked.sort(key=lambda pair: -pair[0])
    return focus, [pair[1] for pair in ranked]


def compile_bundle(
    view: Json,
    task: str,
    *,
    policy: Policy,
    budget: int | None = None,
    target: str | ModelAdapter = "generic",
    as_json: bool = False,
    counter: Counter | None = None,
    retrieval: Retrieval | None = None,
) -> Bundle:
    task = policy.text(task, required=True, limit=512)
    if isinstance(target, str):
        if target not in ADAPTERS:
            raise Error("Unknown handoff adapter.")
        target = ADAPTERS[target]
    if budget is None:
        budget = view["settings"]["budget"]
    if type(budget) is not int or not 64 <= budget <= 1_000_000:
        raise Error("Budget must be between 64 and 1,000,000.")
    counter = counter or ByteEstimate(view["settings"]["bytes_per_token"])
    if counter.kind not in ("estimate", "tokenizer"):
        raise Error("A counter must distinguish estimate from tokenizer data.")
    focus, ranked = _ranked(view, task, retrieval)
    previous = next(
        (c for c in reversed(view["checkpoints"]) if c["worktree"] == view["worktree"]), None
    )
    checkpoint = "none"
    if previous:
        checkpoint = (
            "stale" if any(r["code"] == "stale-checkpoint" for r in view["reviews"]) else "matching"
        )
    document = {
        "schema": SCHEMA,
        "to": target.name,
        "task": task,
        "revision": view["revision"],
        "checkpoint": checkpoint,
        "warnings": sorted({r["code"] for r in view["reviews"]}),
        "git": {k: view["git"][k] for k in ("branch", "head", "stamp")},
        "safety": SAFETY,
        "guidance": target.guidance,
        "meter": {"kind": counter.kind, "name": counter.name, "budget": budget},
        "omitted": len(ranked),
        "items": [],
    }

    if focus.targets:
        document["focus"] = list(focus.targets)
    if focus.uncertain:
        document["warnings"].append("ambiguous-task")
    if focus.unmatched:
        document["warnings"].append("no-task-match")

    def serialize() -> tuple[str, int]:
        payload = canonical(document) + "\n" if as_json else target.render(document)
        size = counter.count(payload)
        if type(size) is not int or size < 1:
            raise Error("Counter returned an invalid token count.")
        return payload, size

    output, used = serialize()
    if used > budget:
        raise Error(f"Header alone needs {used} tokens by this counter. Increase the budget.")
    # If the full report cannot fit, keep the failed approach intact and label it
    # separately. The omitted count still includes the source report.
    attempts = {
        f["id"]: f
        for f in view["failures"]
        if f["task"] in focus.related and f["status"] in {"open", "reopened"}
    }

    def variants(item: Json):
        yield item
        if item["kind"] == "failure" and item["event_id"] in attempts:
            source = attempts[item["event_id"]]
            yield {
                "kind": "attempt",
                "id": source["id"],
                "task": source["task"],
                "text": source["attempt"],
                "authority": "reported",
                "status": "failed",
                "paths": [],
            }

    # Default rendering is byte-additive given the preceding *selected* item.
    # Custom adapters and tokenizers get full serialization on every attempt.
    fast = type(counter) is ByteEstimate and (as_json or type(target) is Portable)
    size = len(output.encode())
    selected = document["items"]
    for source in ranked:
        for item in variants(source):
            old = document["omitted"]
            new = old - int(item is source)
            if fast:
                delta = len(str(new)) - len(str(old))
                if as_json:
                    delta += len(canonical(item).encode()) + int(bool(selected))
                else:
                    last = selected[-1] if selected else None
                    delta += len(
                        render_item(item, grouped=bool(focus.targets), previous=last).encode()
                    )
                if math.ceil((size + delta) / counter.bytes_per_token) > budget:
                    continue
                size += delta
            selected.append(item)
            document["omitted"] = new
            if not fast and serialize()[1] > budget:
                selected.pop()
                document["omitted"] = old
                continue
            break
    output, used = serialize()
    if used > budget:
        raise Error("Output exceeded budget. Retry with a higher budget.")

    # Account for missing prerequisites and proofs separately from optional history.
    # Only trim the tail if the warning itself needs space. Recompute the gaps after
    # each trim, since the removed item could be a prerequisite too.
    if document["omitted"]:
        required = {("check", key) for key in focus.proofs}
        for row in view["records"]:
            key = row["id"]
            if key in focus.related and key not in focus.targets:
                required.add((row["kind"], key))
        limit = 3
        while True:
            included = {(i["kind"], i["id"]) for i in document["items"]}
            cited = {
                ("check", i[field])
                for i in document["items"]
                for field in ("evidence", "failed_run", "regression", "retested_by")
                if i.get(field)
            }
            missing = sorted(key for _, key in (required | cited) - included)
            if not missing:
                if "missing" in document:
                    del document["missing"]
                    document["warnings"].remove("incomplete-context")
                    output, used = serialize()
                break
            if "missing" not in document:
                document["warnings"].append("incomplete-context")
            document["missing"] = missing[:limit]
            output, used = serialize()
            if used <= budget:
                break
            if limit > 1:
                limit -= 1
            elif document["items"]:
                removed = document["items"].pop()
                document["omitted"] += int(removed["kind"] != "attempt")
            elif limit:
                limit = 0
            else:
                raise Error(f"Header with warnings needs {used} tokens. Increase the budget.")
    return Bundle(document, output, used)
