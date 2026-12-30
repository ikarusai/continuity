"""Versioned, local event storage. Transactions never span an external check."""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import sqlite3
import stat
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

from .base import Error, Json, canonical, decode, digest, regular, sync_directory, timestamp

SCHEMA = 2
EVENT_TYPES = {
    1: frozenset(
        {
            "init",
            "migration",
            "recovery",
            "memory.add",
            "memory.review",
            "memory.relink",
            "task.update",
            "session.start",
            "session.end",
            "checkpoint",
            "failure",
            "settings",
            "policy.exclude",
            "check.config",
            "check.start",
            "check.finish",
        }
    ),
    2: frozenset(
        {
            "memory.add",
            "memory.anchor",
            "failure",
            "checkpoint",
            "experience.resolve",
            "experience.reopen",
        }
    ),
}
GENESIS = "0" * 64
REPLACE_GUARD = """CREATE TRIGGER IF NOT EXISTS immutable_replace BEFORE INSERT ON events
       WHEN EXISTS(SELECT 1 FROM events WHERE seq = NEW.seq)
       BEGIN SELECT RAISE(ABORT,'immutable event'); END"""
DDL = (
    "CREATE TABLE events (seq INTEGER PRIMARY KEY, entry TEXT NOT NULL, hash TEXT NOT NULL)",
    """CREATE TRIGGER immutable_update BEFORE UPDATE ON events
       BEGIN SELECT RAISE(ABORT,'immutable event'); END""",
    """CREATE TRIGGER immutable_delete BEFORE DELETE ON events
       BEGIN SELECT RAISE(ABORT,'immutable event'); END""",
    REPLACE_GUARD,
)
V2 = """CREATE TABLE checks (
    worktree TEXT NOT NULL, name TEXT NOT NULL, spec TEXT NOT NULL,
    PRIMARY KEY(worktree, name))"""


class _Incompatible(Error):
    """A different project or event contract must not be mistaken for local corruption."""


def state_home() -> Path:
    override = os.environ.get("CONTINUITY_HOME")
    if override:
        base = Path(override).expanduser()
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "Continuity"
    else:
        base = (
            Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
            / "ikarus-continuity"
        )
    if not base.is_absolute():
        raise Error("Continuity state needs an absolute directory outside the checkout.")
    return base


def _private(directory: Path) -> None:
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or (
        os.name != "nt" and (info.st_uid != os.getuid() or info.st_mode & 0o077)
    ):
        raise Error("State must be a private directory you own (mode 0700), without links.")


@contextlib.contextmanager
def _lock(path: Path) -> Iterator[None]:
    """Use a stable inode even when recovery replaces the database."""
    if path.is_symlink() or (path.exists() and not regular(path)):
        raise Error("Unsafe state lock.")
    fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        if os.name == "nt":
            import msvcrt

            if not os.fstat(fd).st_size:
                os.write(fd, b"\0")
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            limit = time.monotonic() + 15
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError as exc:
                    if time.monotonic() >= limit:
                        raise Error("State is busy. Retry shortly.") from exc
                    time.sleep(0.02)
        yield
    finally:
        os.close(fd)


def _connect(path: Path, *, create: bool = False) -> sqlite3.Connection:
    for suffix in ("", "-journal", "-shm", "-wal"):
        candidate = path.with_name(path.name + suffix)
        if candidate.is_symlink() or (candidate.exists() and not regular(candidate)):
            raise Error("Unsafe state file or journal.")
    if create:
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    if not regular(path):
        raise Error("No local state. Run continuity init or recover a local backup.")
    db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=15, isolation_level=None)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("PRAGMA secure_delete=ON")
        return db
    except BaseException:
        db.close()
        raise


def _version(db: sqlite3.Connection) -> int:
    return db.execute("PRAGMA user_version").fetchone()[0]


def _read(db: sqlite3.Connection, project: str) -> list[Json]:
    events: list[Json] = []
    prev = GENESIS
    for seq, text, checksum in db.execute("SELECT seq, entry, hash FROM events ORDER BY seq"):
        item = decode(text)
        if isinstance(item, dict) and type(item.get("v")) is int:
            allowed = EVENT_TYPES.get(item["v"])
            if (
                allowed is None
                or not isinstance(item.get("type"), str)
                or item["type"] not in allowed
            ):
                raise _Incompatible(
                    "Newer event version or type. Upgrade Continuity before recovering."
                )
        if (
            not isinstance(item, dict)
            or item.keys() != {"v", "seq", "time", "worktree", "type", "data", "prev"}
            or type(item["v"]) is not int
            or item["seq"] != seq
            or seq != len(events) + 1
            or not isinstance(item["data"], dict)
            or item["prev"] != prev
            or canonical(item) != text
            or digest(text) != checksum
        ):
            raise Error(f"Damaged event at position {seq}. Inspect local backups.")
        events.append({**item, "hash": checksum})
        prev = checksum
    if not events or events[0]["type"] != "init":
        raise Error("Missing initial event. Inspect local backups.")
    if events[0]["data"].get("project") != project:
        raise _Incompatible("This event history does not belong to the current Git repository.")
    return events


class Transaction:
    """An ordered view plus compare-and-append within a single SQLite transaction."""

    def __init__(self, db: sqlite3.Connection, worktree: str, events: list[Json]):
        self.db, self.worktree, self.events = db, worktree, events

    def append(self, kind: str, data: Json, *, version: int = 1) -> Json:
        if kind not in EVENT_TYPES.get(version, ()):
            raise Error("Unsupported event version or type.")
        item = {
            "v": version,
            "seq": len(self.events) + 1,
            "time": timestamp(),
            "worktree": self.worktree,
            "type": kind,
            "data": data,
            "prev": self.events[-1]["hash"] if self.events else GENESIS,
        }
        encoded = canonical(item)
        if len(encoded.encode()) > 8 * 1024 * 1024:
            raise Error("Event exceeds 8 MiB. Narrow the scope or ignore generated files.")
        checksum = digest(encoded)
        self.db.execute("INSERT INTO events VALUES(?,?,?)", (item["seq"], encoded, checksum))
        result = {**item, "hash": checksum}
        self.events.append(result)
        return result

    def checks(self) -> dict[str, Json]:
        return {
            name: decode(spec)
            for name, spec in self.db.execute(
                "SELECT name,spec FROM checks WHERE worktree=? ORDER BY name", (self.worktree,)
            )
        }

    def set_check(self, name: str, spec: Json | None) -> None:
        if spec is None:
            self.db.execute("DELETE FROM checks WHERE worktree=? AND name=?", (self.worktree, name))
        else:
            self.db.execute(
                "INSERT OR REPLACE INTO checks VALUES (?,?,?)",
                (self.worktree, name, canonical(spec)),
            )
        self.append(
            "check.config", {"name": name, "spec": digest(canonical(spec)) if spec else None}
        )


class Store:
    def __init__(self, project: str, worktree: str, root: Path):
        self.project, self.worktree = project, worktree
        self.base = state_home()
        self.directory = self.base / project
        if self.base.resolve().is_relative_to(root) or self.directory.resolve().is_relative_to(
            root
        ):
            raise Error("Set CONTINUITY_HOME to a private location outside the checkout.")
        self.path = self.directory / "state.sqlite3"

    @contextlib.contextmanager
    def locked(self, *, create: bool = False) -> Iterator[None]:
        if not create and not self.directory.is_dir():
            raise Error("No local state. Run continuity init.")
        _private(self.base)
        _private(self.directory)
        with _lock(self.directory / "operation.lock"):
            yield

    def init(self) -> bool:
        with self.locked(create=True):
            if self.path.exists():
                with contextlib.closing(_connect(self.path)) as db:
                    self._validate(db)
                return False
            # Publish only after the entire initial transaction has reached disk.
            tmp = self.directory / f".init-{uuid.uuid4().hex}"
            try:
                with contextlib.closing(_connect(tmp, create=True)) as db, db:
                    db.execute("BEGIN IMMEDIATE")
                    for sql in (*DDL, V2):
                        db.execute(sql)
                    db.execute(f"PRAGMA user_version={SCHEMA}")
                    Transaction(db, self.worktree, []).append("init", {"project": self.project})
                if self.path.is_symlink():
                    raise Error("Unsafe state location.")
                os.replace(tmp, self.path)
                sync_directory(self.directory)
            finally:
                tmp.unlink(missing_ok=True)
            return True

    def _validate(self, db: sqlite3.Connection, *, old_ok: bool = False) -> list[Json]:
        version = _version(db)
        if version != SCHEMA and not (old_ok and version == 1):
            if version == 1:
                raise Error("Local schema v1. Run continuity migrate --yes to back up and upgrade.")
            raise Error("Unsupported state version. Use a compatible version of Continuity.")
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise Error("SQLite integrity check failed. Inspect local backups.")
        return _read(db, self.project)

    @contextlib.contextmanager
    def transaction(self, expected: int | None = None) -> Iterator[Transaction]:
        with self.locked(), contextlib.closing(_connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if _version(db) != SCHEMA:
                self._validate(db)
            events = _read(db, self.project)
            if expected is not None and expected != len(events):
                raise Error(f"State changed at event {len(events)}. Refresh before writing.")
            yield Transaction(db, self.worktree, events)

    def inspect(self) -> list[Json]:
        with self.locked(), contextlib.closing(_connect(self.path)) as db:
            return self._validate(db)

    def _snapshot(self, source: sqlite3.Connection) -> str:
        key = uuid.uuid4().hex
        tmp = self.directory / f".tmp-{key}"
        try:
            with contextlib.closing(_connect(tmp, create=True)) as target:
                source.backup(target)
                if _version(target) == SCHEMA:
                    target.execute("DELETE FROM checks")
                    target.execute("VACUUM")
                self._validate(target, old_ok=True)
            os.replace(tmp, self.directory / f"backup-{key}.sqlite3")
            sync_directory(self.directory)
        finally:
            tmp.unlink(missing_ok=True)
        return key

    def backup(self) -> str:
        with self.locked(), contextlib.closing(_connect(self.path)) as db:
            self._validate(db)
            return self._snapshot(db)

    def backups(self) -> list[Json]:
        with self.locked():
            result = []
            for path in sorted(self.directory.glob("backup-*.sqlite3")):
                if regular(path) and re.fullmatch(r"backup-[a-f0-9]{32}\.sqlite3", path.name):
                    result.append({"id": path.stem[7:], "modified": path.stat().st_mtime})
            return sorted(result, key=lambda row: row["modified"], reverse=True)

    def migrate(self) -> str | None:
        with self.locked(), contextlib.closing(_connect(self.path)) as db:
            events = self._validate(db, old_ok=True)
            if _version(db) == SCHEMA:
                return None
            saved = self._snapshot(db)
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute(V2)
                db.execute(REPLACE_GUARD)
                db.execute(f"PRAGMA user_version={SCHEMA}")
                Transaction(db, self.worktree, events).append(
                    "migration", {"from": 1, "to": SCHEMA}
                )
            return saved

    def recover(self, key: str) -> int:
        """Recover from local data only. Quarantine damaged bytes and drop all approvals."""
        if not re.fullmatch("[a-f0-9]{32}", key):
            raise Error("Use a backup ID from continuity backup --list.")
        with self.locked():
            src = self.directory / f"backup-{key}.sqlite3"
            with contextlib.closing(_connect(src)) as backup:
                saved = self._validate(backup, old_ok=True)
            if self.path.is_symlink() or (self.path.exists() and not regular(self.path)):
                raise Error("Unsafe live database.")
            current = None
            live_version = None
            if self.path.exists():
                try:
                    with contextlib.closing(_connect(self.path)) as db:
                        live_version = _version(db)
                        current = self._validate(db, old_ok=True)
                except sqlite3.DatabaseError as exc:
                    if getattr(exc, "sqlite_errorcode", 0) not in (
                        sqlite3.SQLITE_CORRUPT,
                        sqlite3.SQLITE_NOTADB,
                    ):
                        raise
                except _Incompatible:
                    raise
                except Error:
                    if live_version not in (1, SCHEMA):
                        raise
                if current is not None and current[-1]["hash"] != saved[-1]["hash"]:
                    raise Error("Healthy history differs. Refusing to discard events.")
            # Construct a new database from validated data, never import SQL or approvals.
            tag = uuid.uuid4().hex
            tmp = self.directory / f".recover-{tag}"
            try:
                with contextlib.closing(_connect(tmp, create=True)) as db, db:
                    db.execute("BEGIN IMMEDIATE")
                    for sql in (*DDL, V2):
                        db.execute(sql)
                    db.execute(f"PRAGMA user_version={SCHEMA}")
                    for item in saved:
                        body = {k: v for k, v in item.items() if k != "hash"}
                        db.execute(
                            "INSERT INTO events VALUES (?,?,?)",
                            (item["seq"], canonical(body), item["hash"]),
                        )
                    Transaction(db, self.worktree, saved.copy()).append(
                        "recovery", {"through": len(saved)}
                    )
                if self.path.exists():
                    dest = self.directory / f"quarantine-{tag}"
                    fd = os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                    with os.fdopen(fd, "wb") as out, self.path.open("rb") as original:
                        shutil.copyfileobj(original, out)
                        out.flush()
                        os.fsync(out.fileno())
                for suffix in ("-journal", "-shm", "-wal"):
                    sidecar = self.directory / (self.path.name + suffix)
                    if sidecar.exists() or sidecar.is_symlink():
                        if not regular(sidecar):
                            raise Error("Unsafe database sidecar.")
                        os.replace(sidecar, self.directory / f"quarantine-{tag}{suffix}")
                os.replace(tmp, self.path)
                sync_directory(self.directory)
            finally:
                tmp.unlink(missing_ok=True)
            return len(saved)
