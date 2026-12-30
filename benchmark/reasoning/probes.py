"""Inspect the unmodified Continuity API on disposable synthetic Git repositories."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from continuity import example  # noqa: E402
from continuity.base import Error  # noqa: E402
from continuity.project import Project  # noqa: E402

BOUNDARY = [sys.executable, "-I", "-B", "test_expiry.py", "BoundaryTests"]


def commit(repo, name, text):
    (repo / name).write_text(text, encoding="utf-8", newline="\n")
    example.git(repo, "add", "--", name)
    example.git(repo, "commit", "-qm", "Update " + name)


def fresh(repo, *, fixed=True):
    example.fixture(repo)
    if fixed:
        commit(repo, "expiry.py", example.FIXED)
    p = Project(repo)
    p.store.init()
    return p


def project_record(view, key):
    return next(r for r in view["records"] if r["id"] == key)


def handoff(p, key):
    b = p.bundle(key, budget=8000, as_json=True)
    assert json.loads(b.text) == b.document and b.tokens <= 8000
    return b.document


def grounding(folder):
    repo = folder / "anchors"
    p = fresh(repo, fixed=False)
    original = (repo / "expiry.py").read_text(encoding="utf-8")
    changed = original.replace("now <=", "now <")
    assert changed != original
    head = p.git.ref()[0]
    fact = {
        "kind": "dependency",
        "text": "The clock accepts a session at exactly 900 seconds.",
        "paths": ["expiry.py"],
    }
    p.record("native", **fact, developer=True)
    brief = folder / "brief.json"
    entry = dict(fact, id="imported", commit=head, status="unchanged")
    brief.write_text(json.dumps({"head": head, "entries": [entry]}), encoding="utf-8")
    p.import_brief(brief, approved=True)
    p.review("imported", "accept", approved=True)
    for key in ("native", "imported"):
        p.record("docs-" + key, "task", "Document clock behavior.", depends_on=[key])
    out = {}

    def snapshot(stage, expected_exit):
        # Independent observation, outside Continuity. Changes no task or check event.
        proc = subprocess.run(BOUNDARY, cwd=repo, capture_output=True, timeout=10)
        assert proc.returncode == expected_exit and b"Ran 1 test" in proc.stderr
        if expected_exit:
            assert b"AssertionError" in proc.stderr
        view = Project(repo).status()
        assert all(
            project_record(view, k)["authority"] == "developer" for k in ("native", "imported")
        )
        out[stage] = {
            "boundary_exit": proc.returncode,
            "dirty": [f["path"] for f in view["git"]["files"]],
            "review_by_id": {r["id"]: r["review"] for r in view["records"]},
        }

    snapshot("original", 1)
    commit(repo, "README.md", "Unrelated documentation change.\n")
    snapshot("unrelated_commit", 1)
    (repo / "expiry.py").write_text(changed, encoding="utf-8", newline="\n")
    snapshot("dirty_boundary_edit", 0)
    commit(repo, "expiry.py", changed)
    snapshot("committed_boundary_edit", 0)
    commit(repo, "expiry.py", original)
    snapshot("restored_original_content", 1)
    return out


def rules(folder):
    cases = [
        ("same", "900 s", "900 s"),
        ("equivalent", "900 s", "15 min"),
        ("disjoint", "< 900 s", ">= 900 s"),
        ("different", "900 s", "600 s"),
    ]
    out = {}
    for name, left, right in cases:
        p = fresh(folder / name)
        for key, value in (("left", left), ("right", right)):
            p.record(
                key,
                "constraint",
                "Permitted session lifetime.",
                developer=True,
                topic="session-ttl",
                value=value,
            )
        p.record("clock", "task", "Implement session lifetime.", depends_on=["left", "right"])
        p.register("boundary", BOUNDARY)
        run = p.verify(["boundary"], task="clock", approved=True)
        assert run["outcome"] == "passed"
        try:
            p.task("clock", "verified", evidence=run["run"])
            refusal = None
        except Error as exc:
            refusal = str(exc)
        view = p.status()
        bundle = handoff(p, "clock")
        values = [project_record(view, k)["value"] for k in ("left", "right")]
        assert values == [left, right]
        out[name] = {
            "values_in_status": values,
            "findings": view["reviews"],
            "task_review": project_record(view, "clock")["review"],
            "task_status": project_record(view, "clock")["status"],
            "refusal": refusal,
            "handoff_omitted": bundle["omitted"],
            "exported_constraints": [i for i in bundle["items"] if i["kind"] == "constraint"],
        }
    return out


def shared_check(folder):
    repo = folder / "shared"
    p = fresh(repo)
    p.record("deadline", "task", "Reject sessions at the deadline.")
    p.record("future", "task", "Reject future issue times.")
    p.register("regression", BOUNDARY[:-1])
    out = {}
    for key in ("deadline", "future"):
        run = p.verify(["regression"], task=key, approved=True)
        assert run["outcome"] == "passed"
        p.task(key, "verified", evidence=run["run"])
        view = p.status()
        bundle = handoff(p, "deadline")
        task = project_record(view, "deadline")
        reference = task["evidence"]
        result = next(r for r in view["runs"] if r["id"] == reference)
        out["after_" + key] = {
            "requested_task": "deadline",
            "status": task["status"],
            "proof": reference,
            "current": result["current"],
            "latest": result["latest"],
            "omitted": bundle["omitted"],
            "task_text": next(i["text"] for i in bundle["items"] if i["id"] == "deadline"),
            "exported_checks": {
                i["id"]: i["text"] for i in bundle["items"] if i["kind"] == "check"
            },
        }
    return out


def episodes(folder):
    repo = folder / "episodes"
    p = example.start(repo, approved=True)
    before = handoff(p, "cutoff")
    p = example.finish(repo, approved=True)
    after = handoff(p, "cutoff")
    out = {}
    for label, bundle in (("before_fix", before), ("after_fix", after)):
        out[label] = {
            "omitted": bundle["omitted"],
            "checks": {i["id"]: i["status"] for i in bundle["items"] if i["kind"] == "check"},
            "cutoff": [i for i in bundle["items"] if i["id"] == "cutoff"],
        }

    note = "Include an 899/900 second example in the client migration guide."
    p.start("writer", "Docs editor", ["README.md"])
    p.checkpoint(session="writer", paths=["README.md"], pending=[note])
    p.end("writer")
    first = handoff(Project(repo), "docs")
    p.start("clock-review", "Clock editor", ["expiry.py"])
    p.checkpoint(session="clock-review", paths=["expiry.py"], note="Reviewed the UTC clock.")
    p.end("clock-review")
    last = handoff(Project(repo), "docs")
    for key, bundle in (("docs_resume", first), ("resume_after_clock_review", last)):
        out[key] = {
            "omitted": bundle["omitted"],
            "checkpoint": bundle["checkpoint"],
            "checkpoint_items": [i for i in bundle["items"] if i["kind"] == "checkpoint"],
            "instruction_in_bundle": note in json.dumps(bundle),
        }
    view = p.status()
    out["instruction_in_stored_checkpoints"] = any(
        note in c["pending"] for c in view["checkpoints"]
    )
    out["docs_status"] = project_record(view, "docs")["status"]
    return out


def main():
    if not __debug__:
        raise SystemExit("Enable Python assertions.")
    os.environ.pop("CONTINUITY_REDACT_FILE", None)
    with tempfile.TemporaryDirectory(prefix="continuity-probes-") as folder:
        root = Path(folder).resolve()
        os.environ["CONTINUITY_HOME"] = str(root / "private")
        result = {
            "commit": example.git(ROOT, "rev-parse", "HEAD"),
            "python": sys.version.split()[0],
            "grounding": grounding(root),
            "rules": rules(root),
            "shared_check": shared_check(root),
            "episodes": episodes(root),
        }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
