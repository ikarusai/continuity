import sys

import pytest
from conftest import codes, git

from continuity.base import Error
from continuity.git import PATH_BYTES, Git, _matching_paths, _path_batches
from continuity.project import Project


def test_batched_anchor_arguments_bound_bytes_and_count():
    short = [f"src/file-{n}" for n in range(1000)]
    assert [len(group) for group in _path_batches(short)] == [512, 488]
    long = [f'{n}/"my folder"/' + "🕒" * 400 for n in range(130)]
    for entries in (long, [("head", path) for path in long]):
        groups = list(_path_batches(entries))
        assert len(groups) > 1 and [item for g in groups for item in g] == entries
        for group in groups:
            names = [item if isinstance(item, str) else item[1] for item in group]
            assert sum(len(p.encode()) + p.count('"') + 3 for p in names) <= PATH_BYTES
    assert list(_path_batches([])) == []


def test_changed_names_match_only_exact_path_components():
    watched = {"app", "app/sub", "app/s", "app/sub/name", "app/sub/name.py", "pp"}
    assert set(_matching_paths("app/sub/name.py", watched)) == {"app", "app/sub", "app/sub/name.py"}
    assert not set(_matching_paths("apple/sub/name.py", watched))


def test_dirty_staged_deleted_and_ignored(repo, project):
    (repo / "clock.py").write_text("new")
    (repo / "tests.txt").unlink()
    (repo / "a [1] file.py").write_text("separate")
    (repo / "ignore.local").write_text("none")
    files = project.status()["git"]["files"]
    assert {f["path"]: f["status"] for f in files} == {
        "clock.py": " M",
        "tests.txt": " D",
        "a [1] file.py": "??",
    }
    git(repo, "add", "clock.py")
    assert project.status()["git"]["files"][1]["status"] == "M "
    project.checkpoint()
    (repo / "clock.py").write_text("temporary")
    git(repo, "add", "clock.py")
    (repo / "clock.py").write_text("new")
    assert "stale-checkpoint" in codes(project.status())


def test_no_content_scan_of_clean_files(repo, project, monkeypatch):
    touched = []
    func = Git.fingerprint

    def trace(self, path, limit):
        touched.append(path)
        return func(self, path, limit)

    monkeypatch.setattr(Git, "fingerprint", trace)
    project.status()
    assert touched == []
    (repo / "new file").write_text("test")
    project.status()
    assert touched == ["new file"]


def test_unborn_detached_and_git_env(tmp_path, monkeypatch):
    path = tmp_path / "empty"
    path.mkdir()
    git(path, "init", "-qb", "main")
    engine = Project(path)
    engine.store.init()
    assert engine.status()["git"]["head"] is None
    git(
        path,
        "-c",
        "user.name=Sample",
        "-c",
        "user.email=x@example.invalid",
        "commit",
        "--allow-empty",
        "-qm",
        "start",
    )
    git(path, "switch", "--detach", "-q")
    monkeypatch.setenv("GIT_DIR", "/missing")
    assert Project(path).status()["git"]["branch"] == "(detached)"


def test_linked_worktrees_sharing_and_conflict(repo, project, tmp_path):
    other = tmp_path / "second tree"
    git(repo, "worktree", "add", "-qb", "branch2", str(other))
    second = Project(other)
    assert second.store.path == project.store.path
    assert second.git.worktree != project.git.worktree
    project.start("one", "Planner", ["clock.py"])
    second.start("two", "Editor", ["clock.py"])
    assert "overlap" in codes(project.status())
    second.register("ok", [sys.executable, "-c", "print(0)"])
    assert not project.status()["checks"]
    git(other, "commit", "--allow-empty", "-qm", "two")
    assert "stale-session" in codes(project.status())
    second.checkpoint(session="two")
    assert "different-revision" in codes(project.status())
    git(repo, "commit", "--allow-empty", "-qm", "one")
    (repo / "clock.py").write_text("overlap")
    assert {"incompatible-revision", "working-overlap", "overlap"} <= codes(project.status())
    with pytest.raises(Error, match="another"):
        project.end("two")
    second.end("two")
    assert "overlap" not in codes(project.status())
    project.record("rule", "requirement", "New rule", developer=True)
    assert "stale-session" in codes(project.status())
    project.checkpoint(session="one")
    assert not project.status()["reviews"]
    with pytest.raises(Error, match="unique"):
        project.start("one", "Second")


def test_revision_relations(repo, project):
    head = git(repo, "rev-parse", "HEAD")
    assert project.git.ancestry("1" * 40, head) == "unknown"
    assert project.git.ancestry(None, head) == "unknown"
    git(repo, "commit", "--allow-empty", "-qm", "next")
    new = git(repo, "rev-parse", "HEAD")
    assert project.git.ancestry(new, head) == "ahead"
    assert project.git.ancestry(head, new) == "behind"
    assert not project.git.changed_since(head, ["clock.py"], new)


def test_undeclared_edits_in_active_worktrees_are_detected(project, repo, tmp_path):
    second = tmp_path / "agent"
    git(repo, "worktree", "add", "-qb", "review", str(second))
    other = Project(second)
    other.start("background", "Review")
    (repo / "tests.txt").write_text("first")
    (second / "tests.txt").write_text("second")
    assert "working-overlap" in codes(project.status())
    other.end("background")
    assert "working-overlap" not in codes(project.status())
