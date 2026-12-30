"""All tests use synthetic, isolated Git repositories and local state."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from continuity.project import Project

ROOT = Path(__file__).resolve().parents[1]


def git(path, *args, data=None):
    return subprocess.run(
        ["git", "-C", str(path), *args],
        input=data,
        text=True,
        capture_output=True,
        check=True,
    ).stdout.strip()


def repo_at(path):
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.name", "Example")
    git(path, "config", "user.email", "example@example.invalid")
    (path / "clock.py").write_text("ttl = 900\n")
    (path / "tests.txt").write_text("boundary\n")
    (path / ".gitignore").write_text("ignored/\n*.local\nlocal config.ini\n__pycache__/\n")
    git(path, "add", ".")
    git(path, "commit", "-qm", "Initial")
    return path


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for key in list(os.environ):
        if key.upper().startswith(("GIT_", "CONTINUITY_")):
            monkeypatch.delenv(key)
    monkeypatch.setenv("CONTINUITY_HOME", str(tmp_path / "private"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "0")
    monkeypatch.setenv("PYTHONPATH", str(ROOT / "src"))


@pytest.fixture
def repo(tmp_path):
    return repo_at(tmp_path / "sample project")


@pytest.fixture
def project(repo):
    engine = Project(repo)
    engine.store.init()
    return engine


def cli(repo, *arguments, expected=0, stdin="", timeout=25):
    cp = subprocess.run(
        [sys.executable, "-m", "continuity", "--repo", str(repo), *arguments],
        cwd=repo,
        encoding="utf-8",
        input=stdin,
        capture_output=True,
        timeout=timeout,
    )
    assert cp.returncode == expected, (arguments, cp.stdout, cp.stderr)
    return cp


def codes(view):
    return {issue["code"] for issue in view["reviews"]}


def pending(project, code="print('pass')", key="boundary", name="unit"):
    project.record(key, "task", "Test expiry", paths=["clock.py"])
    project.register(name, [sys.executable, "-c", code], capture=True)
    return project.verify(task=key, approved=True)
