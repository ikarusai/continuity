# How Continuity connects evidence

[Before and after on the same inputs](../benchmark/reasoning/README.md) · [Resolved failure](media/resolution.png) · [Command guide](cli.md)

A developer can ask “Workers can finish at the exact deadline when they should already be locked out.” The Switchyard example connects that symptom to task `lease`, the last valid second, the rule at the deadline, the exclusive upper bound, a failed equality comparison and the actual test exit. Every link comes from reviewed records or explicitly labeled reports. No model, network access or additional database is required.

## Associative memory

```sh
continuity handoff --task "Workers can finish at the exact deadline" --budget 384
continuity handoff --task lease --budget 2000 --json
```

Use your own task names and symptom descriptions. The first command demonstrates a text query. The second requests a specific ID with more room for structured fields.

1. Refresh the checkout, replay the event history and apply current exclusions. Locate an exact record ID or exact task title first.
2. For a description, compare words, phrase pairs and inflections with active tasks, approved prerequisites, paths, topics and reasons. A term shared by every task carries little weight. Propagate matches through prerequisite links. Check names, reported failures, their reviewed fixes and pending actions supply weaker clues.
3. Return up to three IDs within 85% of the highest score. `ambiguous-task` signals a close match. The first candidate supplies the evidence chain. Confirm the ID when in doubt. `no-task-match` indicates a query with usable terms found no candidate among existing tasks. A generic request for open work stays broad.
4. Prioritize scoped check results, conflicting rules, prerequisites, the governing decision, previous failures and work in progress. Reusing a check name on another task keeps the earlier task's proof available. Consecutive text records with the same kind, authority, status and paths can share a header.
5. Count the entire serialized payload, including warnings and the final newline. An oversized open failure may contribute the exact attempted approach as a reported `attempt`. The full report still counts as omitted. `incomplete-context` flags missing prerequisites or evidence. Use a larger budget or inspect `status --json` before acting.

These are local word matches and explicit links. A synonym with no shared signal can miss. A repeated symptom can point at several tasks. Ranking cannot approve a suggestion, settle a conflict or upgrade a claim. JSON metadata consumes more room than text. The [adapter interface](integrations.md#python-extensions) accepts host-supplied retrieval and token counting.

## Logical reasoning

Use a shared topic for a single-valued property. Each `--scope` is a separate namespace. A missing scope denotes the default namespace. A global policy intended to apply to multiple environments needs explicit links in those environments.

| Two values for the same topic and scope | Interpretation |
| --- | --- |
| `900 s` and `15 min` | Equal after conversion. |
| `<= 900 s` and `>= 15 min` | Both include exactly 900 seconds. |
| `< 900 s` and `>= 15 min` | No overlap. Approved rules block dependent verification. |
| `1 MiB` and `1024 KiB` | Equal byte counts. |
| `UTC` and `local` | Distinct explicit choices. Treat categorical values as exclusive. |
| `10 requests` and `30 s` | Unknown or incomparable units. Review the wording. |

The [comparison code](../src/continuity/constraints.py) recognizes signed decimals with an optional `=`, `==`, `<`, `<=`, `≤`, `>`, `>=` or `≥`. It uses exact fractions for unitless quantities, percentages, durations from nanoseconds through days, decimal bytes through GB and binary bytes through GiB. Distinct dimensions stay separate. Labels are single tokens beginning with a letter, compared case-insensitively. Compound expressions, arbitrary prose, multi-valued sets and unrecognized units require human interpretation.

An approved contradiction marks both source records and propagates through explicit dependants. A test that exited zero remains visible as a pass. A previously verified dependent appears as claimed while the conflict is active. Inspect the values and IDs, explicitly supersede an obsolete rule, review affected links with `relink` and verify again. Unapproved suggestions and wording warnings have no authority to block work by themselves.

## Observations tied to code

New path-linked dependencies track the observed Git commit and a digest of visible uncommitted changes under the watched paths. Changes to the working file or staged identity count. An unrelated commit can leave an observation intact. Restoring the original clean content can clear a content finding. Missing history, a restricted path or a changed watched file prompts review. A tracked edit hidden inside an observed folder invalidates that folder without revealing the child name. Check-backed observations additionally require a current pass, which depends on the whole visible snapshot.

A path on a requirement or design decision usually describes where a policy applies. Add `--observe` for an implementation claim. Use `--no-observe` for an enduring dependency policy. Revisit historical records deliberately with `reanchor`. Old events contain no retroactively invented snapshot. See the [CLI walkthrough](cli.md#track-a-fact-about-the-implementation).

## Failures and pending work

A failed run is an observation. A failure report records a developer or agent's interpretation. Link them with `failure --run run-N`. Older reports and checkpoint lines gain stable IDs derived from their original event numbers. Open actions survive unrelated checkpoints in the same worktree. An action has an independent lifecycle even if its text repeats.

- A later verified task can suggest `retested_by`. A human still needs to confirm a resolution.
- `resolve` records the fix and optional cause. A manual closure is labeled as developer review. A check-backed closure requires a newer current pass on the same task in the same checkout. For a linked failure, the pass must cover the failed check names and command specifications.
- A stale proof changes the resolution to `needs-review`. A matching later failure reopens the work. A second resolution requires evidence after the regression if evidence is supplied. `reopen` also records an explicit developer correction.
- History remains append-only. Resolving an item never verifies a task or runs a command.

The [Gatehouse demo](../demo/README.md) deliberately supplies the known fix and approves its supporting run. An unexplained passing rerun in an arbitrary project cannot infer causality. See [commands and examples](cli.md#carry-forward-a-failure-or-action) and [event compatibility](state.md#contracts).
