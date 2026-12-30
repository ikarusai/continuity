"""Exercise action and failure history across processes, worktrees and repairs."""

import json
import sys

import pytest
from conftest import cli, codes, git

from continuity.base import Error
from continuity.project import Project
from continuity.state import State


def observed_failure(project):
    project.record("deadline", "task", "Change duration", paths=["clock.py"])
    project.register(
        "boundary",
        [
            sys.executable,
            "-IB",
            "-c",
            "from pathlib import Path; assert '600' in Path('clock.py').read_text()",
        ],
    )
    old = project.verify(task="deadline", approved=True)
    assert old["outcome"] == "failed"
    event = project.failure("Clock expires too late", "Round the time", "No change", run=old["run"])
    return f"failure-{event['seq']}", old["run"]


def test_exact_replay_then_resolve_regress_and_repair(project, repo):
    key, failed = observed_failure(project)
    row = project.status()["failures"][0]
    assert (row["task"], row["status"], row["failed_run"]) == ("deadline", "open", failed)
    (repo / "clock.py").write_text("ttl = 600\n")
    success = project.verify(task="deadline", approved=True)
    project.task("deadline", "verified", evidence=success["run"])
    # A pass without a causal explanation cannot close the reported failure.
    attempt = project.status()["failures"][0]
    assert attempt["status"] == "open" and attempt["retested_by"] == success["run"]
    with pytest.raises(Error, match="approval"):
        project.resolve(key, "Fixed it")
    project.resolve(
        key, "Use the lower limit", cause="Wrong default", evidence=success["run"], approved=True
    )
    view = Project(repo).status()
    assert not codes(view)
    assert view["failures"][0]["status"] == "resolved"
    item = next(i for i in project.bundle("deadline").document["items"] if i["kind"] == "failure")
    assert (item["event_id"], item["evidence"], item["failed_run"]) == (key, success["run"], failed)
    assert "Wrong default" in item["text"] and "Use the lower limit" in item["text"]
    assert project.bundle("Wrong default").document["focus"] == ["deadline"]
    with pytest.raises(Error, match="already"):
        project.resolve(key, "Again", approved=True)
    (repo / "clock.py").write_text("ttl = 900\n")
    view = project.status()
    assert view["failures"][0]["status"] == "needs-review"
    assert "resolution-stale" in codes(view)
    later = project.verify(task="deadline", approved=True)
    view = project.status()
    assert view["failures"][0]["status"] == "reopened"
    assert view["failures"][0]["regression"] == later["run"]
    assert "regression" in codes(view)
    (repo / "clock.py").write_text("ttl = 600\n")
    repaired = project.verify(task="deadline", approved=True)
    project.task("deadline", "verified", evidence=repaired["run"])
    assert project.status()["failures"][0]["status"] == "reopened"
    project.resolve(key, "Restored limit", evidence=repaired["run"], approved=True)
    assert project.status()["failures"][0]["status"] == "resolved"
    assert len([e for e in project.store.inspect() if e["type"] == "experience.resolve"]) == 2


def test_reject_stale_unrelated_or_different_task_checks(project, repo):
    key, failed = observed_failure(project)
    project.record("copy", "task", "Copy docs")
    with pytest.raises(Error, match="failed run"):
        project.failure("A", "B", "C", run=failed, task="copy")
    (repo / "clock.py").write_text("ttl = 600\n")
    good = project.verify(task="deadline", approved=True)["run"]
    project.register("smoke", [sys.executable, "-IB", "-c", "pass"])
    other = project.verify(["boundary"], task="copy", approved=True)["run"]
    smoke = project.verify(["smoke"], task="deadline", approved=True)["run"]
    assert next(r for r in project.status()["runs"] if r["id"] == smoke)["current"]
    for proof in (failed, other, smoke, "run-999"):
        with pytest.raises(Error, match="newer current pass"):
            project.resolve(key, "Not enough", evidence=proof, approved=True)
    with pytest.raises(Error, match="failed run"):
        project.failure("A", "B", "C", run=good)
    project.failure("Other error", "Alternate", "Still broken", task="deadline")
    second = project.status()["failures"][1]["id"]
    assert second != key
    with pytest.raises(Error, match="newer"):
        project.resolve(second, "Predates report", evidence=good, approved=True)
    project.resolve(key, "Approved correction", approved=True)
    view = project.status()
    assert view["tasks"]["verified"] == 0
    assert view["failures"][0]["resolution"]["evidence"] is None
    assert view["failures"][1]["status"] == "open"


def test_cannot_reuse_a_pass_before_a_regression_on_identical_files(project, repo):
    key, _ = observed_failure(project)
    good = "ttl = 600\n"
    (repo / "clock.py").write_text(good)
    previous = project.verify(task="deadline", approved=True)["run"]
    project.resolve(key, "New limit", evidence=previous, approved=True)
    (repo / "clock.py").write_text("ttl = 900\n")
    regression = project.verify(task="deadline", approved=True)["run"]
    (repo / "clock.py").write_text(good)
    new = project.verify(task="deadline", approved=True)["run"]
    view = project.status()
    assert next(r for r in view["runs"] if r["id"] == previous)["current"]
    assert view["failures"][0]["regression"] == regression
    with pytest.raises(Error, match="newer current pass"):
        project.resolve(key, "Old evidence", evidence=previous, approved=True)
    project.resolve(key, "New evidence", evidence=new, approved=True)
    assert project.status()["failures"][0]["status"] == "resolved"


def test_action_persists_after_other_checkpoint_and_reopens(project, repo):
    project.record("docs", "task", "Write help", paths=["tests.txt"])
    project.record("code", "task", "Write code", paths=["clock.py"])
    plan = "Show examples for fractional clocks."
    old = project.checkpoint(task="docs", pending=[plan, plan], paths=["tests.txt"])
    first, second = [f"action-{old['seq']}-{i}" for i in (1, 2)]
    project.checkpoint(task="code", note="UTC work", paths=["clock.py"])
    book = Project(repo)

    def open_actions():
        return [i["id"] for i in book.bundle("docs").document["items"] if i["kind"] == "action"]

    assert set(open_actions()) == {first, second}
    assert "docs" in book.bundle("fractional clocks").document["focus"]
    with pytest.raises(Error, match="approval"):
        book.resolve(first, "Added example")
    with pytest.raises(Error, match="Only failures"):
        book.resolve(first, "Added example", cause="N/A", approved=True)
    book.resolve(first, "Added example", approved=True)
    assert open_actions() == [second]
    with pytest.raises(Error, match="State changed"):
        book.reopen(first, "Recheck", approved=True, expected=1)
    book.reopen(first, "The sample is incomplete", approved=True)
    assert "The sample is incomplete" in book.bundle("docs").text
    with pytest.raises(Error, match="previously"):
        book.reopen(first, "Again", approved=True)
    assert book.store.inspect()[old["seq"] - 1] == old
    assert State.replay(book.store.inspect()) == State.replay(book.store.inspect())


def test_legacy_action_in_another_worktree_is_local(project, repo, tmp_path):
    cp = project.checkpoint(pending=["Check decimal precision."])
    assert cp["v"] == 1
    key = f"action-{cp['seq']}-1"
    project.checkpoint(note="Separate task")
    assert key in project.bundle("Continue open work").text
    linked = tmp_path / "other"
    git(repo, "worktree", "add", "-qb", "other", str(linked))
    other = Project(linked)
    assert key not in other.bundle("Continue open work").text
    with pytest.raises(Error, match="checkout"):
        other.resolve(key, "Different tree", approved=True)
    project.resolve(key, "Done", approved=True)
    assert "decimal precision" not in project.bundle("Continue open work").text


def test_action_regression_relates_the_check_and_supersedes_old_reason(project, repo):
    observed_failure(project)
    cp = project.checkpoint(task="deadline", pending=["Repeat the boundary check"])
    key = f"action-{cp['seq']}-1"
    project.resolve(key, "Initial review", approved=True)
    project.reopen(key, "Old review request", approved=True)
    (repo / "clock.py").write_text("ttl = 600\n")
    passed = project.verify(task="deadline", approved=True)["run"]
    project.resolve(key, "Checked", approved=True, evidence=passed)
    (repo / "clock.py").write_text("ttl = 900\n")
    regression = project.verify(task="deadline", approved=True)["run"]
    view = project.status()
    assert "reopening" not in view["actions"][0]
    items = project.bundle("deadline", budget=4000).document["items"]
    action = next(i for i in items if i["kind"] == "action")
    assert items[0]["id"] == action["regression"] == regression
    assert action["evidence"] == passed and action["status"] == "reopened"
    assert "Old review request" not in action["text"]


def test_cli_lifecycle_privacy_and_compare_append(repo, project):
    project.record("task", "task", "Write parser")
    res = cli(
        repo,
        "failure",
        "Bad input",
        "--task",
        "task",
        "--attempt",
        "Trim",
        "--outcome",
        "Still invalid",
    )
    assert "failure-3" in res.stdout
    cli(repo, "checkpoint", "--task", "task", "--pending", "Rerun parser")
    assert "action-4-1" in cli(repo, "status").stdout
    cli(
        repo,
        "resolve",
        "failure-3",
        "--cause",
        "password=not_for_export",
        "--why",
        "Correct escaped literals",
        "--at",
        "4",
        "--yes",
    )
    cli(repo, "resolve", "action-4-1", "--why", "Reran", "--yes")
    status = json.loads(cli(repo, "status", "--json").stdout)
    assert status["failures"][0]["status"] == "resolved"
    assert status["actions"][0]["status"] == "resolved"
    assert "not_for_export" not in json.dumps(status)
    assert "not_for_export" not in project.bundle("task").text
    cli(repo, "reopen", "failure-3", "--why", "Another input fails", "--yes")
    assert "Another input fails" in project.bundle("task").text
