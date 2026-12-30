"""Convenience wrapper for the synthetic Gatehouse demo."""

import sys

from continuity.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["demo", *sys.argv[1:]]))
