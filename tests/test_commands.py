"""Exercise interactive confirmation, administration and fixture safeguards in-process."""

import io
import json
import sys

import pytest

from continuity.cli import main
from continuity.example import FIXED, PARTIAL
from continuity.project import Project


@pytest.fixture
def invoke(capsys):
    def run(*args, code=0):
        observed = main([str(a) for a in args])
        output = capsys.readouterr()
        assert observed == code, (output.out, output.err)
        assert "Traceback" not in output.err
        return output

    return run


def test_review_relink_checkpoint_and_administration(repo, invoke, tmp_path):
    def cli(*args, **options):
        return invoke("--repo", repo, *args, **options)

    cli("init")
    assert "already" in cli("init").out
    assert cli("doctor", "--state-dir").out.strip() == str(Project(repo).store.directory)
    assert str(tmp_path) not in cli("doctor", "--json").out
    cli("record", "rule", "requirement", "Expire after 900 seconds", "--developer")
    cli("record", "fix", "task", "Fix expiry", "--depends-on", "rule")
    cli("record", "new", "requirement", "Expire after 600 seconds")
    cli("review", "new", "accept", "--supersedes", "rule", "--yes")
    assert "obsolete-assumption" in cli("status", "--strict", code=1).out
    cli("relink", "fix", "--depends-on", "new", "--why", "Review", "--yes")
    cli("session", "start", "one", "--agent", "Editor")
    cli("task", "fix", "failed", "--note", "Still inclusive")
    cli("failure", "Off by one", "--attempt", "Round", "--outcome", "No change", "--task", "fix")
    cli("task", "fix", "pending")
    cli("checkpoint", "--pending", "Check clock", "--session", "one")
    cli("session", "end", "one")
    assert "Review" in cli("history", "--id", "fix").out
    cli("history", "--limit", "0", code=2)
    cli("config", "--budget", "700")
    cli("exclude", "*.local")
    cli("checkpoint", "--pending", "Check clock")
    assert "600 seconds" in cli("context").out
    path = tmp_path / "export.json"
    cli("handoff", "--json", "--to", "local", "--output", path)
    assert json.loads(path.read_text(encoding="utf-8"))["to"] == "local"
    cli("handoff", "-o", path, code=2)
    out = tmp_path / "dashboard.html"
    cli("dashboard", "-o", out)
    assert out.read_bytes().startswith(b"<!doctype html>")
    cli("migrate", code=2)
    cli("migrate", "--yes")
    backup = json.loads(cli("backup", "--json").out)["backup"]
    assert backup in cli("backup", "--list").out
    cli("recover", backup, "--yes")
    cli("doctor")
    cli("status", "--strict")


def test_reviewed_plan_and_interactive_refusal(project, repo, invoke, monkeypatch):
    class Terminal(io.StringIO):
        def isatty(self):
            return True

    monkeypatch.chdir(repo)
    invoke("record", "check", "task", "Test clock")
    invoke("check", "add", "unit", "--capture", "--", sys.executable, "-c", "print(42)")
    shown = json.loads(invoke("check", "list", "--json").out)["unit"]
    assert len(shown["executable_sha256"]) == 64
    assert shown["argv"][0].endswith("python") or "python" in shown["argv"][0].lower()
    assert shown["masked_arguments"] is False
    monkeypatch.setattr(sys, "stdin", Terminal("no\n"))
    assert "No checks run" in invoke("verify", code=2).err
    assert not project.status()["runs"]
    monkeypatch.setattr(sys, "stdin", Terminal("yes\n"))
    assert "passed" in invoke("verify", "--task", "check").out
    assert "Previous" in invoke("verify", "--task", "check", "--yes").out
    invoke("check", "remove", "unit")
    invoke("verify", "--yes", code=2)


def test_new_private_terms_do_not_leak_in_approval_prompt(
    project, repo, invoke, monkeypatch, tmp_path
):
    monkeypatch.chdir(repo)
    project.register("preview", [sys.executable, "-c", "print('private-term')"])
    custom = tmp_path / "separate.txt"
    custom.write_text("private-term\n")
    monkeypatch.setenv("CONTINUITY_REDACT_FILE", str(custom))
    preview = invoke("verify", "--dry-run", "--json").out
    assert "private-term" not in preview and json.loads(preview)["preview"]["masked_arguments"]
    inp = io.StringIO("yes\n")
    monkeypatch.setattr(inp, "isatty", lambda: True)
    monkeypatch.setattr(sys, "stdin", inp)
    assert "Cannot show" in invoke("verify", code=2).err
    assert not project.status()["runs"]


def test_demo_has_real_failure_and_explicit_repair(invoke, tmp_path):
    target = tmp_path / "gatehouse"
    invoke("demo", "start", target, code=2)
    assert not target.exists()
    assert "1 claimed" in invoke("demo", "start", target, "--yes").out
    invoke("demo", "start", target, "--yes", code=2)
    assert "failed (exit 1)" in invoke("demo", "resume", target).out
    assert (target / "expiry.py").read_text() == PARTIAL
    invoke("demo", "finish", target, code=2)
    assert "2 verified" in invoke("demo", "finish", target, "--yes").out
    assert (target / "expiry.py").read_text() == FIXED
    invoke("--repo", target, "status", "--strict")


def test_demo_refuses_edited_extra_or_reregistered_input(invoke, tmp_path):
    target = tmp_path / "gatehouse"
    invoke("demo", "start", target, "--yes")
    sample = Project(target)
    before = sample.store.inspect()
    extra = target / "unrelated.local"
    extra.write_text("extra")
    invoke("demo", "finish", target, "--yes", code=2)
    extra.unlink()
    (target / "expiry.py").write_bytes(b"edited")
    invoke("demo", "finish", target, "--yes", code=2)
    assert (target / "expiry.py").read_bytes() == b"edited"
    assert sample.store.inspect() == before
    (target / "expiry.py").write_bytes(PARTIAL.encode())
    sample.register("safety", [sys.executable, "-c", "print('changed')"], replace=True)
    assert "registrations" in invoke("demo", "finish", target, "--yes", code=2).err
    assert (target / "expiry.py").read_text() == PARTIAL
