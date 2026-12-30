"""Build only from a clean, local commit. No network, tagging, pushing or publishing."""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EPOCH = "1704067200"
ALLOWED = {
    ".gitattributes",
    ".gitignore",
    ".github",
    ".prettierrc.json",
    "benchmark",
    "demo",
    "docs",
    "qa",
    "schemas",
    "scripts",
    "src",
    "tests",
    "pyproject.toml",
    "uv.lock",
    "LICENSE",
    "NOTICE",
    "README.md",
    "CHANGELOG.md",
    "SECURITY.md",
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
}
DENIED = {".git", ".env", ".venv", "node_modules", "__pycache__", ".out", ".DS_Store"}


def git(*args):
    return subprocess.run(
        [
            "git",
            "--no-pager",
            "-c",
            "core.fsmonitor=false",
            "-c",
            "core.hooksPath=" + os.devnull,
            *args,
        ],
        cwd=ROOT,
        capture_output=True,
        check=True,
    ).stdout


def tree(folder: Path) -> set[str]:
    if not (ROOT / ".git").exists() or git("status", "--porcelain=v1", "--untracked-files=all"):
        raise SystemExit("Build from a clean Git checkout, including committed docs and fixtures.")
    archive = git("archive", "--format=tar", "HEAD")
    inventory = set()
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for member in tar:
            name = Path(member.name)
            if member.isdir():
                continue
            if (
                not member.isfile()
                or name.is_absolute()
                or name.parts[0] not in ALLOWED
                or DENIED.intersection(name.parts)
                or ".." in name.parts
                or name.suffix in {".sqlite3", ".db", ".pem", ".key", ".pyc", ".log"}
            ):
                raise SystemExit("Disallowed release input: " + member.name)
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(tar.extractfile(member).read())
            inventory.add(member.name)
    return inventory


def write_zip(path: Path, files: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, chunk in sorted(files.items()):
            meta = zipfile.ZipInfo(name, date_time=(2024, 1, 1, 0, 0, 0))
            meta.create_system = 3
            meta.external_attr = 0o100644 << 16
            archive.writestr(meta, chunk, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def assemble(folder: Path, out: Path, inventory: set[str]) -> None:
    cfg = tomllib.loads((folder / "pyproject.toml").read_text())
    version = cfg["project"]["version"]
    if cfg["project"]["dependencies"]:
        raise SystemExit("Review the offline bundle and license inventory for new dependencies.")
    proc_env = {
        **os.environ,
        "SOURCE_DATE_EPOCH": EPOCH,
        "PYTHONHASHSEED": "0",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    subprocess.run(
        [sys.executable, "-m", "hatchling", "build", "-d", str(out)],
        cwd=folder,
        env=proc_env,
        check=True,
    )
    (wheel,) = out.glob("*.whl")
    (source,) = out.glob("*.tar.gz")
    with tarfile.open(source) as tar:
        archived = {"/".join(Path(m.name).parts[1:]) for m in tar if m.isfile()}
        if archived != inventory | {"PKG-INFO"}:
            raise SystemExit(
                "Source archive differs from tracked inventory: "
                + str(archived.symmetric_difference(inventory | {"PKG-INFO"}))
            )
        for member in tar.getmembers():
            name = Path(*Path(member.name).parts[1:])
            if (
                member.isfile()
                and str(name) != "PKG-INFO"
                and tar.extractfile(member).read() != (folder / name).read_bytes()
            ):
                raise SystemExit("Changed source archive member: " + str(name))
    with zipfile.ZipFile(wheel) as archive:
        runtime = {n: archive.read(n) for n in archive.namelist() if n.startswith("continuity/")}
        for filename in ("LICENSE", "NOTICE"):
            (member,) = [
                n for n in archive.namelist() if n.endswith(".dist-info/licenses/" + filename)
            ]
            if archive.read(member) != (folder / filename).read_bytes():
                raise SystemExit("Mismatched license file: " + filename)
    expected = {
        f[4:]: (folder / f).read_bytes() for f in inventory if f.startswith("src/continuity/")
    }
    if runtime != expected:
        raise SystemExit("Wheel package differs from tracked source.")
    runtime.update({name: (folder / name).read_bytes() for name in ("LICENSE", "NOTICE")})
    runtime["__main__.py"] = b"from continuity.cli import main\nraise SystemExit(main())\n"
    app = out / f"continuity-{version}.pyz"
    write_zip(app, runtime)
    demo = {
        name: (folder / "demo" / name).read_bytes()
        for name in ("README.md", "before.json", "after.json")
    }
    demo[app.name] = app.read_bytes()
    demo["LICENSE"] = runtime["LICENSE"]
    demo["NOTICE"] = runtime["NOTICE"]
    write_zip(out / f"gatehouse-demo-{version}.zip", demo)
    shutil.copyfile(folder / "docs/media/resume.mp4", out / f"continuity-{version}-demo.mp4")
    hashes = "".join(
        hashlib.sha256(f.read_bytes()).hexdigest() + "  " + f.name + "\n"
        for f in sorted(out.iterdir())
    )
    (out / "SHA256SUMS").write_text(hashes, encoding="ascii", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=ROOT / "dist", help="new or empty output directory"
    )
    args = parser.parse_args()
    target = args.out.resolve()
    if args.out.is_symlink() or (
        target.exists() and (not target.is_dir() or any(target.iterdir()))
    ):
        raise SystemExit("Choose a new or empty output directory.")
    with tempfile.TemporaryDirectory(prefix="continuity-build-") as work:
        source = Path(work) / "source"
        inventory = tree(source)
        out = Path(work) / "artifacts"
        out.mkdir()
        assemble(source, out, inventory)
        target.mkdir(parents=True, exist_ok=True)
        for file in sorted(out.iterdir()):
            with (target / file.name).open("xb") as stream:
                stream.write(file.read_bytes())
        print((target / "SHA256SUMS").read_text(), end="")


if __name__ == "__main__":
    main()
