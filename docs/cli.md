# Daily workflow

Use `continuity --repo PATH COMMAND` from anywhere or omit `--repo` inside the working tree. Run `continuity COMMAND --help` for options. IDs use lowercase letters, digits, dots, underscores and hyphens, start with a letter or digit, and contain at most 64 characters. File paths use repository-relative forward slashes.

## Start and inspect

```sh
continuity init
continuity status
continuity doctor
continuity history --limit 20
continuity status --json
```

Initialization is idempotent. Status refreshes Git evidence and returns 0 for a readable view. Use `status --strict` to return 1 on review findings. Open work alone is ordinary progress. Doctor checks SQLite, the event chain, check registrations, executable bindings, worktrees, active findings, backups and available local adapters. It does not authenticate a provider or run tests. Use `doctor --state-dir` to locate private local state, even if the database is damaged.

`--at N` on a versioned write rejects stale state when the current event number differs from N. Use the `revision` in the latest status. This guard is useful when two agents operate concurrently.

## Make a decision explicit

```sh
continuity record lifetime requirement "Expire sessions after 900 seconds" --topic ttl --value 900 --developer
continuity record timebase decision "Compare integer UTC seconds" --why "Portable boundary semantics" --reject "Local time" --developer
continuity record stdlib convention "Use unittest" --developer
continuity record offline constraint "Do not contact external services" --developer
continuity record sdk dependency "Target Python 3.11" --developer
continuity record cutoff task "Correct the expiry check" --path expiry.py --depends-on lifetime
continuity record timing issue "Subsecond behavior needs review"
```

A developer explicitly asserts authority with `--developer`. Other policy records start as suggestions. Tasks and issues start as pending work. A significant decision requires `--why`. Repeat `--reject`, `--path` and `--depends-on` as needed. IDs are immutable.

```sh
continuity record shorter requirement "Expire sessions after 600 seconds" --topic ttl --value 600
continuity status
continuity review shorter accept --supersedes lifetime --yes
continuity relink cutoff --depends-on shorter --why "Rechecked the changed limit" --yes
```

Alternatively, `continuity review shorter dismiss --yes` declines a suggestion. A developer can also directly record a new policy with `--developer --supersedes OLD`. Supersession requires the same kind and preserves the original. A changed prerequisite prompts review of dependants. `relink` replaces the complete prerequisite list, rejects cycles and resets verified work to pending. Use `--none` to clear links explicitly. An old claim cannot silently refresh the basis of a decision.

Use the same `--topic` with different normalized `--value` strings to detect disagreements. Without a value the comparison uses the recorded text. A narrow second check compares simple positive and negative statements. Treat these flags as review prompts.

Tasks and issues can depend on other tasks or issues. Finish the prerequisite, inspect its evidence and explicitly review the dependent task with `relink` before closing it. A changed or missing check executable can invalidate completion.

## Record progress and replay evidence

```sh
continuity session start editor-1 --agent "Local editor" --path expiry.py
continuity check add unit --timeout 60 -- python -m unittest discover
continuity check list
continuity verify unit --task cutoff --dry-run
continuity verify unit --task cutoff --yes
```

Register the actual executable and arguments after `--`. There is no shell expansion. The program, scripts and working directory must be trusted. An interactive terminal asks for confirmation. Scripts must pass `--yes`. Omit check names to run all registrations in sorted order. Every invocation rechecks the executable fingerprint. Use `check add NAME --replace -- PROGRAM ...` after reviewing a change or `check remove NAME` to revoke it.

Output is recorded as a digest, byte count, elapsed time and exit status. `--capture` during registration opts into a redacted excerpt of up to 600 characters for outputs up to 4 KiB. Treat all excerpts as untrusted. Replay compares the previous run of the same check names and task in this worktree, including snapshot, command specifications, output hashes and outcomes.

```sh
continuity task cutoff claimed --note "Editor thinks the issue is fixed"
continuity task cutoff failed --note "The exact deadline still passes"
continuity failure "Expected false" --task cutoff --attempt "Rounded minutes" --outcome "Still inclusive"
continuity checkpoint --session editor-1 --pending "Use a strict upper bound"
continuity session end editor-1
```

After making the edit, run `continuity verify unit --task cutoff --yes` again. Then use `continuity task cutoff verified --evidence run-N`, replacing `run-N` with the new ID. A passing result must follow the task's latest update. Failed, unfinished, wrong-task, stale and unstable runs cannot close the task. Other outstanding failures recorded for the same task must be resolved. A human decides whether the check covers the requirement.

`continuity checkpoint --milestone cutoff` accepts currently verified tasks. Omit `--milestone` to include all current verified tasks. Free-form notes and pending items are labeled as reported context. Checkpoints do not stage, commit, revert or modify tracked project files.

Save another checkpoint after reviewing changes to Git, project memory or the latest test evidence. Otherwise a subsequent handoff marks the previous checkpoint stale.

A session stays open until ended. Refresh its base with a checkpoint after reviewing changes. `session end ID --other-worktree` explicitly closes an abandoned linked session. Session scope is advisory. Never use it as an exclusive file lock.

## Compile or inspect

```sh
continuity config --budget 4000 --bytes-per-token 4
continuity context --task "Fix authentication" --budget 8000
continuity handoff --to codex --task cutoff --budget 1200 --json --output ../cutoff.json
continuity dashboard --task cutoff --budget 1200 --open
```

Choose a new output path. Outputs are exclusive writes. Saving an unignored export inside a checkout changes Git state and can invalidate evidence. Without `--output`, text and JSON go to stdout, and estimates go to stderr. Dashboard writes a standalone HTML file in private state unless given `--output` and prints a file URI. It has no server. Generate a fresh snapshot after edits.

Budgets range from 64 to 1,000,000. The complete safety header must fit or the command fails with the required minimum. A low budget can omit an entire item. Inspect the omission count. The JSON and text formats use different amounts of space.

## Privacy, administration and exit codes

- `continuity exclude "customer-data/*"` adds a case-insensitive path glob. A bare directory name covers matching path components. Existing exports need to be recreated.
- `CONTINUITY_REDACT_FILE` can point to a private UTF-8 file outside the checkout with one sensitive name or phrase per line. See [security](../SECURITY.md).
- `backup`, `backup --list`, `recover ID --yes` and `migrate --yes` are described in the [state guide](state.md).
- `import-brief FILE --yes` is a data-only adapter for [legacy Continuity](integrations.md#continuity-011).
- Exit 0 means success. Exit 1 indicates a failed or unstable verification, doctor finding or strict status warning. Exit 2 indicates invalid input, missing authorization or setup failure. Interrupts return 130 when handled.
