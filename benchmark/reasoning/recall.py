"""Run Switchyard with query variants. Invoke from this directory or the checkout."""

from __future__ import annotations

import json
import math
import os
import sys
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "benchmark")]

import long_run as fixture  # noqa: E402

from continuity.adapters import ADAPTERS, terms  # noqa: E402
from continuity.project import Project  # noqa: E402

BUDGETS = (*fixture.BUDGETS, 8000)
VARIANTS = json.loads((HERE / "queries.json").read_text(encoding="utf-8"))


def candidates(view, *, include_prerequisites):
    """Build two small indexes for a diagnostic, using the filtered view only."""
    rows = {
        r["id"]: r
        for r in view["records"]
        if r["state"] == "active" and r["authority"] != "suggestion" and not r["quarantined"]
    }
    index = {}
    for key, task in rows.items():
        if task["kind"] != "task":
            continue
        words = terms(task["text"])
        if include_prerequisites:
            for dep in task["depends_on"]:
                if dep in rows:
                    words.update(terms(rows[dep]["text"]))
        index[key] = words
    return index


def rank(query, index):
    """One fixed scoring rule. Ambiguous or zero-overlap queries give no answer."""
    frequencies = Counter(word for doc in index.values() for word in doc)
    weights = {word: math.log((len(index) + 1) / (df + 1)) for word, df in frequencies.items()}
    query_terms = terms(query)
    scores = sorted(
        ((math.fsum(weights[w] for w in doc & query_terms), k) for k, doc in index.items()),
        reverse=True,
    )
    return scores[0][1] if scores[0][0] > scores[1][0] + 1e-10 else None


def cost_with_known_target(full, key, run_id, budget):
    """Size only, using ground truth. Never use this as a retrieval score."""
    targets = {
        ("task", key),
        ("requirement", f"{key}-r1"),
        ("requirement", f"{key}-r2"),
        ("decision", key + "-policy"),
        ("check", run_id),
        ("failure", key),
    }
    items = full["items"]
    selected = [i for i in items if (i["kind"], i["id"]) in targets]
    assert len(selected) == 6 and full["omitted"] == 0
    adjusted = dict(
        full, items=selected, omitted=len(items) - 6, meter=dict(full["meter"], budget=budget)
    )
    return fixture.METER.count(ADAPTERS["generic"].render(adjusted))


def inspect_bundle(bundle, topic, run_id):
    """Score presence of the target items. Mentions of missing objects do not count."""
    key = topic["id"]
    items = bundle.document["items"]
    found = {(item["kind"], item["id"]): item for item in items}

    def contains(kind, name, phrase):
        return phrase in found.get((kind, name), {}).get("text", "")

    requirements = sum(
        contains("requirement", f"{key}-r{i}", text)
        for i, text in enumerate(topic["requirements"], 1)
    )
    decision = contains("decision", key + "-policy", topic["decision"])
    check = contains("check", run_id, fixture.result(topic))
    task = contains("task", key, topic["task"])
    attempt = contains("failure", key, topic["attempt"])
    return {
        "facts": requirements,
        "both_facts": int(requirements == 2),
        "decision": int(decision),
        "check": int(check),
        "task": int(task),
        "attempt": int(attempt),
        "both_facts_policy_check": int(requirements == 2 and decision and check),
        "all_six_items": int(requirements == 2 and decision and check and task and attempt),
        "estimated_tokens": bundle.tokens,
    }


def measure(root):
    assert set(VARIANTS) == {topic["id"] for topic in fixture.TOPICS}
    repo = root / "switchyard"
    with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as pool:
        pool.submit(fixture.simulate, repo).result(timeout=300)
    p = Project(repo)
    view = p.status()
    runs = {r["task"]: r["id"] for r in view["runs"] if r["latest"]}
    assert set(runs) == set(VARIANTS)
    totals = {str(b): {} for b in BUDGETS}
    indexes = {
        "title": candidates(view, include_prerequisites=False),
        "title_and_prerequisites": candidates(view, include_prerequisites=True),
    }
    ranking = {name: {} for name in indexes}
    cases = {}
    examples = {}
    for topic in fixture.TOPICS:
        key = topic["id"]
        queries = {
            "id": key,
            "title": topic["task"],
            "reworded": VARIANTS[key][0],
            "symptom": VARIANTS[key][1],
        }
        cases[key] = {}
        for variant, query in queries.items():
            details = cases[key][variant] = {"query": query, "scores": {}}
            if variant != "id":
                details["diagnostic_matches"] = {}
                for name, index in indexes.items():
                    match = rank(query, index)
                    details["diagnostic_matches"][name] = match
                    outcome = "abstain" if not match else ("correct" if match == key else "wrong")
                    ranking[name].setdefault(variant, Counter())[outcome] += 1
            full = p.bundle(query, budget=8000)
            details["cost_of_six_at_384"] = cost_with_known_target(
                full.document, key, runs[key], 384
            )
            for budget in BUDGETS:
                bundle = full if budget == 8000 else p.bundle(query, budget=budget)
                assert bundle.tokens <= budget
                metrics = inspect_bundle(bundle, topic, runs[key])
                if budget == 384 and key == "lease":
                    examples[variant] = bundle.text
                details["scores"][str(budget)] = metrics
                totals[str(budget)].setdefault(variant, Counter()).update(metrics)
    assert p.status()["revision"] == view["revision"]
    return {
        "commit": fixture.git(ROOT, "rev-parse", "HEAD"),
        "python": sys.version.split()[0],
        "trials_per_cell": len(fixture.TOPICS),
        "events": view["revision"],
        "sessions": len(view["sessions"]),
        "totals": totals,
        "diagnostic_task_ranking": ranking,
        "examples_384": examples,
        "cases": cases,
    }


def main():
    if not __debug__:
        raise SystemExit("Enable Python assertions.")
    os.environ.pop("CONTINUITY_REDACT_FILE", None)
    with tempfile.TemporaryDirectory(prefix="continuity-recall-") as folder:
        root = Path(folder).resolve()
        with fixture.private_state(root / "private"):
            result = measure(root)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
