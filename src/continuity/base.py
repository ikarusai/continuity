"""Small primitives shared by the engine and its front ends."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

Json = dict[str, Any]


class Error(Exception):
    """An expected input, project or integrity error safe to show to the operator."""


def canonical(value: Any) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )


def decode(data: bytes | str) -> Any:
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise Error("Duplicate key in JSON input.")
        return obj

    def invalid(_):
        raise Error("Invalid JSON number.")

    try:
        value = json.loads(data, object_pairs_hook=unique, parse_constant=invalid)
        canonical(value).encode("utf-8")
        return value
    except (ValueError, RecursionError, TypeError) as exc:
        raise Error("Invalid JSON input.") from exc


def digest(data: bytes | str) -> str:
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def identifier(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch("[a-z0-9][a-z0-9._-]{0,63}", value):
        raise Error("Use a short lowercase ID with letters, numbers, dots, hyphens or underscores.")
    return value


def regular(path: Path) -> bool:
    try:
        st = path.lstat()
        return stat.S_ISREG(st.st_mode) and st.st_nlink == 1
    except FileNotFoundError:
        return False


def sync_directory(parent: Path) -> None:
    if os.name != "nt":
        fd = os.open(parent, os.O_DIRECTORY | os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def write_new(path: Path, data: bytes) -> None:
    """Create a private file atomically, refusing overwrite and symlinks even in a race."""
    path = path.expanduser()
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
        try:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            handle.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.link(tmp, path)
    except FileExistsError as exc:
        raise Error("Output already exists. Choose a new filename.") from exc
    finally:
        tmp.unlink(missing_ok=True)
    sync_directory(path.parent)
