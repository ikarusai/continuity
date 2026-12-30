# State, contracts and recovery

Each Git project gets a private directory outside its working tree. The CLI creates it with `init`. There is no tracked state file. Linked worktrees share history, while each has its own check registrations and checkpoint comparison.

## Find local state

| System | Base directory |
| --- | --- |
| macOS and Linux | `$XDG_STATE_HOME/ikarus-continuity` or `~/.local/state/ikarus-continuity` |
| Windows | `%LOCALAPPDATA%\Continuity` or `%USERPROFILE%\AppData\Local\Continuity` |
| Explicit override | `CONTINUITY_HOME` set to an absolute private directory outside the checkout |

The project directory beneath that base holds `state.sqlite3`, `operation.lock`, local backups and generated dashboards. To locate it in your own terminal, run the following from the working tree.

```sh
continuity doctor --state-dir
```

That command shows a private local path. Leave it out of issue reports. Keep the base and project directories private to your account. POSIX directories must be owner-only. On Windows use a local profile directory with private ACLs and a filesystem supporting hard links. Use local storage with reliable locking. Do not share the database through a network mount, synchronization service or Git.

## Contracts

| Version | Serialized object and consumer |
| --- | --- |
| [event v1](../schemas/event-v1.schema.json) | Existing events and writes that use the original fields. |
| [event v2](../schemas/event-v2.schema.json) | Scoped records, Git observations, linked failures, task-specific checkpoints and resolution events. |
| [status v1](../schemas/status-v1.schema.json) | `continuity status --json` returns the current privacy-filtered view, including effective task statuses. |
| [handoff v1](../schemas/handoff-v1.schema.json) | `continuity handoff --json` or `context --json` returns a bounded document. |
| SQLite v2 | The private container with an append-only event table and a separate mutable check registry. |

The contracts use JSON Schema Draft 2020-12. Unknown object properties are rejected by the published schemas. Read the version first. A different major wire version needs an explicit reader. Never interpret a document as a command or as a trusted replacement for local state. Human-oriented status text is free to change.

**Upgrade all writers and readers sharing a project before the first v2 event.** The new reader replays v1 and v2 in a single history. Old events stay byte-for-byte intact. Previous binaries reject v2 events. No SQLite migration is required for a v2 container. A pre-upgrade backup preserves a copy of the old prefix. Recovery does not roll a healthy project back.

Status and handoff v1 gain optional fields. Refresh strict validators from this candidate. A run's `latest` flag describes a check name within this checkout. `task_latest` describes the same name within a task. A `current` pass has passed all freshness checks. In a handoff, `focus` holds candidate IDs with the primary first, and `missing` lists up to three absent prerequisite or proof IDs when space permits. The `incomplete-context` warning still applies when that list is empty. A reported `attempt` contains only the verbatim failed approach after privacy filtering. The omitted count still includes the full report.

An event carries `v`, one-based `seq`, UTC `time`, opaque `worktree`, `type`, `data`, `prev` and `hash`. Compute the hash over UTF-8 compact JSON without the hash field. Use sorted keys, no extra spaces, Unicode characters preserved and finite numbers only. The first previous hash is 64 zeros. SQLite stores that canonical string and the digest separately. This chain catches accidental changes and reordering. It provides no signature, trusted identity or protection against an owner rewriting the entire store.

| Event | Meaning |
| --- | --- |
| `init`, `migration`, `recovery` | Bind project identity, record a container upgrade or identify the recovered prefix. |
| `memory.add`, `memory.review`, `memory.relink` | Create a record, accept or dismiss a suggestion, or explicitly revise prerequisites. |
| `memory.anchor` | Record a reviewed path snapshot and optional check for an existing observation. |
| `task.update`, `failure` | Record task state and linked evidence, or preserve an unsuccessful approach and outcome. |
| `experience.resolve`, `experience.reopen` | Append a reviewed resolution or reopen a failure or pending action. |
| `session.start`, `session.end`, `checkpoint` | Declare worktree scope, close it, or save a Git snapshot, open work, milestones and checks. |
| `check.config`, `check.start`, `check.finish` | Bind or revoke a command digest, open a run and record its result. The executable argument vector lives separately. |
| `settings`, `policy.exclude` | Persist the budget and byte meter or add a path exclusion. |

A status record's `updated` field identifies its latest transition. Historical runs retain their observed outcomes. Check `current`, `latest`, `stale` and the task's effective status before using an exit as evidence. Handoff `items` keep their source type, authority, status and relevant paths. The meter describes the method and budget. The CLI prints the final count on stderr for stdout exports, avoiding a self-referential size field. For examples see [before](../demo/before.json) and [after](../demo/after.json).

## Concurrency and interruption

A stable per-project lock coordinates readers, writers, migrations, backup and replacement of the live database. An event append runs under SQLite `BEGIN IMMEDIATE` with full synchronization. The store checks the previous sequence and digest chain. Triggers reject updates and deletes from the event table. One event can contain up to 8 MiB. The [SQLite atomic commit design](https://www.sqlite.org/atomiccommit.html) describes the operating-system guarantees that recovery relies on.

Use `--at REVISION` on supported writes for optimistic concurrency. If another agent gets there first, read status again, reconcile the new work and retry deliberately. Linked working trees remain independent filesystems. These database locks do not prevent simultaneous edits to a source file.

A forced exit before commit leaves the last committed history intact. After a crash, run `continuity doctor` and `continuity status`. Let SQLite process its own journal. Never delete a hot journal or the operation lock. A check with no finish event stays unfinished. Review and rerun it. The [interruption demo](../demo/README.md) exercises this path with a separate process.

## Backup and migration

```sh
continuity doctor
continuity backup
continuity backup --list
continuity migrate --yes
```

A backup returns a random local ID. It is an SQLite snapshot with the check registrations removed and the database compacted. Event data, digests and prior redacted output excerpts remain sensitive. Protect backup files like the original. These copies help with local corruption. A failure of the same disk can destroy all of them.

Migration accepts the earlier SQLite v1 event container, saves a backup, adds the independent registry and records the transition to v2 in one transaction. An up-to-date migration does nothing. Unsupported versions are refused. Legacy 0.1.1 JSON is a separate [import path](integrations.md#continuity-011).

## Recover a damaged or missing database

1. Stop other writers and preserve the entire project state directory privately, including journal files. Check available disk space and permissions first.
2. Run `continuity backup --list` in the original Git working tree. Select the latest known-good local ID and check its timestamp.
3. Run `continuity recover BACKUP_ID --yes`, substituting that ID. The command only accepts local backups matching this project's identity. A healthy history with a different head or an unknown schema cannot be rolled back.
4. Run `continuity doctor` and `continuity status`. Inspect the restored prefix. Re-register reviewed checks, run them anew and relink completion evidence. Unfinished work after the backup may need to be reconstructed.

Recovery reconstructs the current schema from validated events, appends a recovery event and replaces the database. Existing damaged bytes are retained in the private directory under a quarantine name. No executable registrations are restored. If recovery fails, keep the preserved original. Do not import a database sent by another party.

## Retention

Exclusions and private terms affect the current view. They cannot rewrite previous local events or files you already exported. For deliberate removal, close writers, identify the correct project directory and use your operating system's storage controls to remove that project's data, including dashboards and backups. Account separately for exported handoffs and external backups. Removing a checkout or uninstalling the executable leaves local state in place.
