"""Replay Gatehouse via real CLI processes and refresh or verify public example JSON."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="continuity-examples-") as tmp:
        folder = Path(tmp).resolve()
        env = dict(os.environ, CONTINUITY_HOME=str(folder / "private"))
        env.pop("CONTINUITY_REDACT_FILE", None)

        def run(*argv, expected=0):
            proc = subprocess.run(
                [sys.executable, *argv], cwd=folder, env=env, timeout=45, capture_output=True
            )
            if proc.returncode != expected:
                raise SystemExit(
                    f"Unexpected status {proc.returncode} from fixture command {argv[:3]}"
                )
            return proc.stdout

        def cli(*argv):
            return run("-m", "continuity", *argv)

        def export(name, *options):
            path = ROOT / "demo" / (name + ".json")
            content = cli("--repo", "gatehouse", "handoff", "--budget", "1200", "--json", *options)
            data = json.loads(content)
            if b"Uncommitted draft" in content or data["schema"] != "continuity.handoff/v1":
                raise SystemExit("Incomplete write or schema mismatch.")
            if args.check:
                if content != path.read_bytes():
                    raise SystemExit("Example changed. Inspect generated " + path.name)
            else:
                path.write_bytes(content)

        run(str(ROOT / "demo" / "interrupt.py"), "gatehouse", "--yes", expected=75)
        export("before", "--to", "codex", "--task", "Fix session expiry")
        cli("demo", "finish", "gatehouse", "--yes")
        export("after")
        cli("--repo", "gatehouse", "status", "--strict")
        print("Verified the process interruption and both handoff examples.")


if __name__ == "__main__":
    main()
