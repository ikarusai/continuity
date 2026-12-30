"""Check local Markdown destinations, anchors, Python snippets and version labels offline."""

import ast
import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FENCE = re.compile(r"^```[^\n]*\n.*?^```\s*$", re.M | re.S)
LINK = re.compile(r"\[[^\]\n]*\]\(([^)\s]+)\)")


def slug(title):
    return re.sub(r"[^\w -]", "", title.strip().lower()).replace(" ", "-")


def check():
    docs = sorted(
        [
            *ROOT.glob("*.md"),
            *(ROOT / "docs").rglob("*.md"),
            ROOT / "demo/README.md",
            *(ROOT / "benchmark").rglob("*.md"),
            ROOT / "src/continuity/sample/README.md",
        ]
    )
    errors = []
    count = 0
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    version = config["project"]["version"]
    for path in docs:
        source = path.read_text(encoding="utf-8")
        rel = path.relative_to(ROOT)
        for block in re.findall(r"^```python\n(.*?)^```", source, re.M | re.S):
            ast.parse(block, filename=str(rel))
        for dest in LINK.findall(FENCE.sub("", source)):
            if dest.startswith("https://"):
                continue
            name, _, fragment = dest.partition("#")
            target = (path.parent / name).resolve() if name else path
            count += 1
            if not target.is_relative_to(ROOT) or not target.exists():
                errors.append(f"{rel} missing local target {dest}")
            elif fragment:
                headings = re.findall(r"^#+ (.*)$", target.read_text(encoding="utf-8"), re.M)
                if fragment not in {slug(header) for header in headings}:
                    errors.append(f"{rel} missing heading {dest}")
        for value in re.findall(
            r"(?:continuity-|ikarus_continuity_cli-)(\d+\.\d+\.\d+(?:rc\d+)?)", source
        ):
            if value != version:
                errors.append(f"{rel} stale version {value}")
    from continuity import __version__

    if version != __version__:
        errors.append("Package and CLI versions differ.")
    js = json.loads((ROOT / "qa/package.json").read_text(encoding="utf-8"))
    if js["version"] != version.replace("rc", "-rc."):
        errors.append("Browser QA version differs.")
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"Checked {len(docs)} documents and {count} local links for {version}.")


if __name__ == "__main__":
    check()
