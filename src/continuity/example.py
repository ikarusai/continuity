"""Create a fresh synthetic Git project and resume its deliberately interrupted session."""

from __future__ import annotations

import os
import subprocess
import sys
from importlib.resources import files
from pathlib import Path

from .base import Error, canonical, digest, regular
from .git import _git_path
from .project import Project

FIXTURE = files("continuity").joinpath("sample")
FILES = [".gitignore", "README.md", "expiry.py", "test_expiry.py"]
PARTIAL = (
    (FIXTURE / "expiry.py")
    .read_text(encoding="utf-8")
    .replace("return now", "return issued <= now")
)
FIXED = PARTIAL.replace("now <=", "now <")
CHECKS = {"safety": "SafetyTests", "boundary": "BoundaryTests"}
SYMPTOM = "The exact expiry still returns true."
NEXT_CHANGE = "Make the expiry comparison strict and replay both checks."


def git(root: Path, *args: str) -> str:
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_AUTHOR_DATE="2026-01-05T09:00:00Z",
        GIT_COMMITTER_DATE="2026-01-05T09:00:00Z",
    )
    return subprocess.run(
        [
            _git_path(root),
            "-c",
            "core.hooksPath=" + os.devnull,
            "-c",
            "core.autocrlf=false",
            "-c",
            "user.name=Gatehouse Demo",
            "-c",
            "user.email=demo@example.invalid",
            "-C",
            str(root),
            *args,
        ],
        capture_output=True,
        text=True,
        check=True,
        env=env,
    ).stdout.strip()


def fixture(root: Path) -> None:
    if root.exists() or root.is_symlink():
        raise Error("Choose a new directory. The demo will not overwrite an existing one.")
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name in FILES:
        with (root / name).open("xb") as destination:
            destination.write((FIXTURE / name).read_bytes())
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "--", *FILES)
    git(root, "commit", "-qm", "Start Gatehouse clock")


def register(p: Project) -> None:
    for name, suite in CHECKS.items():
        p.register(name, [sys.executable, "-I", "-B", "test_expiry.py", suite], capture=True)


def start(root: Path, approved: bool = False) -> Project:
    if not approved:
        raise Error("Review the demo setup and checks, then pass --yes.")
    fixture(root)
    p = Project(root)
    p.store.init()
    p.record(
        "expiry",
        "requirement",
        "Reject a session at exactly 900 seconds.",
        developer=True,
        topic="expiry",
        value="900",
        paths=["expiry.py"],
    )
    p.record("offline", "constraint", "Use the local clock. No network calls.", developer=True)
    p.record(
        "clock-v1", "decision", "Use wall-clock minutes.", why="Easy to display.", developer=True
    )
    p.record(
        "utc",
        "decision",
        "Use integer UTC seconds.",
        why="Avoid time zone and rounding errors.",
        rejected=["Local time", "Floating-point durations"],
        supersedes="clock-v1",
        paths=["expiry.py"],
        developer=True,
    )
    p.record("format", "convention", "Keep checks in the standard library.", developer=True)
    p.record("future", "task", "Reject future issue times", paths=["expiry.py"])
    p.record(
        "cutoff",
        "task",
        "Fix the session expiry boundary",
        paths=["expiry.py", "test_expiry.py"],
        depends_on=["expiry", "utc"],
    )
    p.record("docs", "task", "Document the last valid second", paths=["README.md"])
    register(p)
    p.start("implementation", "Local editor", ["expiry.py", "test_expiry.py"])
    (root / "expiry.py").write_text(PARTIAL, encoding="utf-8", newline="\n")
    safety = p.verify(["safety"], task="future", approved=True)
    if safety["outcome"] != "passed":
        raise Error("Demo safety tests unexpectedly failed.")
    p.task("future", "verified", evidence=safety["run"])
    p.checkpoint(session="implementation", note="Future timestamps are rejected.")
    p.end("implementation")
    p.start("boundary-fix", "Coding agent", ["expiry.py"])
    failure = p.verify(["boundary"], task="cutoff", approved=True)
    if failure["outcome"] != "failed" or failure["results"][0]["exit"] != 1:
        raise Error("The expected failing test did not reproduce.")
    p.failure(
        SYMPTOM,
        "Rounded elapsed time to whole minutes.",
        "The boundary stayed inclusive.",
        task="cutoff",
        paths=["expiry.py"],
        run=failure["run"],
    )
    p.task("cutoff", "claimed", note="The editor reported that all tests passed.")
    p.checkpoint(
        session="boundary-fix",
        task="cutoff",
        note="The boundary test failed despite the editor's claim.",
        pending=[NEXT_CHANGE],
    )
    p.start("review", "Review agent", ["expiry.py", "test_expiry.py"])
    return p


def _check_fixture(root: Path, clock: str) -> None:
    if {p.name for p in root.iterdir()} != {*FILES, ".git"}:
        raise Error("Unexpected files in the demo. Keep your changes and use a fresh demo.")
    if not (root / ".git").is_dir() or (root / ".git").is_symlink():
        raise Error("Expected the original synthetic Git directory.")
    for name in FILES:
        path = root / name
        expected = clock.encode() if name == "expiry.py" else (FIXTURE / name).read_bytes()
        if (
            not regular(path)
            or path.stat().st_size != len(expected)
            or path.read_bytes() != expected
        ):
            raise Error("Demo files changed. Refusing to overwrite edits.")


def finish(root: Path, approved: bool) -> Project:
    if not approved:
        raise Error("Review the synthetic edit and checks, then pass --yes.")
    p = Project(root)
    if p.git.root != root.resolve() or not root.is_dir():
        raise Error("Select the generated demo root.")
    _check_fixture(root, PARTIAL)
    plan = p.plan()
    if plan.keys() != CHECKS.keys() or any(
        plan[name]["argv"] != [sys.executable, "-I", "-B", "test_expiry.py", suite]
        for name, suite in CHECKS.items()
    ):
        raise Error("The demo check registrations changed. Use a fresh demo.")
    p.end("boundary-fix")
    p.end("review")
    p.start("resume", "Next agent", ["expiry.py"])
    prior = p.status()
    _check_fixture(root, PARTIAL)
    (root / "expiry.py").write_text(FIXED, encoding="utf-8", newline="\n")
    for name, task in (("boundary", "cutoff"), ("safety", "future")):
        _check_fixture(root, FIXED)
        run = p.verify(
            [name], task=task, approved=True, plan_digest=digest(canonical({name: plan[name]}))
        )
        if run["outcome"] != "passed":
            raise Error("Demo check failed during replay.")
        p.task(task, "verified", evidence=run["run"])
        if task == "cutoff":
            proof = run["run"]
    # Only close the original fixture items, never an additional user report.
    for entries, field, marker in (
        (prior["failures"], "error", SYMPTOM),
        (prior.get("actions", []), "text", NEXT_CHANGE),
    ):
        for row in entries:
            if (
                row["task"] == "cutoff"
                and row[field] == marker
                and row["worktree"] == prior["worktree"]
            ):
                if row["status"] == "open":
                    p.resolve(
                        row["id"],
                        "Use a strict upper bound in expiry.py and replay the checks.",
                        cause="The comparison included the expiry instant."
                        if field == "error"
                        else "",
                        evidence=proof,
                        approved=True,
                    )
                break
    p.checkpoint(
        session="resume",
        task="docs",
        note="Both expiry checks passed on the revised file.",
        pending=["Document the last valid second."],
    )
    p.end("resume")
    return p


def run(action: str, root: Path, approved: bool) -> tuple[Project, str]:
    try:
        if action == "start":
            return start(
                root, approved
            ), "Created Gatehouse. One check failed. The previous editor claimed success."
        if action == "finish":
            return finish(
                root, approved
            ), "Both checks passed. The documentation task remains open."
        if action == "resume":
            return Project(root), ""
        raise Error("Unsupported demo action.")
    except subprocess.CalledProcessError as exc:
        raise Error("Could not create the synthetic Git repository.") from exc
