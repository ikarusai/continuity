"""Native implementation facts, link invalidation and deliberate re-review."""

import json
import sys

import pytest
from conftest import cli, codes, git

from continuity.base import Error
from continuity.project import Project


def records(view):
    return {row["id"]: row for row in view["records"]}


def test_native_dirty_committed_and_restored_path(repo, project):
    project.record("observed", "dependency", "TTL is 900", paths=["clock.py"], developer=True)
    project.record("goal", "requirement", "TTL must be short", paths=["clock.py"], developer=True)
    project.record("docs", "task", "Explain the TTL", depends_on=["observed", "goal"])
    current = records(project.status())
    assert current["observed"]["anchor"]["commit"] == git(repo, "rev-parse", "HEAD")
    assert "anchor" not in current["goal"]
    assert not codes(project.status())
    (repo / "tests.txt").write_text("other\n")
    git(repo, "commit", "-qam", "Unrelated")
    assert not codes(project.status())
    (repo / "clock.py").write_text("ttl = 901\n")
    for edited in (False, True):
        if edited:
            git(repo, "commit", "-qam", "New limit")
        view = Project(repo).status()
        assert codes(view) == {"observation-changed", "obsolete-assumption"}
        assert records(view)["docs"]["review"] == ["dependency:observed"]
        assert not records(view)["goal"]["review"]
        assert "observation-changed" in project.bundle("docs").text
    (repo / "clock.py").write_text("ttl = 900\n")
    git(repo, "commit", "-qam", "Restore original")
    assert not project.status()["reviews"]


def test_directory_anchors_capture_dirty_content_and_restrictions(project, repo):
    (repo / "src").mkdir()
    name = repo / "src" / "job.py"
    name.write_text("count = 5\n")
    project.record(
        "limit",
        "decision",
        "Use five workers",
        why="Memory",
        paths=["src"],
        observe=True,
        developer=True,
    )
    item = project.bundle("limit").document["items"][0]
    assert item["anchor"]["overlay"] and "count =" not in json.dumps(item)
    assert not project.status()["reviews"]
    name.write_text("count = 6\n")
    assert "observation-changed" in codes(project.status())
    name.write_text("count = 5\n")
    assert not project.status()["reviews"]
    project.exclude("src")
    view = project.status()
    assert "observation-changed" in codes(view)
    assert "job.py" not in json.dumps(view)
    assert all(issue["paths"] == [] for issue in view["reviews"])


def test_restricted_tracked_edit_invalidates_only_its_parent_observation(project, repo):
    child = repo / "app" / "internal" / "driver.py"
    child.parent.mkdir(parents=True)
    child.write_text("enabled = True\n")
    git(repo, "add", "app")
    git(repo, "commit", "-qm", "Driver")
    project.record("app", "dependency", "Driver enabled", paths=["app"], developer=True)
    project.record("clock", "dependency", "Seconds", paths=["clock.py"], developer=True)
    project.exclude("app/internal/*")
    child.write_text("enabled = False\n")
    view = project.status()
    assert records(view)["app"]["review"] == ["observation-changed"]
    assert records(view)["clock"]["review"] == []
    assert "driver.py" not in json.dumps(view)


def test_rename_requires_explicit_reattestation_and_downstream_review(project, repo):
    event = project.record(
        "limit", "dependency", "Returns seconds", paths=["clock.py"], developer=True
    )
    project.record("client", "task", "Use same units", depends_on=["limit"])
    git(repo, "mv", "clock.py", "duration.py")
    git(repo, "commit", "-qm", "Rename")
    assert "observation-changed" in codes(project.status())
    with pytest.raises(Error, match="approval"):
        project.reanchor("limit", "Renamed", paths=["duration.py"])
    with pytest.raises(Error, match="State changed"):
        project.reanchor("limit", "Renamed", paths=["duration.py"], approved=True, expected=1)
    cli(
        repo,
        "reanchor",
        "limit",
        "--path",
        "duration.py",
        "--why",
        "Same units after move",
        "--yes",
    )
    assert codes(project.status()) == {"obsolete-assumption"}
    project.relink("client", ["limit"], "Units still match", approved=True)
    assert not codes(project.status())
    assert records(project.status())["limit"]["paths"] == ["duration.py"]
    assert project.store.inspect()[event["seq"] - 1] == event


def test_observation_evidence_must_still_be_current(project, repo):
    project.register("unit", [sys.executable, "-I", "-c", "pass"])
    first = project.verify(approved=True)["run"]
    project.record(
        "proof", "dependency", "Returns UTC", paths=["clock.py"], developer=True, evidence=first
    )
    project.record("use", "task", "Use it", depends_on=["proof"])
    assert not project.status()["reviews"]
    project.verify(approved=True)
    assert first in {
        i["id"] for i in project.bundle("use").document["items"] if i["kind"] == "check"
    }
    (repo / "clock.py").write_text("ttl = 901\n")
    assert "observation-evidence-stale" in codes(project.status())
    with pytest.raises(Error, match="current"):
        project.reanchor("proof", "Checked", evidence=first, approved=True)
    with pytest.raises(Error, match="evidence"):
        project.reanchor("proof", "Checked", approved=True)
    latest = project.verify(approved=True)["run"]
    project.reanchor("proof", "Reviewed passing test", evidence=latest, approved=True)
    assert records(project.status())["proof"]["evidence"] == latest
    assert not records(project.status())["proof"]["review"]


def test_opt_out_old_rows_and_forgeries(project, repo):
    cli(
        repo,
        "record",
        "doc",
        "dependency",
        "Document the API",
        "--developer",
        "--path",
        "clock.py",
        "--no-observe",
    )
    assert "anchor" not in records(project.status())["doc"]
    project.reanchor("doc", "Now attested to this tree", approved=True)
    assert "anchor" in records(project.status())["doc"]
    for fields in (
        {"observe": True},
        {"observe": True, "paths": [".env"]},
        {"anchor": {"commit": "a" * 40}},
        {"evidence": "run-1", "observe": False},
    ):
        with pytest.raises(Error):
            project.record("new", "constraint", "Bad input", developer=True, **fields)
    project.record("review", "dependency", "Pending", paths=["clock.py"])
    with pytest.raises(Error):
        project.reanchor("review", "Unreviewed", approved=True)
    (repo / "clock.py").unlink()
    with pytest.raises(Error, match="stale"):
        project.review("review", "accept", approved=True)
