"""Show the frozen audit comparison and optionally replay both tests on this checkout."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
VARIANTS = ("id", "title", "reworded", "symptom")
BUDGETS = (256, 384, 560, 1000, 2000, 8000)


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def reports(side: str, *, replay=False):
    result = {}
    for name in ("recall", "probes"):
        stored = json.loads((HERE / side / f"{name}.json").read_text(encoding="utf-8"))
        if replay:
            current = json.loads(
                subprocess.check_output(
                    [sys.executable, "-IB", str(HERE / f"{name}.py")], cwd=HERE.parents[1]
                )
            )
            # Reproductions can use a newer interpreter and a different documentation commit.
            for field in ("commit", "python"):
                current[field] = stored[field]
            check(current == stored, f"{name} changed. Inspect the full report before refreshing.")
        result[name] = stored
    recall, probes = result["recall"], result["probes"]
    check(recall["commit"] == probes["commit"], "Mismatched source revisions.")
    check((recall["sessions"], recall["events"]) == (24, 193), "Different Switchyard history.")
    check(len(recall["cases"]) == recall["trials_per_cell"] == 12, "Expected twelve tasks.")
    for budget in BUDGETS:
        for variant in VARIANTS:
            scores = Counter()
            for variants in recall["cases"].values():
                row = variants[variant]["scores"][str(budget)]
                check(0 < row["estimated_tokens"] <= budget, "Output outside budget.")
                scores.update(row)
            check(
                dict(scores) == recall["totals"][str(budget)][variant],
                f"Incorrect totals for {variant} at {budget}.",
            )
    return recall, probes


def outcomes(probes):
    rules = probes["rules"]
    expected = {"same": False, "equivalent": False, "disjoint": True, "different": True}
    conflicts = {
        k: any(issue["code"] == "contradiction" for issue in v["findings"])
        for k, v in rules.items()
    }
    grounding = probes["grounding"]
    edited = ("dirty_boundary_edit", "committed_boundary_edit")
    shared = probes["shared_check"]["after_future"]
    episodes = probes["episodes"]
    fixed = episodes["after_fix"]
    failure = fixed["cutoff"][0]
    proof = failure.get("evidence")
    return {
        "Correct rule comparisons / 4": sum(conflicts[k] == v for k, v in expected.items()),
        "Incompatible completions blocked / 2": sum(
            bool(rules[k]["refusal"]) and rules[k]["task_status"] != "verified"
            for k, conflict in expected.items()
            if conflict
        ),
        "Compatible completions verified / 2": sum(
            rules[k]["task_status"] == "verified"
            for k, conflict in expected.items()
            if not conflict
        ),
        "Native observations and dependants flagged on edits / 2": sum(
            all(grounding[k]["review_by_id"][name] for name in ("native", "docs-native"))
            for k in edited
        ),
        "Correct native review states / 5": sum(
            all(
                bool(row["review_by_id"][name]) == (k in edited)
                for name in ("native", "docs-native")
            )
            for k, row in grounding.items()
        ),
        "Cited check still exported after reuse / 1": int(
            shared["proof"] in shared["exported_checks"]
        ),
        "Resolved failure with cause, failed run and pass / 1": int(
            failure["status"] == "resolved"
            and bool(failure.get("resolution", {}).get("cause"))
            and "failed" in fixed["checks"].get(failure.get("failed_run"), "")
            and fixed["checks"].get(proof) == "passed"
        ),
        "Prior action still exported after another checkpoint / 1": int(
            episodes["resume_after_clock_review"]["instruction_in_bundle"]
        ),
    }


def timings():
    """Pool the samples, keeping the original paired observations in both reports."""
    runs = [
        json.loads((HERE / "after" / name).read_text(encoding="utf-8"))
        for name in ("runtime.json", "runtime-repeat.json")
    ]
    for field in ("source_sha256", "command", "python", "git", "system"):
        check(runs[0][field] == runs[1][field], f"Different runtime {field}.")
    pairs = sum(run["pairs"] for run in runs)
    print(f"\nRecorded median handoff time in ms, {pairs} pairs per workload")
    for key in runs[0]["cases"]:
        times = [
            [ms for r in runs for ms in r["cases"][key]["handoff_ms"][side]]
            for side in ("baseline", "candidate")
        ]
        check(all(len(samples) == pairs for samples in times), f"Missing samples for {key}.")
        before, after = map(median, times)
        print(f"{key:12} {before:6.1f} -> {after:6.1f}   {after / before - 1:+6.1%}")
    scale = json.loads((HERE / "scale.json").read_text(encoding="utf-8"))
    print(f"\nSingle-revision handoff in ms, {scale['pairs']} pairs per size")
    for size, samples in scale["cases"].items():
        rows = [samples[k] for k in ("before", "after")]
        check(all(len(side) == scale["pairs"] for side in rows), "Missing scale samples.")
        for old, new in zip(*rows, strict=True):
            check(
                old["changed_anchors"] == new["changed_anchors"] == 1
                and old["tokens"] == new["tokens"] <= 800,
                "Scale check failed.",
            )
        before, after = (
            median(r["after_commit"]["elapsed_seconds"] * 1000 for r in side) for side in rows
        )
        print(f"{size:>5} paths  {before:6.1f} -> {after:6.1f}   {before / after:.2f}x")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--check", action="store_true", help="rerun current code on fresh local fixtures"
    )
    args = cli.parse_args()
    old, previous = reports("before")
    new, latest = reports("after", replay=args.check)
    for key, variants in old["cases"].items():
        for variant in VARIANTS:
            check(
                variants[variant]["query"] == new["cases"][key][variant]["query"],
                f"Query changed for {key} {variant}.",
            )
    print(f"Before {old['commit'][:7]}   After {new['commit'][:7]}")
    print("Complete six-item sets per 12 queries, before -> after")
    print("Budget" + "".join(f"{k:>14}" for k in VARIANTS) + "     All / 48")
    for budget in BUDGETS:
        totals = [d["totals"][str(budget)] for d in (old, new)]
        rows = [[t[k]["all_six_items"] for k in VARIANTS] for t in totals]
        for row in rows:
            row.append(sum(row))
        print(f"{budget:6}" + "".join(f"{a:8} -> {b:2}" for a, b in zip(*rows, strict=True)))
    print()
    baseline = outcomes(previous)
    for label, value in outcomes(latest).items():
        print(f"{label:<57} {baseline[label]:2} -> {value:2}")
    timings()
    if args.check:
        print("Fresh retrieval and reasoning results match. Timing samples are historical.")


if __name__ == "__main__":
    main()
