"""Measure targeted retrieval across twelve related tasks in one module."""

from __future__ import annotations

import argparse
import ast
import json
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

from run import METER, private_state

from continuity.example import git
from continuity.project import Project

HERE = Path(__file__).resolve().parent
SOURCES = HERE / "switchyard"
TOPICS = json.loads((SOURCES / "topics.json").read_text(encoding="utf-8"))
BUDGETS = (256, 384, 560, 1000, 2000)
PATHS = ["rules.py", "regression.py"]


def sources(name: str) -> dict[str, str]:
    text = (SOURCES / name).read_text(encoding="utf-8")
    return {
        part.name: ast.get_source_segment(text, part)
        for part in ast.walk(ast.parse(text))
        if isinstance(part, ast.FunctionDef)
    }


def command(key: str) -> list[str]:
    return [sys.executable, "-I", "-B", "regression.py", "Dispatch.test_" + key]


def observe(repo: Path, key: str, expected: int) -> None:
    proc = subprocess.run(command(key), cwd=repo, capture_output=True, timeout=10)
    if proc.returncode != expected or b"Ran 1 test" not in proc.stderr:
        raise SystemExit("Unexpected test exit for " + key)
    if expected == 1 and b"AssertionError" not in proc.stderr:
        raise SystemExit("Expected a regression assertion for " + key)


def result(topic: dict) -> str:
    status = "failed" if topic["expected_exit"] else "passed"
    return f"test-{topic['id']} {status} (exit {topic['expected_exit']})"


def simulate(repo: Path) -> str:
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    shutil.copyfile(SOURCES / "prototype.py", repo / "rules.py")
    shutil.copyfile(SOURCES / "regression.py", repo / "regression.py")
    git(repo, "add", "--", *PATHS)
    git(repo, "commit", "-qm", "Prototype dispatch rules")
    p = Project(repo)
    p.store.init()
    old, changed, tests = (sources(n) for n in ("prototype.py", "rules.py", "regression.py"))
    transcript = []
    for topic in TOPICS:
        key = topic["id"]
        session = "design-" + key
        p.start(session, "Design editor", PATHS)
        deps = []
        for i, statement in enumerate(topic["requirements"]):
            dep = f"{key}-r{i + 1}"
            p.record(dep, "requirement", statement, developer=True, paths=PATHS)
            deps.append(dep)
        p.record(
            key + "-first",
            "decision",
            topic["original"],
            why="Prototype behavior.",
            developer=True,
            paths=PATHS,
        )
        p.record(
            key + "-policy",
            "decision",
            topic["decision"],
            why=topic["reason"],
            supersedes=key + "-first",
            developer=True,
            paths=PATHS,
        )
        p.record(key, "task", topic["task"], depends_on=[*deps, key + "-policy"], paths=PATHS)
        observe(repo, key, 1)
        p.failure("Regression assertion failed.", topic["attempt"], topic["outcome"], task=key)
        p.checkpoint(session=session, pending=[topic["task"]])
        p.end(session)
        transcript.extend(
            [
                "Design session " + key,
                topic["task"],
                *topic["requirements"],
                "Prototype  " + topic["original"],
                old[key],
                tests["test_" + key],
                "Regression assertion failed.",
                topic["attempt"],
                topic["outcome"],
                "Decision  " + topic["decision"],
                "Reason  " + topic["reason"],
            ]
        )
    shutil.copyfile(SOURCES / "rules.py", repo / "rules.py")
    git(repo, "add", "--", "rules.py")
    git(repo, "commit", "-qm", "Repair a subset of dispatch rules")
    for topic in TOPICS:
        key = topic["id"]
        session = "review-" + key
        p.start(session, "Regression editor", PATHS)
        name = "test-" + key
        p.register(name, command(key))
        run = p.verify([name], task=key, approved=True)
        code = run["results"][0]["exit"]
        if code != topic["expected_exit"] or run["outcome"] not in {"passed", "failed"}:
            raise SystemExit("Unexpected verification for " + key)
        observe(repo, key, code)
        if code:
            p.task(key, "claimed", note="The editor reported success.")
        else:
            p.task(key, "verified", evidence=run["run"])
        p.checkpoint(session=session, note="Reviewed " + key)
        p.end(session)
        transcript.extend(
            [
                "Review session " + key,
                "Reviewed rules.py",
                changed[key],
                "Ran python -I -B regression.py Dispatch.test_" + key,
                result(topic),
                "The editor reported success." if code else "Verified " + key,
            ]
        )
    view = p.status()
    if view["tasks"] != {"verified": 6, "claimed": 6, "pending": 0, "failed": 0}:
        raise SystemExit("Task evidence disagreed with the independent oracle.")
    return "\n".join(transcript) + "\n"


def read(payload: str, topic: dict) -> dict:
    return {
        "facts": sum(req in payload for req in topic["requirements"]),
        "decision": int(payload.rfind(topic["decision"]) > payload.rfind(topic["original"])),
        "attempt": int(topic["attempt"] in payload),
        "evidence": int(result(topic) in payload),
        "estimated_tokens": METER.count(payload),
    }


def measure() -> dict:
    cases = []
    totals = {}
    with tempfile.TemporaryDirectory(prefix="switchyard-") as temp:
        root = Path(temp).resolve()
        with private_state(root / "state"):
            repo = root / "switchyard"
            # The producer exits with all 24 sessions committed before the reader opens state.
            with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as producer:
                transcript = producer.submit(simulate, repo).result(timeout=300)
            p = Project(repo)
            view = p.status()
            for topic in TOPICS:
                trials = {}
                for budget in BUDGETS:
                    tail = transcript.encode()[-4 * budget :].decode(errors="ignore")
                    trials[str(budget)] = {
                        "full": read(transcript, topic),
                        "tail": read(tail, topic),
                        "task_id": read(p.bundle(topic["id"], budget=budget).text, topic),
                        "description": read(p.bundle(topic["task"], budget=budget).text, topic),
                    }
                    for name, metrics in trials[str(budget)].items():
                        totals.setdefault(str(budget), {}).setdefault(name, Counter()).update(
                            metrics
                        )
                cases.append({"task": topic["id"], "samples": trials})
    return {
        "schema": "continuity.switchyard/v1",
        "meter": METER.name,
        "sessions": len(view["sessions"]),
        "events": view["revision"],
        "trials": len(TOPICS),
        "transcript_tokens": METER.count(transcript),
        "totals": totals,
        "cases": cases,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = measure()
    if args.check and result != json.loads((HERE / "switchyard.json").read_text(encoding="utf-8")):
        raise SystemExit("Switchyard measurements changed. Inspect the new report.")
    print(json.dumps(result if args.json else result["totals"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
