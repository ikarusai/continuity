"""Read Git metadata without invoking hooks, diff helpers or content filters."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import TypeVar

from .base import Error, Json, canonical, digest
from .privacy import Policy, scrub, valid_path

OID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
MAX_FILES = 4096
MAX_FILE = 32 << 20
MAX_TOTAL = 128 << 20
PATH_BATCH = 512
REVISION_BATCH = 96
PATH_BYTES = 16 << 10
_PathEntry = TypeVar("_PathEntry", str, tuple[str, str])


def _path_batches(entries: list[_PathEntry], limit: int = PATH_BATCH) -> Iterator[list[_PathEntry]]:
    """Bound both argument size and work per invocation for paths or (commit, path) pairs."""
    start = used = 0
    for i, entry in enumerate(entries):
        path = entry if isinstance(entry, str) else entry[1]
        # Budget for separators, surrounding quotes and escaped quotes. Validated
        # relative paths use forward slashes and have at most 512 characters.
        size = len(path.encode("utf-8")) + 3 + path.count('"')
        if i > start and (i - start >= limit or used + size > PATH_BYTES):
            yield entries[start:i]
            start, used = i, 0
        used += size
    if start < len(entries):
        yield entries[start:]


def _matching_paths(name: str, watched: set[str]) -> Iterator[str]:
    """A change to a leaf also affects each watched parent directory."""
    while name:
        if name in watched:
            yield name
        name = name.rpartition("/")[0]


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise Error("Git returned a non-UTF-8 path. Rename it or exclude it in Git.") from exc


def _id(path: Path) -> str:
    return digest(os.path.normcase(str(path.resolve())))[:16]


def _git_path(path: Path) -> str:
    executable = shutil.which("git")
    if not executable or not os.path.isabs(executable):
        raise Error("Install Git and put its absolute bin directory on PATH.")
    # Check before the very first rev-parse. A checkout-supplied git on PATH
    # must not be allowed to attest to its own location.
    root = next((parent for parent in (path, *path.parents) if (parent / ".git").exists()), path)
    program = Path(executable)
    if (
        program.suffix.lower() in {".cmd", ".bat"}
        or program.is_relative_to(root)
        or program.resolve().is_relative_to(root)
    ):
        raise Error("Use Git from outside the checkout.")
    return executable


class Git:
    def __init__(self, path: Path | str):
        self.root = Path(path).expanduser().resolve(strict=True)
        self.program = _git_path(self.root)
        self.options = [
            "--no-pager",
            "--no-optional-locks",
            "--no-replace-objects",
            "-c",
            "core.fsmonitor=false",
            "-c",
            "core.hooksPath=" + os.devnull,
            "-c",
            "core.untrackedCache=false",
            "-c",
            "status.renames=false",
            "-c",
            "submodule.recurse=false",
            "-c",
            "diff.ignoreSubmodules=all",
            "-c",
            "core.quotePath=false",
            "-c",
            "color.ui=false",
        ]
        self.root = Path(self.line("rev-parse", "--show-toplevel")).resolve(strict=True)
        common = Path(self.line("rev-parse", "--path-format=absolute", "--git-common-dir")).resolve(
            strict=True
        )
        info = common.stat()
        self.project = digest(f"{_id(common)}-{info.st_dev}-{info.st_ino}")[:32]
        self.worktree = _id(self.root)
        if Path(self.program).resolve().is_relative_to(self.root):
            raise Error("Use Git from outside the checkout.")

    def git(
        self, *args: str, data: bytes = b"", ok=(0,), options=()
    ) -> subprocess.CompletedProcess:
        env = {key: val for key, val in os.environ.items() if not key.upper().startswith("GIT_")}
        env.update(
            GIT_TERMINAL_PROMPT="0",
            GIT_NO_LAZY_FETCH="1",
            GIT_ALLOW_PROTOCOL="",
            GIT_OPTIONAL_LOCKS="0",
            LC_ALL="C",
        )
        argv = [self.program, *self.options, *options, "-C", str(self.root), *args]
        try:
            result = subprocess.run(argv, input=data, capture_output=True, env=env, timeout=30)
        except subprocess.TimeoutExpired as exc:
            raise Error("Git timed out. Inspect the checkout and retry.") from exc
        if result.returncode not in ok:
            raise Error(
                f"Git {args[0]} failed. Use a readable, trusted working tree with Git 2.36+."
            )
        return result

    def line(self, *args: str, ok=(0,)) -> str:
        return _decode(self.git(*args, ok=ok).stdout).removesuffix("\n")

    def _disable_filters(self) -> list[str]:
        raw = self.git(
            "config",
            "-z",
            "--name-only",
            "--get-regexp",
            r"^filter\..*\.(clean|process|smudge|required)$",
            ok=(0, 1),
        ).stdout
        overrides = []
        for key in _decode(raw).split("\0"):
            if not key:
                continue
            if not re.fullmatch(r"filter\.[\w.+-]+\.(?:clean|process|smudge|required)", key):
                raise Error("Unrecognized Git content filter. Review local configuration.")
            overrides.extend(["-c", key + ("=false" if key.endswith(".required") else "=")])
        return overrides

    def ref(self) -> tuple[str | None, str]:
        head = self.line("rev-parse", "--verify", "--quiet", "HEAD^{commit}", ok=(0, 1))
        branch = self.line("symbolic-ref", "--quiet", "--short", "HEAD", ok=(0, 1))
        return head or None, scrub(branch) if branch else "(detached)"

    def ancestry(self, older: str | None, newer: str | None) -> str:
        if older == newer:
            return "same"
        if not older or not newer or not OID.fullmatch(older) or not OID.fullmatch(newer):
            return "unknown"
        for start, end, relation in ((older, newer, "behind"), (newer, older, "ahead")):
            code = self.git("merge-base", "--is-ancestor", start, end, ok=(0, 1, 128)).returncode
            if code == 0:
                return relation
            if code == 128:
                return "unknown"
        return "diverged"

    def registered_trees(self) -> dict[str, tuple[Path, str | None]]:
        raw = self.git("worktree", "list", "--porcelain", "-z").stdout
        result = {}
        for entry in _decode(raw).split("\0\0"):
            items = dict(part.partition(" ")[::2] for part in entry.split("\0") if part)
            if "worktree" in items and "HEAD" in items and "prunable" not in items:
                head = items["HEAD"]
                path = Path(items["worktree"])
                result[_id(path)] = (path, head if head.strip("0") else None)
        return result

    def worktrees(self) -> dict[str, str | None]:
        return {key: row[1] for key, row in self.registered_trees().items()}

    def overlapping(self, owner: Path, policy: Policy, local_paths: set[str]) -> list[str]:
        """Only inspect linked trees that explicitly opened a session."""
        other = Git(owner)
        if other.project != self.project:
            raise Error("Linked checkout identity changed. Review Git worktrees.")
        other_policy = Policy(policy.patterns, other.ignored, policy.terms)
        return other_policy.paths(local_paths.intersection(other._status()))

    def ignored(self, paths: list[str]) -> set[str]:
        if not paths:
            return set()
        # check-ignore rejects --literal-pathspecs. Only validated relative names
        # without ':' are supplied over its NUL-delimited standard input.
        if not all(valid_path(p) for p in paths):
            raise Error("Invalid path in ignore check.")
        result = self.git(
            "check-ignore",
            "--no-index",
            "-z",
            "--stdin",
            data=("\0".join(paths) + "\0").encode(),
            ok=(0, 1),
        )
        return set(_decode(result.stdout).split("\0")) - {""}

    def _status(self) -> dict[str, str]:
        raw = self.git(
            "status",
            "--porcelain=v1",
            "-z",
            "--untracked-files=all",
            "--no-renames",
            "--ignore-submodules=all",
            options=self._disable_filters(),
        ).stdout
        entries = _decode(raw).split("\0")
        if len(entries) - 1 > MAX_FILES:
            raise Error(
                f"Over {MAX_FILES} changed files. Ignore generated files or checkpoint a smaller change."
            )
        return {row[3:]: row[:2] for row in entries if row}

    def index(self, paths: list[str]) -> dict[str, list[str]]:
        entries: dict[str, list[str]] = {}
        for batch in _path_batches(paths):
            raw = self.git(
                "ls-files",
                "--stage",
                "-z",
                "--",
                *batch,
                options=("--literal-pathspecs",),
            ).stdout
            for row in _decode(raw).split("\0"):
                if row:
                    value, path = row.split("\t", 1)
                    entries.setdefault(path, []).append(value)
        return entries

    def fingerprint(self, path: str, remaining: int) -> tuple[str, int]:
        file = self.root / path
        try:
            if file.resolve(strict=True) != file:
                raise Error("Linked changed file. Exclude or remove links before verification.")
            before = file.lstat()
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
                raise Error("A changed file is not a single-link regular file. Exclude it first.")
            if before.st_size > min(MAX_FILE, remaining):
                raise Error("Changed files exceed the 32 MiB per-file or 128 MiB total limit.")
            fd = os.open(
                file, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
            )
            with os.fdopen(fd, "rb") as stream:
                if not os.path.samestat(before, os.fstat(fd)):
                    raise Error("A file was replaced while reading. Retry.")
                result = hashlib.file_digest(stream, "sha256").hexdigest()
            after = file.lstat()
            if not os.path.samestat(before, after) or (
                before.st_size,
                before.st_mtime_ns,
                before.st_ctime_ns,
            ) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                raise Error("A file changed during capture. Retry.")
            mode = "x" if after.st_mode & stat.S_IXUSR else "-"
            return mode + result, after.st_size
        except FileNotFoundError:
            if file.is_symlink():
                raise Error("Dangling symlink in changed files. Exclude it first.") from None
            return "deleted", 0

    def snapshot(self, policy: Policy, *, restricted_parents: set[str] | None = None) -> Json:
        head, branch = self.ref()
        changes = self._status()
        paths = policy.paths(changes)
        index = self.index(paths)
        files = []
        remaining = MAX_TOTAL
        for path in paths:
            fingerprint, size = self.fingerprint(path, remaining)
            remaining -= size
            files.append(
                {
                    "path": path,
                    "status": changes[path],
                    "fingerprint": fingerprint,
                    "index": digest(canonical(index.get(path, []))),
                }
            )
        if self.ref() != (head, branch):
            raise Error("HEAD moved during capture. Retry.")
        incomplete = False
        for name in changes.keys() - set(paths):
            if changes[name] == "??":
                continue
            incomplete = True
            if restricted_parents is None:
                break
            # Invalidate observations of containing directories without adding
            # any restricted names to the snapshot or its persistent digest.
            while parent := name.rpartition("/")[0]:
                restricted_parents.add(parent)
                name = parent
        scope = {"head": head, "branch": branch, "files": files, "restricted_tracked": incomplete}
        return {**scope, "stamp": digest(canonical(scope))}

    def changed_anchors(
        self, anchors: dict[str, list[str]], head: str | None
    ) -> dict[str, set[str]]:
        """Check a history of commit/path anchors without one process per revision."""
        if len(anchors) < 2 or not head or not OID.fullmatch(head):
            return {c: self.changed_paths_since(c, paths, head) for c, paths in anchors.items()}

        # A positive hit proves reachability. A miss might just be beyond the
        # bounded walk, so use the usual ancestry check for every such commit.
        walk = self.git("rev-list", "--max-count=2048", head, "--", ok=(0, 128))
        recent = set(_decode(walk.stdout).splitlines()) if walk.returncode == 0 else set()
        changed: dict[str, set[str]] = {}
        pending = []
        for commit, paths in anchors.items():
            if commit in recent and OID.fullmatch(commit) and commit != head:
                changed[commit] = set()
                pending.extend((commit, path) for path in paths)
            else:
                changed[commit] = self.changed_paths_since(commit, paths, head)
        # Each revision is compared against the union of the batch's paths.
        # Limit that cross-product more tightly than a single-tree comparison.
        for group in _path_batches(pending, REVISION_BATCH):
            batch: dict[str, list[str]] = {}
            for commit, path in group:
                batch.setdefault(commit, []).append(path)
            for commit, paths in self._compare_batch(batch, head).items():
                changed[commit].update(paths)
        return changed

    def _compare_batch(self, batch: dict[str, list[str]], head: str) -> dict[str, set[str]]:
        # Git treats the second commit on each line as the first one's parent.
        # Only the set of changed names matters, so put the unique ID first.
        raw = self.git(
            "diff-tree",
            "--stdin",
            "--always",
            "--no-abbrev-commit",
            "--no-ext-diff",
            "--no-textconv",
            "--no-renames",
            "--name-status",
            "-z",
            "-r",
            "--",
            *sorted({p for paths in batch.values() for p in paths}),
            data="".join(f"{commit} {head}\n" for commit in batch).encode(),
            options=("--literal-pathspecs",),
        ).stdout
        # --always includes unchanged commits. With renames off each status
        # consumes exactly one NUL-delimited name, even if it looks like an ID.
        fields = iter(_decode(raw).removesuffix("\0").split("\0"))
        changed: dict[str, set[str]] = {}
        watched = {key: set(paths) for key, paths in batch.items()}
        current = None
        for field in fields:
            if field in batch and field not in changed:
                current = field
                changed[current] = set()
            elif current and field in {"A", "D", "M", "T"} and (name := next(fields, None)):
                changed[current].update(_matching_paths(name, watched[current]))
            else:
                break
        else:
            if changed.keys() == batch.keys() and raw.endswith(b"\0"):
                return changed
        # Unrecognized or incomplete output cannot attest to a clean anchor.
        return {c: self.changed_paths_since(c, paths, head) for c, paths in batch.items()}

    def changed_paths_since(self, commit: str, paths: list[str], head: str | None) -> set[str]:
        """Resolve ancestry once, then compare only the selected file and directory anchors."""
        if head == commit or not paths:
            return set()
        if self.ancestry(commit, head) not in {"same", "behind"}:
            return set(paths)
        changed: set[str] = set()
        for group in _path_batches(paths):
            watched = set(group)
            raw = self.git(
                "diff-tree",
                "--no-commit-id",
                "--no-ext-diff",
                "--no-textconv",
                "--no-renames",
                "--name-only",
                "-z",
                "-r",
                commit,
                head,
                "--",
                *group,
                options=("--literal-pathspecs",),
            ).stdout
            for name in _decode(raw).split("\0"):
                if name:
                    changed.update(_matching_paths(name, watched))
        return changed

    def changed_since(self, commit: str, paths: list[str], head: str | None) -> bool:
        return bool(self.changed_paths_since(commit, paths, head))
