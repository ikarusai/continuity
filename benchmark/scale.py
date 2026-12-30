"""Measure Git calls and local elapsed time on many imported anchors. No timing threshold."""

from __future__ import annotations

import argparse
import json
import tempfile
from collections import Counter
from pathlib import Path
from time import monotonic

from run import private_state

from continuity.example import fixture, git
from continuity.project import Project


def workload(
    root: Path, count: int, *, history: bool = False, folder: str = "src"
) -> tuple[Project, dict]:
    repo = root / "scale"
    fixture(repo)
    (repo / folder).mkdir()
    for n in range(count):
        name = f"{folder}/job{n}.py"
        (repo / name).write_text(f"VALUE = {n}\n")
        if history:
            git(repo, "add", "--", name)
            git(repo, "commit", "-qm", f"Add module {n}")
    if history:
        commits = git(repo, "rev-list", "--reverse", "HEAD").splitlines()[1:]
        for n in range(5, count, 20):
            (repo / folder / f"job{n}.py").write_text("VALUE = -1\n")
        git(repo, "commit", "-qam", "Change every twentieth module starting at 5")
    else:
        git(repo, "add", "--", folder)
        git(repo, "commit", "-qm", "Add synthetic modules")
    project = Project(repo)
    project.store.init()
    head = project.git.ref()[0]
    brief = {
        "head": head,
        "entries": [
            {
                "id": f"record-{i}",
                "kind": "work",
                "text": f"Review the scheduler deadline for module {i}.",
                "paths": [f"{folder}/job{i}.py"],
                "depends_on": [],
                "commit": commits[i] if history else head,
                "status": "unchanged",
            }
            for i in range(count)
        ],
    }
    return project, brief


def measure(root: Path, count: int) -> dict:
    project, brief = workload(root, count)
    repo = project.git.root
    path = root / "brief.json"
    path.write_text(json.dumps(brief))
    calls = Counter()
    original = project.git.git

    def traced(*args, **kwargs):
        calls[args[0]] += 1
        return original(*args, **kwargs)

    project.git.git = traced
    report = {"records": count}

    def timed(label, fn):
        calls.clear()
        start = monotonic()
        value = fn()
        report[label] = {"elapsed_seconds": round(monotonic() - start, 3), "git_calls": dict(calls)}
        return value

    timed("import", lambda: project.import_brief(path, approved=True))
    timed("unchanged", project.status)
    git(repo, "commit", "--allow-empty", "-qm", "Metadata change")
    focus = f"record-{min(39, count - 1)}"
    handoff = timed("after_commit", lambda: project.bundle(focus, budget=800))
    report.update(tokens=handoff.tokens, omitted=handoff.document["omitted"])
    if handoff.tokens > 800 or not any(item["id"] == focus for item in handoff.document["items"]):
        raise SystemExit("Task retrieval or budget failed.")
    (repo / "src/job0.py").write_text("VALUE = -1\n")
    git(repo, "add", "--", "src/job0.py")
    git(repo, "commit", "-qm", "Change one anchor")
    findings = [row for row in project.status()["reviews"] if row["code"] == "legacy-review"]
    if [row["ids"] for row in findings] != [["record-0"]]:
        raise SystemExit("Expected exactly the edited anchor to require review.")
    report["changed_anchors"] = len(findings)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=int, default=400)
    args = parser.parse_args()
    if not 1 <= args.records <= 1000:
        parser.error("Choose 1 to 1000 records.")
    with tempfile.TemporaryDirectory(prefix="continuity-scale-") as tmp:
        root = Path(tmp).resolve()
        with private_state(root / "state"):
            report = measure(root, args.records)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
