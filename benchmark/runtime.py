"""Compare two trusted source trees on the same local Git histories and SQLite events."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from run import private_state
from scale import workload

from continuity.example import git
from continuity.project import Project

CANDIDATE = Path(__file__).resolve().parents[1] / "src"
CASES = {
    "tasks": 1000,
    "revisions": 160,
    "sessions": 100,
    "rules": 1000,
    "redaction": 160,
    "generated": 1000,
}
FOCUS = ["--task", "record-39", "--budget", "800"]
HANDOFF = ["handoff", "--to", "codex", "--json", *FOCUS]
# Instrument an untimed status in each interpreter. The timed CLI runs have no hooks.
TRACE = """
import json, os, sys
from collections import Counter
from pathlib import Path
import continuity
from continuity.cli import main
from continuity.git import Git
if Path(continuity.__file__).resolve().parents[1] != Path(os.environ["PYTHONPATH"]):
    raise SystemExit("Imported the wrong source tree.")
calls = Counter()
original = Git.git
def traced(self, command, *args, **kwargs):
    calls[command] += 1
    return original(self, command, *args, **kwargs)
Git.git = traced
code = main()
print(json.dumps(calls), file=sys.stderr)
raise SystemExit(code)
"""


def seed(root: Path, case: str) -> tuple[Path, list[tuple[str, list[str]]]]:
    count = CASES[case]
    folder = "Meridian" if case == "redaction" else "src"
    project, brief = workload(root, count, history=case == "revisions", folder=folder)
    repo = project.git.root
    expected = []
    if case == "revisions":
        expected = [("legacy-review", [f"record-{i}"]) for i in range(5, count, 20)]
    if case == "redaction":
        for item in brief["entries"]:
            item["text"] = "Review the scheduler deadline in " + item["paths"][0]
            expected.append(("legacy-review", [item["id"]]))
    if case == "rules":
        exception = count // 2
        for i, entry in enumerate(brief["entries"]):
            prefix = "Never use" if i == exception else "Use"
            entry.update(kind="requirement", text=prefix + " monotonic time for request deadlines.")
            if i != exception:
                ids = [f"record-{j}" for j in sorted((i, exception))]
                expected.append(("contradiction", ids))
    path = root / "brief.json"
    path.write_text(json.dumps(brief))
    project.import_brief(path, approved=True)
    if case == "redaction":
        (root / "terms.txt").write_text(folder.lower())
    if case == "generated":
        project.exclude("generated")
        (repo / "generated").mkdir()
        for i in range(4000):
            (repo / "generated" / f"chunk{i:04}.js").write_text(f"const x = {i}\n")
    if case == "sessions":
        other = root / "linked"
        git(repo, "worktree", "add", "-qb", "other", str(other))
        git(other, "commit", "--allow-empty", "-qm", "Linked revision")
        linked = Project(other)
        for i in range(count):
            key = f"session-{i}"
            linked.start(key, f"Reviewer {i}", [f"src/job{i}.py"])
            expected.append(("different-revision", [key]))
    return repo, expected


def invoke(repo: Path, source: Path, args: list[str], *, trace=False):
    env = {**os.environ, "PYTHONPATH": str(source)}
    terms = repo.parent / "terms.txt"
    if terms.exists():
        env["CONTINUITY_REDACT_FILE"] = str(terms)
    entry = ["-c", TRACE] if trace else ["-m", "continuity"]
    command = [sys.executable, "-P", *entry, "--repo", str(repo), *args]
    start = perf_counter_ns()
    run = subprocess.run(command, env=env, capture_output=True, check=True, timeout=180)
    return round((perf_counter_ns() - start) / 1_000_000, 3), run.stdout, run.stderr


def compare(root: Path, case: str, sources: dict[str, Path], pairs: int) -> dict:
    repo, expected = seed(root, case)
    calls = {}
    reference = {}
    times = {name: [] for name in sources}
    for name, src in sources.items():
        _, status, counts = invoke(repo, src, ["status", "--json"], trace=True)
        calls[name] = json.loads(counts)
        reviews = [(r["code"], r["ids"]) for r in json.loads(status)["reviews"]]
        if reviews != expected:
            raise SystemExit(f"Incorrect review set or ordering in {case} ({name}).")
        _, context, meter = invoke(repo, src, ["context", *FOCUS])
        _, handoff, stderr = invoke(repo, src, HANDOFF)
        marker = {"redaction": b"meridian", "generated": b"generated/"}.get(case)
        if marker and any(marker in data.lower() for data in (status, context, handoff)):
            raise SystemExit(f"Private path exposed in {case} ({name}).")
        if len(handoff) > 800 * 4:
            raise SystemExit("Handoff exceeded the default estimate budget.")
        for key, output in [
            ("status", status),
            ("context", (context, meter)),
            ("handoff", (handoff, stderr)),
        ]:
            if output != reference.setdefault(key, output):
                raise SystemExit(f"Different {key} output in {case}.")

    for i in range(pairs):
        for name in reversed(sources) if i % 2 else sources:
            ms, data, meter = invoke(repo, sources[name], HANDOFF)
            if (data, meter) != reference["handoff"]:
                raise SystemExit(f"Handoff changed during {case} pair {i + 1}.")
            times[name].append(ms)
    medians = {name: median(samples) for name, samples in times.items()}
    return {
        "records": CASES[case],
        "reviews": len(expected),
        "status_git_calls": calls,
        "handoff_ms": times,
        "median_ms": {k: round(v, 3) for k, v in medians.items()},
        "speedup": round(medians["baseline"] / medians["candidate"], 2),
    }


def fingerprint(source: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted((source / "continuity").rglob("*.py")):
        digest.update(path.relative_to(source).as_posix().encode() + b"\0")
        digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True, help="trusted earlier checkout")
    parser.add_argument("--case", choices=CASES, action="append")
    parser.add_argument("--pairs", type=int, default=8)
    args = parser.parse_args()
    baseline = args.baseline.resolve() / "src"
    if not (baseline / "continuity/__main__.py").is_file() or baseline == CANDIDATE:
        parser.error("Choose a separate trusted checkout containing src/continuity.")
    if args.pairs < 1:
        parser.error("Use a positive pair count.")
    sources = {"baseline": baseline, "candidate": CANDIDATE}
    os.environ.pop("CONTINUITY_REDACT_FILE", None)
    cases = {}
    for case in args.case or CASES:
        print(f"Measuring {case} …", file=sys.stderr, flush=True)
        with tempfile.TemporaryDirectory(prefix="continuity-runtime-") as folder:
            root = Path(folder).resolve()
            with private_state(root / "state"):
                cases[case] = compare(root, case, sources, args.pairs)
    result = {
        "system": [
            platform.system(),
            platform.mac_ver()[0] or platform.release(),
            platform.machine(),
        ],
        "python": platform.python_version(),
        "git": git(CANDIDATE, "--version"),
        "source_sha256": {name: fingerprint(src) for name, src in sources.items()},
        "command": HANDOFF,
        "pairs": args.pairs,
        "cases": cases,
    }
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
