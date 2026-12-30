"""Explicit local check registration and bounded, shell-free execution."""

from __future__ import annotations

import contextlib
import hashlib
import os
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

from .base import Error, Json, canonical, digest
from .privacy import Policy, scrub, sensitive_option

# Keep inherited credentials, agent configuration, and language startup hooks
# out of the default child environment. This is hygiene, not a sandbox.
_ENV = {
    "PATH",
    "HOME",
    "USERPROFILE",
    "SYSTEMROOT",
    "WINDIR",
    "TEMP",
    "TMP",
    "TMPDIR",
    "LANG",
    "LC_ALL",
    "LOCALAPPDATA",
    "APPDATA",
    "PATHEXT",
    "COMSPEC",
    "VIRTUAL_ENV",
}


def environment() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k.upper() in _ENV}
    env.update(CI="1", PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1", GIT_TERMINAL_PROMPT="0")
    return env


def _binary(path: str) -> str:
    file = Path(path)
    if (
        not file.is_absolute()
        or not file.is_file()
        or not os.access(file, os.X_OK)
        or file.suffix.lower() in {".cmd", ".bat"}
    ):
        raise Error("Use a regular executable. Windows command scripts are not accepted.")
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _identity(path: str) -> list[int]:
    info = Path(path).stat()
    return [
        info.st_dev,
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
        info.st_mode,
    ]


def configuration(argv: list[str], timeout: int, capture: bool, root: Path) -> Json:
    if (
        not argv
        or not argv[0]
        or len(argv) > 128
        or any(len(arg) > 4096 or "\0" in arg for arg in argv)
    ):
        raise Error("Provide executable and arguments after -- (up to 128 arguments).")
    if not 1 <= timeout <= 3600:
        raise Error("Choose a timeout from 1 to 3600 seconds.")
    if any(scrub(arg) != arg or sensitive_option(arg) for arg in argv[1:]):
        raise Error(
            "Remove credentials, personal data and control characters from check arguments."
        )
    program = shutil.which(argv[0])
    if not program:
        raise Error("Check executable was not found. Use a trusted absolute path.")
    program = os.path.abspath(program)
    if Path(program).resolve().is_relative_to(root) and not Path(argv[0]).is_absolute():
        raise Error("Explicitly name a checkout executable with its absolute path.")
    identity = _identity(program)
    fingerprint = _binary(program)
    if identity != _identity(program):
        raise Error("Check executable changed while registering. Review it and retry.")
    return {
        "argv": [program, *argv[1:]],
        "binary": fingerprint,
        "identity": identity,
        "timeout": timeout,
        "capture": capture,
    }


def validate(spec: Json, checksum: str | None, *, observation: bool = False) -> None:
    if checksum != digest(canonical(spec)) or not spec["argv"]:
        raise Error("Check configuration changed. Register the reviewed command again.")
    # Views can use metadata for unchanged executables. Authorization and
    # doctor always re-read the binary, even if the metadata is identical.
    if observation and _identity(spec["argv"][0]) == spec.get("identity"):
        return
    if _binary(spec["argv"][0]) != spec["binary"]:
        raise Error("Check executable changed. Register it again after review.")


class _Capture:
    def __init__(self) -> None:
        self.fingerprint = hashlib.sha256()
        self.size = 0
        self.prefix = bytearray()

    def read(self, stream) -> None:
        with stream:
            for chunk in iter(lambda: stream.read(65536), b""):
                self.fingerprint.update(chunk)
                self.size += len(chunk)
                if len(self.prefix) < 4096:
                    self.prefix.extend(chunk[: 4096 - len(self.prefix)])


def _terminate(proc: subprocess.Popen) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        if os.name == "nt":
            proc.kill()
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    proc.wait(timeout=5)


def execute(name: str, spec: Json, root: Path, policy: Policy) -> Json:
    started = time.monotonic()
    capture = _Capture()
    timeout = spec["timeout"]
    try:
        proc = subprocess.Popen(
            spec["argv"],
            cwd=root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=environment(),
            shell=False,
            start_new_session=os.name != "nt",
        )
    except OSError:
        return {
            "name": name,
            "exit": None,
            "outcome": "error",
            "elapsed_ms": 0,
            "output_hash": None,
            "bytes": 0,
            "excerpt": "Could not start check.",
            "truncated": False,
        }
    reader = threading.Thread(target=capture.read, args=(proc.stdout,), daemon=True)
    reader.start()
    try:
        proc.wait(timeout=timeout)
        reader.join(timeout=max(0.1, min(2, timeout - (time.monotonic() - started))))
        if reader.is_alive():
            _terminate(proc)
            outcome = "timeout"
        else:
            outcome = "passed" if proc.returncode == 0 else "failed"
    except subprocess.TimeoutExpired:
        _terminate(proc)
        outcome = "timeout"
    except BaseException:
        _terminate(proc)
        raise
    finally:
        reader.join(timeout=2)
    incomplete = reader.is_alive()
    excerpt = ""
    if spec["capture"] and not incomplete and capture.size <= 4096:
        output = capture.prefix.decode(errors="replace")
        for prefix in {str(root), root.as_posix()}:
            output = (
                output.replace(prefix + os.sep, "").replace(prefix + "/", "").replace(prefix, ".")
            )
        # Prefer the actionable failure message to the runner's framing and traceback.
        useful = [
            line.strip()
            for line in output.splitlines()
            if line.lstrip().startswith(("AssertionError", "FAILED ", "FAIL:", "ERROR:", "E   "))
        ]
        summary = " ".join(useful) if useful else output
        excerpt = policy.text(summary[:4096], limit=4096)[:600]
    return {
        "name": name,
        "exit": proc.returncode,
        "outcome": outcome,
        "elapsed_ms": round((time.monotonic() - started) * 1000),
        "output_hash": None if incomplete else capture.fingerprint.hexdigest(),
        "bytes": capture.size,
        "excerpt": excerpt,
        "truncated": incomplete or capture.size > 4096 or (spec["capture"] and capture.size > 600),
    }
