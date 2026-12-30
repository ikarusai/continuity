"""Local task discovery over the same filtered facts available to the recipient."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from graphlib import TopologicalSorter
from itertools import pairwise

from .adapters import tokens
from .base import Json

# Drop function words, keeping quantities, domain terms and negation.
_FILLER = frozenset(
    "about am an are as at be been being by can could did do does during had has have here "  # noqa: SIM905
    "how if in into is it its me my of on or our out she should still such than their them "
    "then there these they those through to very was we were what when where which who why "
    "will would you your".split()
)


def _tokens(text: str) -> list[str]:
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text.replace("[redacted]", " "))
    result = []
    for word in tokens(text):
        if word in _FILLER:
            continue
        if len(word) > 4 and word.endswith("ies"):
            word = word[:-3] + "y"
        elif len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
            word = word[:-1]
        result.append(word)
    return result


def _words(text: str) -> set[str]:
    return set(_tokens(text))


def _phrases(tokens: list[str]) -> set[tuple[str, str]]:
    return set(pairwise(tokens))


@dataclass
class Focus:
    targets: tuple[str, ...] = ()
    related: set[str] = field(default_factory=set)
    paths: set[str] = field(default_factory=set)
    proofs: set[str] = field(default_factory=set)
    uncertain: bool = False
    unmatched: bool = False


def _rank(
    view: Json, tokens: list[str], active: dict[str, Json], signals: dict[str, float]
) -> list[tuple[float, str]]:
    """Propagate only query matches up the DAG, never whole transitive documents."""
    query = set(tokens)
    phrases = _phrases(tokens)
    hints = defaultdict(set)
    for run in view["runs"]:
        if run.get("task_latest", run["latest"]) and run["task"] in active:
            for check in run["checks"]:
                hints[run["task"]].update(query & _words(check["name"]))
    for f in view["failures"]:
        if f["task"] in active:
            report = [f["error"], f["attempt"], f["outcome_text"]]
            if resolution := f["resolution"]:
                report.extend([resolution["cause"], resolution["why"]])
            hints[f["task"]].update(query & _words(" ".join(report)))
    for action in view.get("actions", []):
        if (
            action["task"] in active
            and action["worktree"] == view["worktree"]
            and action["status"] != "resolved"
        ):
            hints[action["task"]].update(query & _words(action["text"]))

    graph = {k: [d for d in r["depends_on"] if d in active] for k, r in active.items()}
    profiles: dict[str, dict[str, float]] = {}
    semantic: dict[str, float] = {}
    tasks = {}
    frequency: Counter[str] = Counter()
    hint_frequency: Counter[str] = Counter()
    for key in TopologicalSorter(graph).static_order():
        row = active[key]
        # Reports may help locate a task. They cannot change a dependency or its authority.
        details = " ".join([row["why"], *row["paths"]])
        matches = dict.fromkeys(query & _words(details), 0.65)
        content = " ".join((key, row["text"], row["topic"], row["value"], row.get("scope", "")))
        matches.update(dict.fromkeys(query & _words(content), 1.0))
        strength = signals.get(key, 0.0)
        for dep in graph[key]:
            strength = max(strength, semantic[dep])
            for word, weight in profiles[dep].items():
                # Repeated agreement helps, but one ubiquitous term cannot dominate.
                matches[word] = min(1.75, matches.get(word, 0.0) + 0.85 * weight)
        profiles[key] = matches
        semantic[key] = strength
        if row["status"]:
            tasks[key] = matches
            frequency.update(matches.keys())
            hint_frequency.update(hints[key] | matches.keys())

    weights = {word: math.log((len(tasks) + 1) / count) for word, count in frequency.items()}
    ranked = []
    for key, matches in tasks.items():
        score = math.fsum(weights[word] * amount for word, amount in matches.items())
        # A word in a report must not dilute its weight in an approved rule.
        # Keep these low-confidence hits local to the reporting task.
        score += 0.45 * math.fsum(
            math.log((len(tasks) + 1) / hint_frequency[word])
            for word in hints[key] - matches.keys()
        )
        score += 2 * semantic[key]
        # A shared phrase in a task title is stronger than scattered word hits.
        if phrases and len(matches) >= 2:
            score += len(phrases & _phrases(_tokens(active[key]["text"])))
        if score > 0:
            ranked.append((score, key))
    return sorted(ranked, key=lambda pair: (-pair[0], pair[1]))


def resolve(view: Json, task: str, signals: dict[str, float]) -> Focus:
    active = {
        row["id"]: row
        for row in view["records"]
        if row["state"] == "active" and row["authority"] != "suggestion" and not row["quarantined"]
    }
    exact = task.casefold()
    unmatched = False
    if exact in active:
        targets = (exact,)
    else:
        targets = tuple(
            k for k, r in active.items() if r["status"] and r["text"].casefold() == exact
        )
        if not targets and any(r["status"] for r in active.values()):
            query = _tokens(task)
            if query or signals:
                ranked = _rank(view, query, active, signals)
                unmatched = not ranked
                # Offer close alternatives instead of asserting the first one is correct.
                targets = tuple(k for score, k in ranked[:3] if score >= ranked[0][0] * 0.85)

    result = Focus(targets=targets[:3], uncertain=len(targets) > 1, unmatched=unmatched)
    # Keep alternatives visible without interleaving several partial evidence sets.
    todo = list(result.targets[:1])
    while todo:
        key = todo.pop()
        if key in result.related or key not in active:
            continue
        result.related.add(key)
        result.paths.update(active[key]["paths"])
        if proof := active[key]["evidence"]:
            result.proofs.add(proof)
        todo.extend(active[key]["depends_on"])
        for reason in active[key]["review"]:
            if reason.startswith("conflict:"):
                todo.append(reason.removeprefix("conflict:"))
    result.proofs.update(
        r["id"]
        for r in view["runs"]
        if r.get("task_latest", r["latest"]) and r["task"] in result.related
    )
    for entry in view["failures"]:
        if entry["task"] in result.related and entry["resolution"]:
            if run_id := entry["resolution"]["evidence"]:
                result.proofs.add(run_id)
            if regression := entry.get("regression"):
                result.proofs.add(regression)
    return result
