# Architecture

Continuity turns explicit project facts and observed Git state into a portable, read-only view. A developer supplies the facts worth keeping. There is no transcript collector, background indexer or model in the execution path.

```mermaid
flowchart TD
    CLI[CLI] --> API[Project application service]
    Client[Python client] --> API
    Legacy[Reviewed legacy brief] --> Import[Data-only adapter]
    Import --> API
    API --> DB[(Private SQLite events)]
    API --> Git[Git snapshot]
    API --> Check[Approved argv execution]
    Check --> DB
    DB --> Reduce[Replay events by sequence]
    Reduce --> Join[Compare memory, runs and live Git]
    Git --> Join
    Join --> Policy[Apply current privacy rules]
    Policy --> Status[Status and doctor]
    Policy --> Rank[Rank for a task]
    Rank --> Fit[Fit complete serialized output]
    Fit --> Bundle[Text or JSON]
    Policy --> Dashboard[Standalone HTML]
    Bundle --> Dashboard
```

## Boundaries

| Component | Responsibility |
| --- | --- |
| [Project](../src/continuity/project.py) | Validate a transition, coordinate Git and storage, enforce approval and assemble views. |
| [Store](../src/continuity/store.py) | Create private state, serialize changes, verify event continuity and perform maintenance. |
| [Git](../src/continuity/git.py) | Discover linked checkouts, collect status and staged identities, hash changed files and check ancestry. |
| [State](../src/continuity/state.py) | Replay immutable events, compute effective completion, dependencies and conflicts. No I/O. |
| [View](../src/continuity/view.py) and [privacy](../src/continuity/privacy.py) | Combine the replay with live observations and reapply current exclusions before presentation. |
| [Checks](../src/continuity/checks.py) | Bind a registered argument vector to its executable and measure a developer-approved run. |
| [Compiler](../src/continuity/compiler.py) and [adapters](../src/continuity/adapters.py) | Rank structured items, select whole items that fit, count the final payload and format for a recipient. |
| [Legacy](../src/continuity/legacy.py) | Parse the older brief format and preserve prerequisite order and commit anchors. |
| [CLI](../src/continuity/cli.py) and [dashboard](../src/continuity/dashboard.py) | Handle input, confirmations, output and a read-only browser snapshot. |

The Python package exports the application service independently of both user interfaces. A host can provide [retrieval, counting and rendering objects](integrations.md#python-extensions) directly. A checkout cannot declare a plugin for the CLI to load.

## Freshness and identity

A project ID uses the resolved Git common directory and its filesystem identity. A worktree ID uses its resolved path. This keeps linked worktrees together while avoiding accidental state reuse by most replacement directories. Moving a checkout, copying it or recreating its Git metadata can change the ID. IDs are opaque local references.

For a snapshot the Git adapter reads HEAD and the symbolic branch, obtains [machine-readable Git status](https://git-scm.com/docs/git-status), then reads the index entries for eligible changed paths in batches. Rename detection is off so a move appears as removal and addition. An unborn branch has a null HEAD. A detached revision uses the branch label `(detached)`. The Git adapter checks HEAD and branch again before returning.

The snapshot stamp covers the revision, branch, restricted tracked change flag and ordered file list. Each file includes porcelain XY status, a digest of its staged mode, object IDs and stages, plus its current content digest and executable bit or a deletion marker. This catches two edits with identical short status. A clean tracked file needs no additional content read by Continuity. Git may do its own stat and content checks.

For imported briefs, the view groups eligible file and directory anchors by commit. A single old revision gets one ancestry check. For several revisions, a [bounded walk](https://git-scm.com/docs/git-rev-list) of up to 2,048 commits from the captured HEAD establishes reachability for recent ancestors. Older commits and missing history still get individual checks. [Git diff-tree](https://git-scm.com/docs/git-diff-tree) compares up to 32 commit and path pairs per batch. Each changed name counts only against the paths requested for its own revision. The individual comparison remains the fallback for incomplete batch output. Dirty, changed, unavailable or newly restricted anchors require review. See the [history benchmarks](../benchmark/README.md#runtime-comparison).

The adapter uses [Git ignore rules](https://git-scm.com/docs/git-check-ignore), including `--no-index` for tracked paths, plus the built-in and project policies. It skips submodule internals and relies on the local Git index, including sparse or assume-unchanged settings. It cannot attest to files outside that scope, ignored build inputs, external dependencies, the test environment or transient edits reverted before recapture.

When a new private term hides part of a historical path, the remaining fragment can look like another filename. The view batches Git ignore checks for those fragments. It applies each result as it reaches the field that exposed the fragment, preserving the order of replacements. Identical prose in a record and its timeline entry can share a filtered result within that view. Discovering another hidden name invalidates earlier results. The next assessment starts with a fresh path policy.

A snapshot fails closed on a visible changed link, unsupported byte encoding, more than 4,096 changed entries, a file over 32 MiB, or more than 128 MiB of eligible changed file content. A restricted tracked change sets an incomplete-scope warning and prevents verification. Narrow the change or review the policy. A snapshot is a point-in-time observation. Nothing locks the working tree against other editors.

## Authority and conflict resolution

- A requirement, decision, constraint, dependency or convention is a suggestion until an explicit developer action. Tasks and issues can be entered by an agent. All imported records start as suggestions.
- An accepted replacement names an active record of the same kind. The previous choice and its rejected alternatives remain in history. Shared topic values and narrow opposite-wording checks produce review findings. The comparison normalizes each value once and skips runs of matching values. Explicit disagreements take precedence over wording warnings for the same pair. These checks cannot resolve semantic ambiguity.
- Changes to a prerequisite propagate a review requirement through the dependency graph. Revisit prerequisites in order. Use `relink` after checking the current assumptions. This preserves the previous edges and reason in history.
- Work depending on an unfinished task or issue is blocked. A new memory event, reported failure or change in the latest test evidence can make a checkpoint stale even when Git has not moved.
- Sessions declare file scope. Continuity indexes open sessions by path and compares local changes with the actual dirty paths of linked worktrees that have an open session. Ancestry distinguishes a different revision from unknown or divergent histories. Sessions with the same pair of commits share one ancestry lookup within a single assessment. The next read checks again. Unregistered editors may still race with you.
- Commands that accept `--at` perform compare-and-append against the project event number. A Git edit and a project event are different changes. Check both when resuming.

## What a passing run means

```mermaid
sequenceDiagram
    participant D as Developer
    participant P as Project
    participant S as Store
    participant X as Approved check
    D->>P: Review plan and authorize invocation
    P->>S: Append check.start with Git and command digests
    P->>X: Run explicit argv with a timeout
    X-->>P: Exit, output digest and optional short excerpt
    P->>S: Recheck configuration, task and Git, append check.finish
    D->>P: Link the passing run to a task
    P->>S: Validate again and append task.update
```

Checks run outside the database lock. A process exit after the start event leaves an unfinished run. An observed change to the task, registration, executable, path policy or Git stamp during execution produces an unstable run. A pass requires all selected processes to exit zero. The engine compares prior check names, command digests, snapshot and output hashes. Timings or runner-specific output can change those hashes.

Registration records an executable digest and filesystem identity. Status uses metadata for unchanged executables and compares content when that identity changes. A missing registration, missing executable or changed executable invalidates linked evidence. An authorization or full doctor check always re-reads the executable. This does not cover external libraries or scripts supplied as arguments.

To mark work verified, the linked run must cover that task after its latest update, in this worktree, under current registrations and on the same observable snapshot. A more recent failed or unfinished check can invalidate earlier evidence. A separate passing smoke check cannot hide a still-failing check for the task. Review flags on prerequisites can also prevent completion. If evidence becomes stale, the current view downgrades completion to claimed and preserves the historical event. A developer decides whether the selected checks adequately cover the task.

## Retrieval and size

The compiler starts with active, non-quarantined records, checks, conflicts, file references, open sessions, reported failures and the latest local checkpoint. It builds a task focus from an exact ID or word overlap, follows active prerequisites and considers shared paths. Developer requirements and relevant observed checks outrank suggestions. A check's optional diagnostic is separate so a long log cannot displace its exit code.

The default retrieval adapter scores lexical overlap in IDs, paths and text. A stable sort and ordered data give the same bundle for the same inputs and adapter. Review codes, checkout identity, focus, safety notice, target guidance, checkpoint freshness, budget and omission count are mandatory. The compiler attempts whole items in order and skips any item that cannot fit. Large omitted records may be important. Use `status --json` to inspect them before editing.

The default meter is `ceil(UTF-8 bytes / 4)`. The byte ratio is configurable. Built-in additive rendering accounts for separators, escaping, omission-count digits and the final newline. The final string is counted again. Custom tokenizers and text renderers get a full recount on each candidate. Neither path measures a hosted model's hidden messages, context reserve or billed tokens.

## Operational limits

Replay validates the entire event chain on access. Storage and the cost of a fresh projection grow with retained history. Every conflicting pair still gets a finding, so input with many genuine disagreements or shared file scopes can produce a quadratic number of findings. A standalone dashboard includes the complete filtered view in addition to a bounded handoff. Use a handoff for model input. Long-lived high-volume projects should monitor state size and retain backups. See [state and recovery](state.md) and [the security model](../SECURITY.md).
