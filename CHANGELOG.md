# Changelog

## 0.2.0rc2 · Source prerelease

- Encode redirected CLI diagnostics in UTF-8 so Windows readers can decode handoff counts.
- Find a task from symptoms, related requirements, paths, failed approaches or check names. Carry its prerequisite chain and cited evidence into a bounded handoff. Flag ambiguous matches and missing evidence.
- Compare explicit quantities, bounds and labels within a topic and scope. Incompatible approved values block dependent completion even if the underlying test passes.
- Tie implementation observations to Git paths and optional passing checks. Revalidate a changed observation with `reanchor` and review its dependants.
- Keep pending actions from earlier checkpoints. Trace a reported failure to a failed run, the reviewed fix and a later pass. Reopen work on a matching regression.
- Preserve existing history and the SQLite v2 container. New event shapes use event v2. Upgrade readers before writing those events. See [state compatibility](docs/state.md#contracts).
- Reuse query terms within one handoff and batch Git path comparisons by both argument size and count. An unchanged status still rechecks the live checkout.
- Add [reproducible reasoning and retrieval comparisons](docs/reasoning.md) on the original audit inputs.

## 0.2.0rc1 · Unreleased

First standalone candidate for the local Continuity CLI.

### Added

- Structured project memory, suggestion review, explicit supersession, prerequisite history and contradiction warnings.
- Git-aware checkpoints, changed file fingerprints, linked worktree sessions, overlapping edit and stale state detection.
- Named local checks with per-invocation approval, explicit test evidence, replay comparisons and failure memory.
- Task-specific text and JSON for Codex, Claude Code, ChatGPT, local models and generic recipients. Pluggable retrieval, counters and rendering.
- Read-only offline HTML dashboard, privacy controls, backup, migration and crash recovery.
- Gatehouse demonstration, recorded interruption, JSON Schema contracts, synthetic Gatehouse and Switchyard benchmarks, CI and repeatable package builds.

### Performance

- Batch Git comparisons across recent revisions and share ancestry checks between sessions during a single read.
- Skip repeated comparisons between matching rules and between sessions with disjoint file scopes. Preserve every warning and its position in the handoff ranking.
- Batch ignore checks after private terms change and reuse filtered prose within a view while the set of hidden paths is unchanged.
- Add a [paired CLI benchmark](benchmark/README.md#runtime-comparison) that checks output equivalence against a trusted earlier checkout.

### Compatibility

The separate 0.1.1 ledger can supply a reviewed JSON brief. Imported records are suggestions. Existing ledgers and installations stay untouched. The new SQLite store uses container v2 and event v1. Review the [migration notes](docs/state.md#backup-and-migration) and [legacy adapter](docs/integrations.md#continuity-011).

### Known limits

Local state is per checkout family. Token counts are estimates by default. A developer must evaluate test relevance, resolve conflicting instructions and review exported content. See the [verification record](docs/verification.md) for actual platform coverage. No hosted release or provider endorsement is implied.
