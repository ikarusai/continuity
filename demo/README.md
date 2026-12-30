# Gatehouse demo

A fictional session clock accepts a session at the exact moment it expires. The first editor fixes a different problem and reports success. The failing test and its exit code survive the handoff.

## From the demo ZIP

Extract the archive into a new directory. You need Python 3.11+ and Git 2.36+. The commands below use a fresh local Git project. The first and last steps run only the demo's test suites and edit its synthetic files.

```sh
python3 continuity-0.2.0rc2.pyz demo start gatehouse --yes
python3 continuity-0.2.0rc2.pyz demo resume gatehouse
python3 continuity-0.2.0rc2.pyz --repo gatehouse dashboard --open
python3 continuity-0.2.0rc2.pyz demo finish gatehouse --yes
python3 continuity-0.2.0rc2.pyz --repo gatehouse status --strict
```

On Windows replace `python3` with `py -3.12`. From a source checkout, replace `python3 continuity-0.2.0rc2.pyz` with `uv run continuity`. Use the same interpreter and local state directory for all steps.

1. Inspect the **claimed** task, the **failed** boundary check and both sessions that cite `expiry.py`.
2. Compare the requirement with the latest test exit. The first editor used an inclusive upper bound. The correct condition is `issued <= now < issued + ttl`.
3. The scripted repair closes the old sessions, edits the synthetic clock and reruns the two checks. It records why the boundary failed and explicitly resolves the failure and its pending action with the new pass. The new checkpoint leaves two tasks verified and the documentation task pending. Inspect **Follow-ups** for the action history.
4. Run `git -C gatehouse diff -- expiry.py` to see the actual change. Recreate the dashboard to see updated results.

[Before the repair](before.json) and [after the repair](after.json) are recorded JSON handoffs from a synthetic run. They contain no authorization to run commands. IDs can vary when additional events are recorded.

## Interrupt a real write from source

From the repository root, use a **new** directory. The first command exits **75** inside a transaction after flushing its console output. Continue in another terminal if desired.

```sh
uv run python demo/interrupt.py interrupted --yes
uv run continuity --repo interrupted status
uv run continuity --repo interrupted handoff --to codex --task "Fix session expiry" --budget 340
uv run continuity --repo interrupted verify boundary --task cutoff --yes
```

The replay exits **1** because the boundary is still wrong. Continue with the scripted repair.

```sh
uv run continuity demo finish interrupted --yes
uv run continuity --repo interrupted doctor
```

The fixture is packaged with the CLI. The repair checks the original fixture bytes and registered command arguments first. It refuses a modified demo. To experiment manually, edit the generated project yourself, replay both checks and link their IDs instead of invoking the scripted repair.

The demo never needs a provider, a token or a real session transcript. It creates a synthetic initial commit only in the fresh demo repository.
