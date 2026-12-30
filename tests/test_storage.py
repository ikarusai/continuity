import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import cli, codes, pending, repo_at

from continuity.base import Error, canonical, decode, regular, write_new
from continuity.project import Project
from continuity.store import SCHEMA


def test_uninitialized_idempotent_and_identity(repo):
    p = Project(repo)
    with pytest.raises(Error, match="init"):
        p.status()
    assert p.store.init()
    assert not p.store.init()
    if os.name != "nt":
        assert p.store.directory.stat().st_mode & 0o077 == 0
        assert p.store.path.stat().st_mode & 0o077 == 0
    assert p.store.inspect()[0]["data"]["project"] == p.git.project
    assert not (repo / ".continuity").exists()


def test_no_automatic_rollback_or_overwrite_on_recovery(project):
    key = project.store.backup()
    project.record("foo", "task", "One")
    with pytest.raises(Error, match="discard"):
        project.store.recover(key)
    with pytest.raises(Error, match="backup ID"):
        project.store.recover("../invalid")
    assert project.store.backups()[0]["id"] == key
    assert project.status()["revision"] == 2


def test_backup_and_recovery_revoke_commands(project):
    run = pending(project)
    project.task("boundary", "verified", evidence=run["run"])
    events = project.store.inspect()
    key = project.store.backup()
    private_copy = project.store.directory / f"backup-{key}.sqlite3"
    with sqlite3.connect(private_copy) as db:
        assert db.execute("select count(*) from checks").fetchone() == (0,)
    db.close()
    assert b"print('pass')" not in private_copy.read_bytes()
    project.store.path.write_bytes(b"damaged state")
    with pytest.raises(sqlite3.DatabaseError):
        project.status()
    assert project.store.recover(key) == len(events)
    quarantine = next(project.store.directory.glob("quarantine-*"))
    assert quarantine.read_bytes() == b"damaged state"
    if os.name != "nt":
        assert quarantine.stat().st_mode & 0o077 == 0
    assert project.store.inspect()[:-1] == events
    assert "stale-evidence" in codes(project.status())
    with pytest.raises(Error, match="No checks"):
        project.verify(approved=True)


def test_recovery_of_old_actions_and_new_resolutions_requires_fresh_evidence(project):
    project.record("boundary", "task", "Review clock")
    cp = project.checkpoint(pending=["Document the limit"])
    action = f"action-{cp['seq']}-1"
    project.register("smoke", [sys.executable, "-IB", "-c", "pass"])
    proof = project.verify(approved=True)["run"]
    project.record(
        "runtime", "dependency", "Uses seconds", paths=["clock.py"], developer=True, evidence=proof
    )
    project.resolve(action, "Added the example", evidence=proof, approved=True)
    before = project.store.inspect()
    assert {e["v"] for e in before} == {1, 2}
    assert project.status()["actions"][0]["status"] == "resolved"
    key = project.store.backup()
    project.store.path.write_bytes(b"damaged test database")
    assert project.store.recover(key) == len(before)
    assert project.store.inspect()[:-1] == before
    restored = project.status()
    assert restored["actions"][0]["status"] == "needs-review"
    assert restored["actions"][0]["resolution"]["evidence"] == proof
    assert {"observation-evidence-stale", "resolution-stale"} <= codes(restored)
    assert action in project.bundle("boundary").text


def test_integrity_checks_and_triggers(project):
    with sqlite3.connect(project.store.path) as db:
        for stmt in (
            "DELETE FROM events",
            "UPDATE events SET hash='other'",
            "INSERT OR REPLACE INTO events VALUES(1,'{}','other')",
        ):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(stmt)
        db.execute("DROP TRIGGER immutable_update")
        db.execute("UPDATE events SET hash='other'")
    db.close()
    with pytest.raises(Error, match="Damaged event"):
        project.store.inspect()


def test_upgrade_preserves_events_backup_and_refuses_future_state(project):
    project.record("rule", "requirement", "No telemetry", developer=True)
    before = project.store.inspect()
    with sqlite3.connect(project.store.path) as db:
        db.execute("DROP TABLE checks")
        db.execute("PRAGMA user_version=1")
    db.close()
    with pytest.raises(Error, match="migrate"):
        project.status()
    key = project.store.migrate()
    assert key == project.store.backups()[0]["id"]
    assert project.store.inspect()[:-1] == before
    assert project.store.inspect()[-1]["data"] == {"from": 1, "to": SCHEMA}
    assert not project.store.migrate()
    with sqlite3.connect(project.store.path) as db:
        db.execute("PRAGMA user_version=1000")
    db.close()
    with pytest.raises(Error, match="Unsupported"):
        project.store.migrate()
    with pytest.raises(Error, match="Unsupported"):
        project.status()


def test_concurrent_cli_processes_commit_every_event(repo, project):
    def writer(i):
        return cli(repo, "record", f"t{i}", "task", "Save work", "--json").stdout

    with ThreadPoolExecutor(5) as pool:
        events = list(pool.map(writer, range(14)))
    assert sorted(decode(event)["seq"] for event in events) == list(range(2, 16))
    assert project.status()["tasks"]["pending"] == 14
    assert len(project.store.inspect()) == 15


def test_concurrent_compare_and_append_only_one_wins(project):
    def writer(i):
        try:
            project.record(f"work-{i}", "task", "Test", expected=1)
            return 1
        except Error:
            return 0

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(writer, range(8))) == 1
    assert len(project.store.inspect()) == 2


def test_process_exit_mid_transaction_recovers_last_complete_state(project, repo):
    project.record("durable", "task", "Before interruption")
    script = """
import os
from continuity.project import Project
p=Project()
with p.store.transaction() as tx:
    tx.db.execute('PRAGMA cache_size=2')
    for i in range(60):
        tx.append('failure', {'error':'x'*5000})
    os._exit(77)
"""
    result = subprocess.run([sys.executable, "-c", script], cwd=repo, timeout=20)
    assert result.returncode == 77
    assert len(project.store.inspect()) == 2
    assert project.status()["records"][0]["id"] == "durable"
    project.record("after", "task", "After interruption")
    assert project.status()["revision"] == 3


def test_export_is_exclusive_and_json_defensive(tmp_path):
    target = tmp_path / "private"
    write_new(target, b"first")
    with pytest.raises(Error, match="exists"):
        write_new(target, b"second")
    assert target.read_bytes() == b"first"
    assert regular(target)
    for data in ('{"x":1,"x":2}', "NaN", "{", '"\\ud800"'):
        with pytest.raises(Error):
            decode(data)
    assert canonical({"b": True, "a": 1}) == '{"a":1,"b":true}'


def test_private_root_guard(repo, monkeypatch, tmp_path):
    monkeypatch.setenv("CONTINUITY_HOME", str(repo / "local"))
    with pytest.raises(Error, match="outside"):
        Project(repo)
    monkeypatch.setenv("CONTINUITY_HOME", "relative")
    with pytest.raises(Error, match="absolute"):
        Project(repo)
    if os.name != "nt":
        home = tmp_path / "insecure"
        home.mkdir(mode=0o755)
        home.chmod(0o755)
        monkeypatch.setenv("CONTINUITY_HOME", str(home))
        with pytest.raises(Error, match="private"):
            Project(repo).store.init()


def test_recovery_will_not_erase_a_future_version(project):
    backup = project.store.backup()
    with sqlite3.connect(project.store.path) as db:
        db.execute("pragma user_version=99")
    db.close()
    with pytest.raises(Error, match="Unsupported"):
        project.store.recover(backup)


def test_recovery_cannot_overwrite_another_projects_healthy_database(project, tmp_path):
    backup = project.store.backup()
    other = Project(repo_at(tmp_path / "second"))
    other.store.init()
    other.record("important", "task", "Local work in a different repository")
    original = other.store.path.read_bytes()
    project.store.path.write_bytes(original)
    with pytest.raises(Error, match="does not belong"):
        project.store.recover(backup)
    assert project.store.path.read_bytes() == original
    assert not list(project.store.directory.glob("quarantine-*"))


@pytest.mark.parametrize(
    "payload",
    ['{"v":2}', '{"v":3,"type":"failure"}', '{"v":2,"type":"future"}', '{"v":1,"type":"future"}'],
)
def test_unknown_future_event_contract_cannot_be_treated_as_corruption(project, payload):
    backup = project.store.backup()
    with sqlite3.connect(project.store.path) as db:
        db.execute("INSERT INTO events VALUES(2,?,?)", (payload, "future"))
    db.close()
    original = project.store.path.read_bytes()
    with pytest.raises(Error, match="Newer event"):
        project.store.recover(backup)
    assert project.store.path.read_bytes() == original
