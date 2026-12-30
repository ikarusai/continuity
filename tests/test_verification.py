import os
import subprocess
import sys
import time

import pytest
from conftest import codes, pending

from continuity.base import Error


def test_failed_command_cannot_mark_work_done_even_when_note_claims_success(project):
    failed = pending(project, "import sys; print('tests passed'); sys.exit(7)")
    assert failed["results"][0]["exit"] == 7
    assert failed["outcome"] == "failed"
    with pytest.raises(Error, match="passing"):
        project.task("boundary", "verified", evidence=failed["run"])
    project.task("boundary", "claimed", note="Tests passed")
    assert "check-failed" in codes(project.status())
    assert project.status()["tasks"]["verified"] == 0
    project.register("unit", [sys.executable, "-c", "print(1)"], replace=True)
    passed = project.verify(task="boundary", approved=True)
    assert passed["previous"]["outcome"] == "failed"
    assert not passed["previous"]["same_commands"]
    assert not passed["previous"]["same_output"]
    assert passed["previous"]["same_tree"]
    project.task("boundary", "verified", evidence=passed["run"])
    assert not codes(project.status())


def test_wrong_task_unscoped_and_earlier_checks_are_invalid(project):
    run = pending(project)
    project.record("different", "task", "Something else")
    for key, evidence in (
        ("different", run["run"]),
        ("boundary", project.verify(approved=True)["run"]),
    ):
        with pytest.raises(Error, match="passing"):
            project.task(key, "verified", evidence=evidence)
    project.task("boundary", "claimed")
    with pytest.raises(Error, match="passing"):
        project.task("boundary", "verified", evidence=run["run"])


def test_command_never_runs_on_registration_or_observation(repo, project):
    marker = repo / "ran.local"
    project.register("run", [sys.executable, "-c", "open('ran.local','w').close()"])
    project.plan()
    project.status()
    project.doctor()
    project.checkpoint()
    project.bundle("run")
    with pytest.raises(Error, match="approval"):
        project.verify()
    with pytest.raises(Error, match="plan changed"):
        project.verify(approved=True, plan_digest="unreviewed")
    assert not marker.exists()
    assert project.verify(approved=True)["outcome"] == "passed"
    assert marker.exists()


def test_mutating_check_is_unstable(project):
    run = pending(project, "from pathlib import Path; Path('clock.py').write_text('new')")
    assert run["outcome"] == "unstable"
    assert run["results"][0]["exit"] == 0
    with pytest.raises(Error, match="passing"):
        project.task("boundary", "verified", evidence=run["run"])


def test_interrupted_run_invalidates_previous_pass(repo, project):
    run = pending(project)
    project.task("boundary", "verified", evidence=run["run"])
    script = """
import os
from continuity import checks
from continuity.project import Project
checks.execute=lambda *a: os._exit(73)
Project().verify(task="boundary",approved=True)
"""
    cp = subprocess.run([sys.executable, "-c", script], cwd=repo, timeout=15)
    assert cp.returncode == 73
    assert {"unfinished-check", "stale-evidence"} <= codes(project.status())
    recovered = project.verify(task="boundary", approved=True)
    assert recovered["previous"]["outcome"] == "unfinished"
    assert "unfinished-check" not in codes(project.status())


def test_timeout_and_large_output(project):
    project.register("sleep", [sys.executable, "-c", "import time; time.sleep(20)"], timeout=1)
    started = time.monotonic()
    assert project.verify(approved=True)["results"][0]["outcome"] == "timeout"
    assert time.monotonic() - started < 10
    project.remove_check("sleep")
    project.register("noisy", [sys.executable, "-c", "print('Z'*250000)"], capture=True)
    sample = project.verify(approved=True)["results"][0]
    assert sample["truncated"] and sample["bytes"] >= 250000 and not sample["excerpt"]


def test_env_filtered_arguments_never_interpreted_as_shell(project, repo, monkeypatch):
    monkeypatch.setenv("EXAMPLE_CREDENTIAL", "sensitive")
    project.register(
        "safe",
        [
            sys.executable,
            "-c",
            "import os,sys; print(os.getenv('EXAMPLE_CREDENTIAL')); print(sys.argv[1])",
            "; touch marker",
        ],
        capture=True,
    )
    result = project.verify(approved=True)
    assert "None" in result["results"][0]["excerpt"]
    assert not (repo / "marker").exists()
    project.remove_check("safe")
    with pytest.raises(Error, match="Unknown"):
        project.remove_check("safe")


def test_binary_binding_and_tampered_registration(project):
    project.register("unit", [sys.executable, "-c", "print(42)"])
    with project.store.transaction() as tx:
        tx.db.execute("UPDATE checks SET spec='{}'")
    with pytest.raises(Error, match="configuration changed"):
        project.verify(approved=True)
    assert "invalid-check:unit" in project.doctor()["reviews"]
    with pytest.raises(Error, match="replace"):
        project.register("unit", [sys.executable])
    with pytest.raises(Error, match="timeout"):
        project.register("x", [sys.executable], timeout=0)


def test_captured_tracebacks_exclude_checkout_path(project, repo):
    (repo / "broken.py").write_text("assert False, 'expiry mismatch'\n")
    project.register("regression", [sys.executable, "broken.py"], capture=True)
    result = project.verify(approved=True)["results"][0]
    assert "AssertionError" in result["excerpt"] and "expiry mismatch" in result["excerpt"]
    assert str(repo) not in result["excerpt"] and "sample project" not in result["excerpt"]


def test_readding_the_same_command_does_not_revive_a_pass(project):
    result = pending(project)
    argv = project.plan()["unit"]["argv"]
    project.task("boundary", "verified", evidence=result["run"])
    project.remove_check("unit")
    project.register("unit", argv, capture=True)
    assert project.status()["tasks"]["verified"] == 0
    with pytest.raises(Error, match="passing"):
        project.task("boundary", "verified", evidence=result["run"])


def test_separate_failing_check_cannot_be_hidden_by_a_passing_smoke_test(project):
    project.record("work", "task", "Exercise scope")
    project.register("regression", [sys.executable, "-c", "raise SystemExit(1)"])
    project.register("smoke", [sys.executable, "-c", "pass"])
    project.verify(["regression"], task="work", approved=True)
    smoke = project.verify(["smoke"], task="work", approved=True)
    with pytest.raises(Error, match="passing"):
        project.task("work", "verified", evidence=smoke["run"])


def test_removed_local_registration_invalidates_prior_evidence(project):
    run = pending(project)
    project.task("boundary", "verified", evidence=run["run"])
    with project.store.transaction() as tx:
        tx.db.execute("DELETE FROM checks")
    view = project.status()
    assert {"invalid-check", "stale-check", "stale-evidence"} <= codes(view)
    assert view["tasks"]["claimed"] == 1
    assert "invalid-check" in project.bundle("boundary").document["warnings"]
    assert "missing-check-registration" in project.doctor()["reviews"]


@pytest.mark.skipif(os.name == "nt", reason="POSIX executable loss and replacement")
def test_changed_executable_invalidates_a_verified_task(project, tmp_path):
    file = tmp_path / "check-runner"
    file.write_text("#!/bin/sh\nexit 0\n")
    file.chmod(0o700)
    project.record("proof", "task", "Check environment")
    project.register("portable", [str(file)])
    run = project.verify(task="proof", approved=True)
    project.task("proof", "verified", evidence=run["run"])
    assert project.status()["tasks"]["verified"] == 1
    file.write_text("#!/bin/sh\nexit 1\n")
    assert "invalid-check" in codes(project.status())
    assert project.status()["tasks"]["claimed"] == 1
    with pytest.raises(Error, match="executable changed"):
        project.verify(task="proof", approved=True)
    file.unlink()
    assert "invalid-check:portable" in project.doctor()["reviews"]


def test_runner_changed_during_execution_cannot_produce_a_pass(project, monkeypatch):
    from continuity import checks

    execute = checks.execute

    def change(*args):
        result = execute(*args)
        monkeypatch.setattr(checks, "_identity", lambda path: [])
        monkeypatch.setattr(checks, "_binary", lambda path: "0" * 64)
        return result

    monkeypatch.setattr(checks, "execute", change)
    run = pending(project)
    assert run["results"][0]["exit"] == 0
    assert run["outcome"] == "unstable"
