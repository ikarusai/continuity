"""Exit during a synthetic event write. Use only with a new Gatehouse directory."""

import argparse
import os
import sys
from pathlib import Path

from continuity.example import start

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("directory", type=Path)
parser.add_argument(
    "--yes", action="store_true", required=True, help="create the demo and run its tests"
)
args = parser.parse_args()
project = start(args.directory, args.yes)
state = project.status()
latest = state["runs"][0]
item = next(row for row in state["records"] if row["id"] == "cutoff")
print(f"Gatehouse · {state['revision']} saved events")
print("Agent note  " + item["progress_note"])
print(f"Evidence    {latest['id']} · {latest['outcome']} · exit {latest['results'][0]['exit']}")
print("Next        " + state["checkpoints"][-1]["pending"][0])
with project.store.transaction() as transaction:
    previous = next(row for row in reversed(transaction.events) if row["type"] == "checkpoint")
    event = transaction.append(
        "checkpoint",
        {**previous["data"], "note": "Uncommitted draft"},
    )
    print(f"\nSimulating interruption before event {event['seq']} commits.")
    sys.stdout.flush()
    os._exit(75)
