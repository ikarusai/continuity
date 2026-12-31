# IKARUS Continuity

**Open source · [Apache-2.0](LICENSE) · 0.2.0rc2 source prerelease**

Clone with `git clone https://github.com/ikarusai/continuity.git`, then run `cd continuity`. See [build instructions](docs/release.md) and [tests](CONTRIBUTING.md). No registry installation is required.

**Platform status** — The [initial candidate workflow](https://github.com/ikarusai/continuity/actions/runs/52892089515) failed on Windows. This revision fixes redirected diagnostic encoding. Check the [Quality workflow](https://github.com/ikarusai/continuity/actions/workflows/ci.yml) for results by platform. The benchmarks use synthetic projects and measure retrieval, with no live AI or productivity testing.

**Resume a coding session with the decisions, open work and test results that still apply.**

A previous editor says the bug is fixed. Its test exited 1. Another agent is working on the same file. Continuity puts all three facts in the next handoff and keeps the task open.

Continuity is a local CLI and offline dashboard for Git projects. It works with Claude Code, Codex, ChatGPT, local models, or a human picking up a branch. The runtime needs Python 3.11+ and Git. It has no third-party Python dependencies, account, API key, telemetry, or background service.

[Watch the 52-second demo](docs/media/resume.mp4) · [Install](docs/install.md) · [CLI guide](docs/cli.md) · [Integrations](docs/integrations.md) · [How memory works](docs/reasoning.md) · [Before and after](benchmark/reasoning/README.md)

![Gatehouse dashboard showing a failed check, two overlapping sessions and a saved next step](docs/media/dashboard.png)

This source prerelease is unsigned. [Best-effort support](https://github.com/ikarusai/continuity/issues) · [Report a vulnerability privately](https://github.com/ikarusai/continuity/security/advisories/new)

## Try a real failure

From a trusted source checkout with [uv](https://docs.astral.sh/uv/), run the following commands. Choose a new directory named `gatehouse`. The two `--yes` flags authorize the bundled synthetic edit and local tests.

```sh
uv sync --frozen
uv run continuity demo start gatehouse --yes
uv run continuity --repo gatehouse status
uv run continuity --repo gatehouse handoff --to codex --task "Fix session expiry" --budget 800
uv run continuity --repo gatehouse dashboard --open
uv run continuity demo finish gatehouse --yes
uv run continuity --repo gatehouse status --strict
```

The first session leaves an inclusive expiry comparison, a failed boundary test and a claim of success. The second corrects the comparison and reruns both checks. The documentation task stays open. [Reproduce a process exit during a write](demo/README.md) · [Failed check](docs/media/checks.png) · [Resumed dashboard](docs/media/resumed.png) · [Mobile view](docs/media/mobile.png)

For a download with no package installation, use `python3 continuity-0.2.0rc2.pyz` in place of `uv run continuity`. On Windows use `py -3.12` with the same archive. See [platform status and checksums](docs/install.md).

## Use it on your project

Install the CLI from the reviewed checkout with `uv tool install .`, then open a Git working tree. The example assumes a Python project with an existing unit test suite. Substitute your files and check command.

```sh
continuity init
continuity record ttl requirement "Reject sessions at exactly 900 seconds" --developer
continuity record clock decision "Use integer UTC seconds" --developer --why "Avoid rounding at the deadline" --reject "Local time"
continuity record auth task "Fix the authentication cutoff" --depends-on ttl --depends-on clock --path auth.py
continuity session start morning --agent editor --path auth.py
continuity check add unit -- python -m unittest discover
continuity verify --task auth --dry-run
continuity verify --task auth --yes
```

Review the result. If the run passed and covers the task, use its ID to close the task. Otherwise record what failed and save the next step.

```sh
continuity failure "Boundary assertion failed" --task auth --attempt "Rounded elapsed minutes" --outcome "Still inclusive"
continuity checkpoint --session morning --task auth --pending "Compare integer seconds and replay unit"
continuity session end morning
continuity context --task "Fix authentication" --budget 8000
continuity handoff --to claude-code --task auth --json
```

After a successful rerun, `continuity task auth verified --evidence run-12` links the result. Replace `run-12` with the actual passing ID. A later code change can move the displayed status back to **claimed**. Run `continuity doctor` to inspect storage, stale evidence and integration readiness.

## What carries over

| Concern | Behavior |
| --- | --- |
| Requirements and decisions | Suggestions stay separate. An explicit developer action accepts, dismisses, or supersedes a record. Prerequisites carry review warnings forward. |
| Task lookup | Describe a symptom or give an ID. Continuity follows linked prerequisites and flags ambiguous matches or missing proof. |
| Implementation facts | Path-linked dependencies can flag changes to observed code. Incompatible approved rules block completion on the affected tasks. |
| Follow-ups | Keep unresolved actions across checkpoints. Link failed checks to reviewed fixes and reopen them on a regression. |
| Work in progress | Checkpoints capture branch, revision, changed paths, fingerprints, open tasks and current checks. Active sessions can warn about overlapping edits and divergent worktrees. |
| Proof of completion | A task needs a linked passing run from the same worktree and snapshot. A note, a clean Git tree, or an imported closed flag cannot verify it. |
| Context size | Ranked records, file references, warnings and failure history compete for one budget. The count covers the complete serialized output. Omitted records are counted. |
| Privacy | Git-ignored paths, built-in sensitive names and explicit exclusions are filtered. Configure private terms for names and project-specific identifiers. Review the result before sharing. |

## How it works

```mermaid
flowchart LR
    A[Developer facts] --> E[Local event store]
    B[Agent suggestions] --> E
    C[Approved checks] --> E
    G[Git and worktrees] --> V[Evidence and conflict checks]
    E --> V
    V --> P[Privacy filter]
    P --> R[Task retrieval and budget]
    P --> S[Status and dashboard]
    R --> S
    R --> H[Text or JSON handoff]
```

A private SQLite database lives outside the checkout. Linked worktrees share an event history. Check registrations remain specific to one worktree. A clone on another computer starts with no local history. Share a reviewed handoff deliberately. Projects with the earlier ledger can [import a 0.1.1 brief](docs/integrations.md#continuity-011) for review without modifying the original.

[Architecture](docs/architecture.md) · [Schemas and recovery](docs/state.md) · [Adapter API](docs/integrations.md#python-extensions) · [Security model](SECURITY.md)

## What the benchmark measures

The synthetic Gatehouse fixture compares a last note, a bounded transcript tail, a full transcript, a carefully maintained manual note and a Continuity handoff. Real Git worktrees and Python tests supply the observations. A fixed reader measures which facts survive and reruns a known bad approach when its failure record is missing.

In the longer eight-case run, the 560-token setting retained 24 of 24 required facts and all eight current decisions using 4,392 estimated tokens in total. The full transcripts retained those too, using 9,480. The maintained notes used just 840 but missed three file changes that left short Git status unchanged. At 256 estimated tokens per handoff, Continuity retained all 24 facts, eight decisions and eight prior approaches. Some approaches were short, labeled excerpts.

A second fixture tests retrieval across 24 sessions and 12 related tasks in one module. At a 384-token estimate, complete handoffs rose from **21/48 to 48/48**. Queries describing only symptoms went from **0/12 to 12/12**. At 256, all 48 handoffs included the two requirements, decision and check, and none contained all six full records. See the [comparison by query](benchmark/reasoning/README.md) and [complete benchmark methodology](benchmark/README.md). These are synthetic retrieval results. No model was evaluated.

The earlier [runtime comparison](benchmark/README.md#runtime-comparison) measures fresh CLI processes on six synthetic histories. It checks that status, context and handoffs remain byte-identical to the previous implementation and reports both macOS and Linux timings.

## Limits and roadmap

- Automatic comparisons cover explicit quantities, bounds and single-choice labels within matching topics and scopes. A developer resolves ambiguous wording. Task discovery depends on word overlap and recorded links.
- Checks run with your account's permissions. Review the executable, project code and arguments. A passing command establishes its exit status within the observed scope. Test quality is your responsibility.
- The default meter estimates tokens from UTF-8 bytes. It cannot predict a provider's exact context accounting.
- A local snapshot can go stale as soon as another editor writes. Recheck before editing. Redaction is best effort.
- Planned work includes richer retrieval evaluation across independent projects, reviewed cross-clone exchange, and stronger platform-specific process containment.

**Source prerelease 0.2.0rc2** · [Verification](docs/verification.md) · [Build and checksums](docs/release.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Conduct](CODE_OF_CONDUCT.md) · [Apache-2.0](LICENSE)

The integration names identify compatible workflows. No provider affiliation or endorsement is implied.
