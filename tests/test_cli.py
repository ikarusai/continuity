import json
import sys

from conftest import cli, git


def test_redirected_diagnostics_use_utf8(repo, project, monkeypatch):
    monkeypatch.setenv("PYTHONIOENCODING", "cp1252")
    result = cli(repo, "handoff", "--task", "Résumé")
    assert "Résumé" in result.stdout
    assert " · " in result.stderr


def test_two_agents_resume_a_failing_test_and_link_new_evidence(repo, tmp_path):
    """Exercise the installed module as independent, stateless CLI invocations."""
    (repo / "test_clock.py").write_text(
        "from clock import ttl\nassert ttl == 600, 'Expected 600 seconds'\n"
    )
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "Reproduce expiry")
    cli(repo, "init")
    cli(
        repo,
        "record",
        "short",
        "requirement",
        "Expire at 600 seconds",
        "--developer",
        "--path",
        "clock.py",
    )
    cli(repo, "record", "bug", "task", "Fix expiry", "--depends-on", "short")
    cli(repo, "session", "start", "early", "--agent", "Editor", "--path", "clock.py")
    cli(repo, "check", "add", "expiry", "--capture", "--", sys.executable, "test_clock.py")
    preview = cli(repo, "verify", "--dry-run", "--json")
    assert json.loads(preview.stdout)["expiry"]["capture"]
    assert "No checks run" in cli(repo, "verify", expected=2).stderr
    first = json.loads(cli(repo, "verify", "--task", "bug", "--yes", "--json", expected=1).stdout)
    assert first["outcome"] == "failed"
    cli(repo, "task", "bug", "claimed", "--note", "Tests passed")
    cli(repo, "task", "bug", "verified", "--evidence", first["run"], expected=2)
    cli(
        repo,
        "failure",
        "Expected 600",
        "--attempt",
        "Left 900",
        "--outcome",
        "Assertion failed",
        "--task",
        "bug",
    )
    cli(repo, "checkpoint", "--session", "early", "--pending", "Change the default")
    cli(repo, "status", "--strict", expected=1)
    cli(repo, "doctor", expected=1)
    path = tmp_path / "handoff.json"
    cli(repo, "handoff", "--to", "claude-code", "--task", "Fix expiry", "--json", "-o", str(path))
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["to"] == "claude-code" and data["schema"] == "continuity.handoff/v1"
    assert any(row["kind"] == "check" and row["status"] == "failed" for row in data["items"])
    assert any(row["kind"] == "failure" for row in data["items"])
    cli(repo, "handoff", "-o", str(path), expected=2)
    cli(repo, "session", "end", "early")
    cli(repo, "session", "start", "late", "--agent", "Reviewer", "--path", "clock.py")
    (repo / "clock.py").write_text("ttl = 600\n")
    second = json.loads(cli(repo, "verify", "expiry", "--task", "bug", "--yes", "--json").stdout)
    assert second["previous"]["outcome"] == "failed"
    assert second["outcome"] == "passed"
    cli(repo, "task", "bug", "verified", "--evidence", second["run"])
    cli(repo, "checkpoint", "--session", "late", "--milestone", "bug")
    cli(repo, "session", "end", "late")
    cli(repo, "doctor")
    assert "1 verified" in cli(repo, "status", "--strict").stdout
    assert second["run"] in cli(repo, "context", "--task", "expiry", "--budget", "8000").stdout
    history = json.loads(cli(repo, "history", "--id", "bug", "--json").stdout)
    assert [e["type"] for e in history] == ["memory.add", "task.update", "failure", "task.update"]
    assert history[-1]["detail"] == "verified · " + second["run"]
    assert git(repo, "diff", "--name-only") == "clock.py"


def test_cli_admin_and_guards(repo):
    assert "init" in cli(repo, "status", expected=2).stderr
    assert "continuity " in cli(repo, "--version").stdout
    cli(repo, "init")
    cli(repo, "record", "s", "constraint", "Only HTTPS")
    cli(repo, "review", "s", "accept", expected=2)
    cli(repo, "review", "s", "accept", "--yes")
    cli(repo, "config", "--budget", "500")
    cli(repo, "exclude", "*.local")
    cli(repo, "migrate", expected=2)
    cli(repo, "migrate", "--yes")
    key = json.loads(cli(repo, "backup", "--json").stdout)["backup"]
    assert key in cli(repo, "backup", "--list").stdout
    cli(repo, "recover", key, expected=2)
    cli(repo, "recover", key, "--yes")
    cli(repo, "record", "s", "task", "Replace", expected=2)
    cli(repo, "history", "--limit", "0", expected=2)
    cli(repo, "status", "--", "bad", expected=2)
    assert "Traceback" not in cli(repo, "context", "--budget", "1", expected=2).stderr


def test_cli_handles_non_git_folder(tmp_path):
    result = cli(tmp_path, "init", expected=2)
    assert "Git" in result.stderr and "Traceback" not in result.stderr
