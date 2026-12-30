import pytest
from conftest import codes, git, pending

from continuity.base import Error
from continuity.state import State


def test_authority_requires_explicit_review_and_replacement(project):
    project.record(
        "original",
        "requirement",
        "Keep sessions for fifteen minutes.",
        developer=True,
        topic="expiry",
        value="900",
    )
    with pytest.raises(Error, match="developer"):
        project.record("short", "requirement", "Expire sooner.", supersedes="original")
    with pytest.raises(Error, match="already"):
        project.record("original", "requirement", "Overwrite.", developer=True)
    project.record(
        "short", "requirement", "Keep sessions for ten minutes.", topic="expiry", value="600"
    )
    assert "contradiction" in codes(project.status())
    with pytest.raises(Error, match="approval"):
        project.review("short", "accept", supersedes="original")
    project.review("short", "accept", approved=True, supersedes="original", expected=3)
    view = project.status()
    assert "contradiction" not in codes(view)
    assert view["records"][0]["replaced_by"] == "short"
    assert view["records"][1]["authority"] == "developer"
    assert "fifteen" not in project.bundle("expiry").text
    with pytest.raises(Error):
        project.review("short", "dismiss", approved=True)


def test_decision_reason_alternatives_and_transitive_obsolescence(project):
    with pytest.raises(Error, match="why"):
        project.record("clock", "decision", "Use UTC.")
    project.record(
        "clock",
        "decision",
        "Use UTC.",
        why="Avoid daylight saving shifts.",
        rejected=["Wall time"],
        developer=True,
    )
    project.record("cache", "dependency", "Use UTC keys.", depends_on=["clock"], developer=True)
    project.record("patch", "task", "Patch the serializer.", depends_on=["cache"])
    project.record(
        "clock2",
        "decision",
        "Store epoch seconds.",
        why="Stable wire format.",
        supersedes="clock",
        developer=True,
    )
    view = project.status()
    assert view["records"][0]["rejected"] == ["Wall time"]
    assert {i["ids"][0] for i in view["reviews"] if i["code"] == "obsolete-assumption"} == {
        "cache",
        "patch",
    }
    assert "Stable wire format." in project.bundle("clock").text


def test_suggestions_do_not_become_requirements(project):
    project.record("strict", "constraint", "Never use cookies", developer=True)
    project.record("weak", "convention", "Always use cookies")
    assert "contradiction" in codes(project.status())
    project.review("weak", "dismiss", approved=True)
    assert "contradiction" not in codes(project.status())
    assert "Always" not in project.bundle("cookies").text


def test_preconditions_and_reducer_determinism(project):
    with pytest.raises(Error):
        project.record("bad", "requirement", "", depends_on=["missing"])
    with pytest.raises(Error):
        project.record("bad", "other", "Hi")
    project.record("step", "task", "Fix bug", expected=1)
    with pytest.raises(Error, match="State changed"):
        project.task("step", "claimed", expected=1)
    project.task("step", "claimed", note="Agent said it worked.")
    with pytest.raises(Error, match="passing"):
        project.task("step", "verified", evidence="run-404")
    with pytest.raises(Error, match="Milestones"):
        project.checkpoint(milestones=["step"])
    project.task("step", "failed")
    project.failure("Boundary was inclusive", "Changed the clock", "Still fails", task="step")
    assert "task-failed" in codes(project.status())
    project.task("step", "pending")
    before = project.store.inspect()
    assert State.replay(before) == State.replay(before)
    assert project.status() == project.status()
    assert project.store.inspect() == before


def test_checkpoint_tracks_actual_evidence_and_new_dirt(repo, project):
    run = pending(project)
    project.task("boundary", "verified", evidence=run["run"])
    cp = project.checkpoint(note="Next check desktop", pending=["Test time zone."])
    assert cp["data"]["milestones"] == {"boundary": run["run"]}
    assert cp["data"]["checks"][0]["current"]
    assert project.status()["tasks"]["verified"] == 1
    (repo / "clock.py").write_text("ttl = 901\n")
    view = project.status()
    assert view["tasks"]["verified"] == 0 and view["tasks"]["claimed"] == 1
    assert {"stale-checkpoint", "stale-evidence", "stale-check"} <= codes(view)
    assert not project.checkpoint()["data"]["milestones"]
    git(repo, "add", "clock.py")
    assert "stale-checkpoint" in codes(project.status())
    git(repo, "commit", "-qm", "New revision")
    assert project.status()["git"]["files"] == []
    assert "stale-evidence" in codes(project.status())


def test_pending_claimed_failed_are_distinct(project):
    for key, status in (("a", "pending"), ("b", "claimed"), ("c", "failed")):
        project.record(key, "issue", "Bug " + key)
        project.task(key, status)
    assert project.status()["tasks"] == {"pending": 1, "claimed": 1, "verified": 0, "failed": 1}
    with pytest.raises(Error):
        project.task("a", "claimed", evidence="run-1")
    with pytest.raises(Error):
        project.task("c", "verified")


def test_relink_preserves_history_and_handles_later_dependency_order(project):
    project.record("base", "requirement", "First", developer=True)
    project.record("work", "task", "Apply rule", depends_on=["base"])
    project.record(
        "dependent", "decision", "Follow rule", why="Required", developer=True, depends_on=["work"]
    )
    project.record("revision", "requirement", "Revised", supersedes="base", developer=True)
    assert "obsolete-assumption" in codes(project.status())
    project.task("work", "claimed")
    assert "obsolete-assumption" in codes(project.status())
    with pytest.raises(Error, match="cycle"):
        project.relink("work", ["dependent"], "oops", approved=True)
    project.relink("work", ["revision"], "Review changed scope", approved=True)
    project.relink("dependent", ["work"], "Still valid", approved=True)
    assert not codes(project.status())
    assert project.store.inspect()[2]["data"]["depends_on"] == ["base"]
    project.record("third", "requirement", "Third", developer=True, supersedes="revision")
    assert {r["ids"][0] for r in project.status()["reviews"]} == {"work", "dependent"}


def test_unchanged_git_cannot_hide_stale_memory_or_test_evidence(project):
    pending(project)
    first = project.checkpoint(note="Continue yesterday's approach")
    project.record("rule", "constraint", "Do not use floats", developer=True)
    view = project.status()
    assert first["data"]["git"] == view["git"]
    assert "stale-checkpoint" in codes(view)
    assert any("memory" in i["message"] for i in view["reviews"])
    bundle = project.bundle("expiry")
    assert bundle.document["checkpoint"] == "stale"
    assert any(
        i["kind"] == "checkpoint" and i["status"] == "stale" for i in bundle.document["items"]
    )
    project.checkpoint()
    assert project.bundle("expiry").document["checkpoint"] == "matching"
    project.verify(approved=True)
    assert any("evidence changed" in i["message"] for i in project.status()["reviews"])
    project.checkpoint()
    assert "stale-checkpoint" not in codes(project.status())


def test_unfinished_work_is_an_explicit_blocker_for_dependant_tasks(project):
    initial = pending(project)
    project.record("publish", "task", "Finalize docs", depends_on=["boundary"])
    passing = project.verify(task="publish", approved=True)
    assert "blocked-dependency" in codes(project.status())
    with pytest.raises(Error, match="prerequisites"):
        project.task("publish", "verified", evidence=passing["run"])
    project.task("boundary", "verified", evidence=initial["run"])
    project.relink("publish", ["boundary"], "Boundary now verified", approved=True)
    passing = project.verify(task="publish", approved=True)
    project.task("publish", "verified", evidence=passing["run"])
    assert project.status()["tasks"]["verified"] == 2
    assert not codes(project.status())
