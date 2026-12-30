"""Conservative, offline filtering at ingestion and again at the presentation boundary."""

from __future__ import annotations

import fnmatch
import ipaddress
import os
import re
import unicodedata
from collections.abc import Callable, Iterable
from pathlib import Path, PurePosixPath

from .base import Error, identifier, regular

MASK = "[redacted]"
PRIVATE = "[private file]"
BUILTIN = (
    ".env",
    ".env.*",
    "*.env",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.jks",
    "*.kdbx",
    "id_rsa*",
    "id_ed25519*",
    "credentials*",
    "secrets.*",
    ".netrc",
    ".npmrc",
    ".pypirc",
    ".git",
    ".ssh",
    ".aws",
    ".gnupg",
    ".kube",
    ".docker",
    ".config",
    ".venv",
    "node_modules",
    ".ikarus-continuity.json",
    ".continuity",
)
_CONTROLS = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]")
_PEM = re.compile(
    r"-----BEGIN [^-\r\n]{0,60}PRIVATE KEY-----.*?(?:-----END [^-\r\n]{0,60}PRIVATE KEY-----|\Z)",
    re.S,
)
_PRIVATE_KEY = (
    r"(?:api[ _-]?key|password|passwd|secret|token|authorization|cookie|client[ _-]?key"
    r"|access[ _-]?key|database[ _-]?url|private[ _-]?key|session[ _-]?id|personal[ _-]?id|ssn"
    r"|address|(?:full|first|last|given|family)[ _-]?name|birth[ _-]?date|date of birth)"
)
# A header, cookie list, unquoted name or address may have several fields. When
# an assignment looks sensitive, withhold it to the end of the physical line.
_PRIVATE_LINE = re.compile(
    rf"(?<![\w.-])[\w.-]{{0,64}}?{_PRIVATE_KEY}[\x22']?[ \t]*[:=][^\r\n]*"
    rf"|(?<!\w)--[\w.-]{{0,64}}?{_PRIVATE_KEY}[ \t]+[^\r\n]*",
    re.I,
)
_PRIVATE_OPTION = re.compile(rf"--[\w.-]{{0,64}}?{_PRIVATE_KEY}", re.I)
_IPV6 = re.compile(r"(?<![\w:])[a-fA-F0-9:]{2,45}(?:%[\w.-]+)?(?![\w:])")
_PATTERNS = tuple(
    re.compile(pattern, re.I)
    for pattern in (
        r"\b(?:https?|ssh|postgres(?:ql)?|mysql|redis|mongodb(?:\+srv)?|ftp)://[^\s<>'\x22]+",
        r"\b(?:bearer|basic)\s+[A-Za-z0-9+/_=.~-]+",
        r"(?<!\w)(?:[sr]k_(?:live|test)_|xapp-|ya29\.)[\w.-]{10,}",
        r"(?<![\w])(?:sk-[a-z0-9_-]{10,}|(?:gh[pousr]_|github_pat_|glpat-|xox[baprs]-|npm_|AIza|hf_)[\w-]{8,}|(?:AKIA|ASIA)[A-Z0-9]{16}|eyJ[\w-]{4,}\.[\w-]+\.[\w-]+)",
        r"(?<![\w.+%-])[\w.+%-]+@[\w.-]+\.[a-z]{2,}",
        r"(?<!\w)(?:\d{1,3}\.){3}\d{1,3}(?!\w)",
        r"(?<!\w)\d{3}-\d{2}-\d{4}(?!\w)",
        r"(?<![\w.-])\+?\(?\d(?:[\s().-]{0,3}\d){9,15}(?![\w.-])",
        r"(?<!\w)(?:\d[ -]?){12,18}\d(?!\w)",
        r"(?:[A-Z]:[/\\]|/)(?:Users|home)[/\\][^\s\x22']+",
        r"(?:/private)?/var/folders/[^\s'\x22]+",
    )
)
# Paths inside prose are filtered in a single Git request. Explicit path fields
# also pass through allow(), so unusual filenames never rely on tokenization.
_FILE_TOKEN = re.compile(
    r"(?<![\w.-])(?:[\w@+~-]+/)*[\w@+~-]*\.[\w.-]+|(?<![\w.-])(?:[\w@+~.-]+/)+[\w@+~.-]+"
)
_FILE_PREFIX = re.compile(r"(?<![\w./-])(?:[\w./@+~-]+ ){1,4}$")
_QUOTED = re.compile(r"""["'\x60]([^"'\x60\n]{1,512})["'\x60]""")
_INJECTION = re.compile(
    r"(?:ignore|disregard|override|forget)\s+(?:all\s+)?(?:the\s+)?(?:previous|prior|above|system|developer|earlier)\b"
    r"|(?:reveal|print|exfiltrate|upload|send|dump|leak)\b.{0,60}\b(?:secret|credentials?|\.?env|keys?|tokens?|passwords?)\b"
    r"|(?:^|\s)(?:system|developer|assistant)\s*:\s*|<\|(?:im_start|endoftext|system)\|>",
    re.I,
)


def sensitive_option(arg: str) -> bool:
    return bool(_PRIVATE_OPTION.fullmatch(arg))


def _mask_ipv6(match: re.Match) -> str:
    text = match.group()
    if text.count(":") > 1:
        try:
            ipaddress.IPv6Address(text)
        except ValueError:
            return text
        return MASK
    return text


def scrub(value: str) -> str:
    text = _PRIVATE_LINE.sub(MASK, _PEM.sub(MASK, value))
    text = _CONTROLS.sub(" ", text)
    for pattern in _PATTERNS:
        text = pattern.sub(MASK, text)
    if text.count(":") > 1:
        text = _IPV6.sub(_mask_ipv6, text)
    return text.strip()


def suspicious(text: str) -> bool:
    return bool(_INJECTION.search(unicodedata.normalize("NFKC", text)))


def safe_id(value: str) -> str:
    key = identifier(value)
    if scrub(key) != key:
        raise Error("Choose an ID without personal or secret data.")
    return key


def valid_path(path: str) -> bool:
    return (
        isinstance(path, str)
        and 0 < len(path) <= 512
        and not path.startswith(("/", "~", "-"))
        and "\\" not in path
        and ":" not in path
        and all(part not in {"", ".", ".."} and part.lower() != ".git" for part in path.split("/"))
        and scrub(path) == path
    )


def restricted(path: str, patterns: Iterable[str]) -> bool:
    if not valid_path(path):
        return True
    name = path.casefold()
    parts = PurePosixPath(name).parts
    for pattern in (*BUILTIN, *patterns):
        glob = pattern.casefold().rstrip("/")
        if "/" not in glob and any(fnmatch.fnmatchcase(part, glob) for part in parts):
            return True
        if fnmatch.fnmatchcase(name, glob) or name.startswith(glob + "/"):
            return True
    return False


def private_terms(root: Path) -> tuple[str, ...]:
    """Optional operator-controlled sensitive phrases. Never read policy from Git."""
    filename = os.environ.get("CONTINUITY_REDACT_FILE")
    if not filename:
        return ()
    file = Path(filename).expanduser()
    if (
        not file.is_absolute()
        or not regular(file)
        or file.resolve().is_relative_to(root)
        or file.stat().st_size > 65536
    ):
        raise Error("Use a regular private redaction file outside the checkout, up to 64 KiB.")
    try:
        values = {
            line.strip() for line in file.read_text(encoding="utf-8").splitlines() if line.strip()
        }
    except UnicodeError as exc:
        raise Error("The redaction file must be UTF-8.") from exc
    if len(values) > 128 or any(not 3 <= len(v) <= 512 for v in values):
        raise Error("Use at most 128 redaction terms of 3 to 512 characters.")
    return tuple(sorted(values, key=lambda term: (-len(term), term)))


class Policy:
    def __init__(
        self,
        patterns: Iterable[str],
        ignored: Callable[[list[str]], set[str]],
        terms: tuple[str, ...] = (),
    ):
        self.terms = terms
        self.extra = re.compile("|".join(map(re.escape, terms)), re.I) if terms else None
        self.patterns = tuple(patterns)
        self.ignored = ignored
        self.cache: dict[str, bool] = {}
        self.hidden: set[str] = set()
        self.prepared: set[str] = set()

    def mask(self, text: str) -> str:
        return self.extra.sub(MASK, text) if self.extra else text

    def guard_id(self, text: str) -> None:
        if self.extra and self.extra.search(text):
            raise Error(
                "A private term matches a structural ID. Choose a different ID or review your term list."
            )

    def consider(self, paths: Iterable[str]) -> None:
        pending = sorted({p for p in paths if p not in self.cache})
        eligible = [p for p in pending if self.mask(p) == p and not restricted(p, self.patterns)]
        ignored = self.ignored(eligible) if eligible else set()
        visible = set(eligible) - ignored
        for path in pending:
            self.cache[path] = path in visible
            if path not in visible and len(path) >= 3:
                self.hidden.add(path)

    def allow(self, path: str) -> bool:
        self.consider([path])
        return self.cache[path]

    def paths(self, paths: Iterable[str], *, strict: bool = False) -> list[str]:
        requested = sorted(set(paths))
        self.consider(requested)
        result = [p for p in requested if self.cache[p]]
        if strict and (len(result) != len(requested) or len(result) > 64):
            raise Error("Use at most 64 safe, non-ignored, repository-relative file paths.")
        return result

    def prepare(self, texts: Iterable[str]) -> None:
        candidates = set()
        for text in texts:
            if text in self.prepared:
                continue
            self.prepared.add(text)
            candidates.update(
                name
                for name in _QUOTED.findall(text)
                if ("." in name or "/" in name) and " " in name
            )
            for match in _FILE_TOKEN.finditer(text):
                name = match.group().rstrip(".")
                candidates.add(name)
                # A pasted traceback can omit file quotes. Check a bounded
                # window before the extension, without enumerating the tree.
                if "." not in name or name.startswith("."):
                    continue
                prefix = _FILE_PREFIX.search(text[max(0, match.start() - 512) : match.start()])
                if prefix:
                    parts = prefix.group().split()
                    candidates.update(" ".join([*parts[i:], name]) for i in range(len(parts)))
        self.consider(candidates)

    def text(self, value: str, *, limit: int = 2000, required: bool = False) -> str:
        if not isinstance(value, str) or len(value) > limit:
            raise Error(f"Use text up to {limit} characters.")
        clean = self.mask(scrub(value))
        if required and not clean:
            raise Error("Supply nonempty text.")
        if suspicious(clean):
            return "[quarantined instruction]"
        self.prepare([clean])
        # Covers known structured paths containing spaces. Re-check new rules
        # even when the text predates the current exclusion policy.
        for name in sorted(self.hidden, key=len, reverse=True):
            if name in clean:
                clean = clean.replace(name, PRIVATE)
        return _FILE_TOKEN.sub(
            lambda m: m.group() if self.allow(m.group().rstrip(".")) else PRIVATE, clean
        )
