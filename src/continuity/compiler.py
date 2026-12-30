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
    terms,
)
from .base import Error, Json, canonical
from .privacy import Policy

SCHEMA = "continuity.handoff/v1"


@dataclass(frozen=True)
class Bundle:
    document: Json
    text: str
    tokens: int


def candidates(view: Json):
    def item(priority, kind, key, text, *, paths=(), status="", authority="observation"):
        return priority, {
            "kind": kind,
            "id": key,
            "text": text,
            "paths": list(paths),
            "status": status,
            "authority": authority,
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
        yield item(priority, "review", review["code"], detail.strip(), paths=review["paths"])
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
        for field, label in (
            ("why", "Reason"),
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
        )
    for run in view["runs"]:
        if not run["latest"] and run["outcome"] == "passed":
            continue
        body = run["task"] or "unscoped"
        for result in run["results"]:
            body += f" · {result['name']} {result['outcome']} (exit {result['exit']})"
        if run["stale"]:
            body += " · " + ", ".join(run["stale"])
        label = run["outcome"] if run["latest"] else "historical " + run["outcome"]
        if run["stale"]:
            label = "stale " + label
        yield item(95 if run["latest"] else 20, "check", run["id"], body, status=label)
        # An optional log excerpt must never price the exit status out of a
        # small handoff. It remains untrusted, even for a reviewed executable.
        for result in run["results"]:
            if result["excerpt"] and result["outcome"] != "passed":
                yield item(
                    60 if run["latest"] else 10,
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
        yield item(
            82,
            "failure",
            row["task"] or f"event-{row['seq']}",
            text,
            paths=row["paths"],
            authority="reported",
        )
    for row in view["sessions"]:
        if not row["ended"]:
            yield item(45, "session", row["id"], row["agent"], status="open", paths=row["paths"])
    for checkpoint in reversed(view["checkpoints"]):
        if checkpoint["worktree"] != view["worktree"]:
            continue
        details = [checkpoint["note"], *checkpoint["pending"]]
        if any(details):
            status = (
                "stale"
                if any(r["code"] == "stale-checkpoint" for r in view["reviews"])
                else "recorded"
            )
            yield item(
                64,
                "checkpoint",
                f"event-{checkpoint['seq']}",
                " · ".join(filter(None, details)),
                status=status,
                authority="reported",
                paths=checkpoint["paths"],
            )
        break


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
    retrieval = retrieval or Lexical()
    counter = counter or ByteEstimate(view["settings"]["bytes_per_token"])
    if counter.kind not in ("estimate", "tokenizer"):
        raise Error("A counter must distinguish estimate from tokenizer data.")
    ranked = []
    related_ids: set[str] = set()
    focus: set[str] = set()
    related_files: set[str] = set()
    query = terms(task)
    active = {
        row["id"]: row
        for row in view["records"]
        if row["state"] == "active" and row["authority"] != "suggestion" and not row["quarantined"]
    }
    if task.casefold() in active:
        focus.add(task.casefold())
    elif query:
        focus.update(
            key
            for key, row in active.items()
            if row["status"] and len(query & terms(row["text"])) * 2 >= len(query)
        )
    todo = list(focus)
    while todo:
        key = todo.pop()
        if key in related_ids or key not in active:
            continue
        related_ids.add(key)
        related_files.update(active[key]["paths"])
        todo.extend(active[key]["depends_on"])
    relevant_checks = {
        run["id"] for run in view["runs"] if run["latest"] and run["task"] in related_ids
    }
    for priority, item in candidates(view):
        score = retrieval.score(task, item)
        if not math.isfinite(score):
            raise Error("Retrieval score must be finite.")
        if item["kind"] == "check" and item["id"] in relevant_checks:
            # A scoped observation takes precedence over a similarly worded
            # claim, even when the task ID is an exact lexical match.
            priority += 110
        elif item["id"] in related_ids:
            priority += 16
            if item["kind"] in {"requirement", "constraint"}:
                priority += 56
            if item["kind"] == "decision":
                priority += 16
        if related_files.intersection(item["paths"]):
            priority += 7
        ranked.append((priority + 18 * min(4, max(0, score)), item))
    ranked.sort(key=lambda pair: -pair[0])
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

    def serialize() -> tuple[str, int]:
        payload = canonical(document) + "\n" if as_json else target.render(document)
        size = counter.count(payload)
        if type(size) is not int or size < 1:
            raise Error("Counter returned an invalid token count.")
        return payload, size

    output, used = serialize()
    if used > budget:
        raise Error(f"Header alone needs {used} tokens by this counter. Increase the budget.")
    if type(counter) is ByteEstimate and (as_json or type(target) is Portable):
        # Our default counter is additive in bytes. Only the omission count
        # changes width in the header. Custom adapters get full serialization.
        size = len(output.encode())
        for _, item in ranked:
            previous_count = document["omitted"]
            before = len(str(previous_count))
            delta = len(str(previous_count - 1)) - before
            if as_json:
                delta += len(canonical(item).encode()) + int(bool(document["items"]))
            else:
                delta += len(render_item(item).encode())
            if math.ceil((size + delta) / counter.bytes_per_token) <= budget:
                document["items"].append(item)
                document["omitted"] -= 1
                size += delta
        output, used = serialize()
        if used > budget:
            raise Error("Output exceeded budget. Retry with a higher budget.")
        return Bundle(document, output, used)
    for _, item in ranked:
        document["items"].append(item)
        document["omitted"] -= 1
        trial, amount = serialize()
        if amount <= budget:
            output, used = trial, amount
        else:
            document["items"].pop()
            document["omitted"] += 1
    return Bundle(document, output, used)
