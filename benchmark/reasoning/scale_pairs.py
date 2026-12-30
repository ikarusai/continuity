"""Alternate two trusted source trees using the unchanged single-revision scale harness."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HARNESS = ROOT / "benchmark" / "scale.py"


def sample(root: Path, records: int) -> dict:
    env = dict(os.environ, PYTHONPATH=str(root / "src"))
    env.pop("CONTINUITY_REDACT_FILE", None)
    output = subprocess.check_output(
        [sys.executable, "-B", "benchmark/scale.py", "--records", str(records)],
        env=env,
        cwd=root,
        timeout=180,
    )
    return json.loads(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True, help="trusted prior Git checkout")
    parser.add_argument("--pairs", type=int, default=8)
    args = parser.parse_args()
    old = args.baseline.resolve()
    if old == ROOT or args.pairs < 1 or not (old / "src/continuity/__main__.py").is_file():
        parser.error("Choose a separate checkout and a positive pair count.")
    if (old / "benchmark/scale.py").read_bytes() != HARNESS.read_bytes():
        parser.error("The two scale harnesses differ.")
    trees = {"before": old, "after": ROOT}
    runs = {}
    for count in (400, 1000):
        samples = {name: [] for name in trees}
        for i in range(args.pairs):
            for name in reversed(trees) if i % 2 else trees:
                row = sample(trees[name], count)
                samples[name].append(row)
            for key in ("changed_anchors", "tokens", "omitted", "records"):
                if samples["before"][-1][key] != samples["after"][-1][key]:
                    raise SystemExit(f"Different {key} in the {count}-record sample.")
        runs[count] = samples
    print(json.dumps({"pairs": args.pairs, "cases": runs}, indent=2))


if __name__ == "__main__":
    main()
