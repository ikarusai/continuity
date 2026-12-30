"""Check every artifact, install the wheel, and exercise the zipapp offline."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path, PurePosixPath


def run(args, *, env, cwd, code=0):
    result = subprocess.run(args, env=env, cwd=cwd, capture_output=True, timeout=60, text=True)
    if result.returncode != code:
        raise SystemExit(f"Unexpected exit {result.returncode} for {args[1:3]} {result.stderr}")
    return result.stdout


def smoke(command: list[str], root: Path, env: dict[str, str]) -> None:
    def execute(*args, code=0):
        return run([*command, *args], env=env, cwd=root, code=code)

    print(execute("--version").strip())
    execute("demo", "start", "gatehouse", "--yes")
    execute("--repo", "gatehouse", "status", "--strict", code=1)
    resumed = execute("demo", "resume", "gatehouse")
    if "failed (exit 1)" not in resumed or "900 seconds" not in resumed:
        raise SystemExit("Missing failure or developer requirement.")
    execute("--repo", "gatehouse", "dashboard", "-o", "dashboard.html")
    execute("demo", "finish", "gatehouse", "--yes")
    status = json.loads(execute("--repo", "gatehouse", "status", "--strict", "--json"))
    if status["tasks"]["verified"] != 2 or status["tasks"]["pending"] != 1:
        raise SystemExit("Demo did not resume correctly.")
    execute("--repo", "gatehouse", "doctor")


def rebuild(source: Path, wheel: Path, tmp: Path, env: dict[str, str]) -> None:
    """Rebuild the wheel from the trusted sdist, with no Git directory or source checkout."""
    stage = tmp / "from-source"
    stage.mkdir()
    base = source.name.removesuffix(".tar.gz")
    total = 0
    with tarfile.open(source, "r:gz") as archive:
        for member in archive:
            name = PurePosixPath(member.name)
            if (
                name.is_absolute()
                or not name.parts
                or name.parts[0] != base
                or ".." in name.parts
                or "\\" in member.name
                or ":" in member.name
                or not (member.isfile() or member.isdir())
            ):
                raise SystemExit("Unexpected source member.")
            if member.isdir():
                continue
            total += member.size
            if total > 64 << 20:
                raise SystemExit("Unexpectedly large source archive.")
            target = stage.joinpath(*name.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(archive.extractfile(member).read())
    env = {
        **env,
        "SOURCE_DATE_EPOCH": "1704067200",
        "PYTHONHASHSEED": "0",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    run(
        [sys.executable, "-m", "hatchling", "build", "-t", "wheel", "-d", str(stage)],
        cwd=stage / base,
        env=env,
    )
    if (stage / wheel.name).read_bytes() != wheel.read_bytes():
        raise SystemExit("Rebuilt wheel differs from the supplied wheel.")


def verify(directory: Path):
    if any(f.is_symlink() or not f.is_file() for f in directory.iterdir()):
        raise SystemExit("Expected only regular files in the candidate directory.")
    manifest = (directory / "SHA256SUMS").read_text().splitlines()
    found = {
        file.name: hashlib.sha256(file.read_bytes()).hexdigest()
        for file in directory.iterdir()
        if file.name != "SHA256SUMS"
    }
    if len(manifest) != 5 or sorted(manifest) != sorted(
        f"{sha}  {name}" for name, sha in found.items()
    ):
        raise SystemExit("Wrong files or checksum mismatch.")
    (wheel,) = directory.glob("*.whl")
    (source,) = directory.glob("*.tar.gz")
    (zipapp,) = directory.glob("*.pyz")
    (demo,) = directory.glob("*.zip")
    with zipfile.ZipFile(demo) as bundle:
        if bundle.read(zipapp.name) != zipapp.read_bytes():
            raise SystemExit("Demo zipapp differs.")
        expected = {zipapp.name, "before.json", "after.json", "README.md", "LICENSE", "NOTICE"}
        if set(bundle.namelist()) != expected or len(bundle.namelist()) != len(expected):
            raise SystemExit("Unexpected demo contents.")
        for name in ("before.json", "after.json"):
            if json.loads(bundle.read(name))["schema"] != "continuity.handoff/v1":
                raise SystemExit("Unexpected demo handoff.")
    with tempfile.TemporaryDirectory(prefix="verified-install-") as stage:
        tmp = Path(stage).resolve()
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("GIT_", "PYTHON", "CONTINUITY_", "VIRTUAL_ENV"))
        }
        env.update(CONTINUITY_HOME=str(tmp / "state"), UV_OFFLINE="1", PIP_NO_INDEX="1")
        rebuild(source, wheel, tmp, env)
        run(["uv", "venv", "--python", sys.executable, str(tmp / "env")], env=env, cwd=tmp)
        binary = tmp / "env" / ("Scripts" if os.name == "nt" else "bin")
        run(
            [
                "uv",
                "pip",
                "install",
                "--no-deps",
                "--python",
                str(binary / ("python.exe" if os.name == "nt" else "python")),
                str(wheel),
            ],
            env=env,
            cwd=tmp,
        )
        for name, command in [
            ("wheel", [str(binary / ("continuity.exe" if os.name == "nt" else "continuity"))]),
            ("zipapp", [sys.executable, "-I", "-S", str(zipapp)]),
        ]:
            folder = tmp / name
            folder.mkdir()
            smoke(command, folder, env)
        print(
            "Verified checksums, source rebuild, wheel, zipapp, demo, dashboards, failure and recovery."
        )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("directory", type=Path, nargs="?", default=Path("dist"))
    verify(ap.parse_args().directory.resolve())
