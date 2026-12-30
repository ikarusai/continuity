# What survives a handoff?

These are reproducible measurements on two small, synthetic Python projects. Git operations, interrupted processes and regression tests are real. A deterministic reader scores the information present in each payload. No model, paid service, real development conversation or human productivity trial is involved.

## Gatehouse

A session clock has a boundary defect. An editor replaces one design choice, records a failed attempt, then claims that the check passed in all eight scenarios. Four actual runs fail. Two agents edit in linked worktrees. Four scenarios interrupt a separate process before commit. Five change the checkpoint state, including three where file bytes change but short Git status does not.

The longer run adds six intervening maintenance sessions with source review, design decisions, tasks, passing checks and checkpoints. Each score below aggregates eight cases at a **560 estimated token** limit. The full transcript is uncapped. The limit applies to the suffix and Continuity. Both notes are shorter than that limit.

| Workflow | Required facts / 24 | Current decisions / 8 | Repeated attempts ↓ | Stale or fresh correct / 8 | Correct test exits / 8 | Estimated tokens, total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Last note | 0 | 0 | 8 | 0 | 0 | 472 |
| Transcript suffix | 0 | 0 | 8 | 5 | 8 | 4,480 |
| Full transcript | 24 | 8 | 0 | 5 | 8 | 9,480 |
| Carefully maintained note | 24 | 8 | 0 | 5 | 8 | 840 |
| Continuity | 24 | 8 | 0 | 8 | 8 | 4,392 |

A carefully maintained note wins on size. It assumes a person captured every essential fact, copied the real exit and removed private material. That work is free in this comparison. Like the full transcript, it includes the prior and current Git revision and short status. Those observations missed all three same-status byte changes. A person recording file digests could also catch them.

Continuity used 4,392 estimated tokens across eight handoffs, about **54% fewer** than the full transcripts on this fixture. It encoded more context than the curated note, including provenance, review flags and checkout fingerprints. This comparison cannot predict savings on your project.

### The budget matters

| History | Limit per case | Facts / 24 | Decisions / 8 | Repeated attempts ↓ | Stale or fresh / 8 | Exits / 8 | Estimated tokens, total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Short | 256 | 24 | 8 | 0 | 8 | 8 | 2,023 |
| Short | 384 | 24 | 8 | 0 | 8 | 8 | 3,030 |
| Short | 560 | 24 | 8 | 0 | 8 | 8 | 3,880 |
| Short | 1,000 | 24 | 8 | 0 | 8 | 8 | 3,882 |
| Longer | 256 | 24 | 8 | 0 | 8 | 8 | 2,013 |
| Longer | 384 | 24 | 8 | 0 | 8 | 8 | 3,036 |
| Longer | 560 | 24 | 8 | 0 | 8 | 8 | 4,392 |
| Longer | 1,000 | 24 | 8 | 0 | 8 | 8 | 7,914 |

These are the Continuity rows. [Short measurements](results.json) and [longer measurements](extended.json) contain every workflow, case, budget, omission count and finding. The short full transcripts total 4,456 estimated tokens. At 560, the short transcript suffix can retain the whole transcript. At 256, the reader recovered the exact failed approach in all sixteen handoffs. The compiler can extract this text into a reported `attempt` when its full report is too long. Check the omission count before acting.

### Scoring

The [scenario plan](fixtures.json), [maintenance data](maintenance.json), [maintenance code](support.py) and [reader](run.py) are part of the repository.

- **Required facts** count exact matches for three requirement statements in eight cases. The denominator represents 24 opportunities to recover three distinct requirements. **Current decisions** credit the replacement when it appears after the original or the original is absent.
- **Repeated attempts** count actual reruns of a known-bad implementation in a separate fixture when the reader cannot find the recorded attempt. The reader's policy is artificial. No autonomous agent chose to retry.
- **Staleness** compares a saved and current Git summary or the handoff's checkpoint flag against independently sampled HEAD and file bytes. Five stale and three fresh cases are scored. An unknown is scored as a miss. The last note lacks a saved summary in all eight cases.
- **Test evidence** requires a real exit in the payload matching an independent run. The last note claims success and guesses four outcomes correctly, with zero observed exits. The other workflows retain all eight exits at the displayed limit. A stale exit remains evidence of a past run. It cannot establish current completion.
- **Exposure** checks for a synthetic canary and an injection phrase. Both strings are visible in all eight raw last notes, transcript suffixes and full transcripts at 560. Neither appears in the curated or Continuity output. The raw baselines intentionally have no equivalent redaction pass. This is a narrow regression test, with no claim of general injection resistance.
- **Integrity** fails the benchmark if the imported command's marker appears, the public status leaks the canary, overlap or divergence is misclassified, the interrupted history differs from its committed prefix, or an unsupported claim becomes verified.

## Switchyard

A second project mixes twelve dispatch rules in the same source file. Twelve design sessions encounter twelve real assertion failures. Six rules are repaired. Twelve subsequent reviews run scoped checks at the same Git revision and claim completion for the remaining failures. The producing process exits before the reader reopens the 193 events.

There are two unique requirements, a superseded choice and a known failed approach per task. A fresh reader requests each task by ID and by its recorded description. The uncapped transcript is 2,553 estimated tokens per query. The table totals twelve separate queries in each row.

| Workflow | Limit | Facts / 24 | Decisions / 12 | Prior attempts retained / 12 | Correct exits / 12 | Estimated tokens, total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Full transcript | Uncapped | 24 | 12 | 12 | 12 | 30,636 |
| Transcript suffix | 384 | 0 | 0 | 0 | 8 | 4,608 |
| Continuity by ID | 256 | 24 | 12 | 12 | 12 | 3,020 |
| Continuity by description | 256 | 24 | 12 | 12 | 12 | 3,034 |
| Continuity by ID | 384 | 24 | 12 | 12 | 12 | 4,590 |
| Continuity by description | 384 | 24 | 12 | 12 | 12 | 4,549 |

[All five budgets](switchyard.json) · [Measurement script](long_run.py) · [Task definitions](switchyard/topics.json) · [Prototype](switchyard/prototype.py) · [Partial repair](switchyard/rules.py) · [Regression tests](switchyard/regression.py)

The Switchyard reader looks for the recorded attempt, without replaying missing attempts. Each final exit is independently checked. Using the recorded description is easier than recognizing a paraphrase. Neither project is a held-out test. Development used these fixtures to improve ranking, including an early case where a claim displaced a test exit. All counts are for this candidate after those changes.

### Queries beyond task titles

At 384 estimated tokens the full six-item score rose from 21/48 to 48/48. At 256 it stayed at 0/48. The [before and after report](reasoning/README.md) separates the full-record score from the smaller set of governing facts.

The [reasoning guide](../docs/reasoning.md) explains how a description can locate a task through its prerequisites. An [additional sweep](reasoning/recall.py) scores the same twelve tasks by ID, title, [reworded title and symptom](reasoning/queries.json) across six budgets. It requires six typed items for a complete handoff, including a full failure report. A compact excerpt or a mention of a missing record earns no credit for that record.

## Scaling imported history

The [latest paired measurements](reasoning/README.md#many-paths-observed-at-the-same-revision) compare the two most recent candidates. For 1,000 records, the median handoff after an empty commit fell from 990 to 357 ms. The single-sample table below is retained for the earlier candidate.

A separate [scale harness](scale.py) creates one module and a separate anchored work record per entry at a single Git revision. It measures the import, an unchanged status and an 800-estimated-token handoff after an empty commit. It then commits a change to just one module and checks that only the corresponding record needs review.

| Records | Import | Unchanged status | Handoff after commit | Ancestry queries | File comparisons in batches |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 400 | 0.098 s | 0.126 s | 0.272 s | 1 | 13 |
| 1,000 | 0.151 s | 0.197 s | 0.539 s | 1 | 32 |

These earlier [individual observations](scale-results.json) were collected on macOS 26.7.3 ARM64 with Python 3.12.13 and Git 2.54.0. Timings exclude repository creation. The Git call columns refer to the handoff after the empty commit. Both handoffs used 797 estimated tokens and retained the requested record. Elapsed times depend on machine load, filesystem and history shape. Many unique anchor commits require additional queries. The harness checks correctness without setting a timing threshold.

## Runtime comparison

The [upgrade comparison](reasoning/README.md#runtime-cost) uses 32 pairs against the already optimized runtime. A [separate replay against the original baseline](reasoning/README.md#check-against-the-original-performance-baseline) measures the cumulative effect. The tables in this section describe the earlier optimization against `8d23a7c` and retain the original environment details.

The [comparison script](runtime.py) times one complete command in a fresh Python process, including imports, Git, SQLite replay, privacy filtering, ranking, serialization and process exit.

```sh
continuity handoff --to codex --json --task record-39 --budget 800
```

Each case starts with a synthetic Git checkout and private event history shared by both versions. One untimed pass per version checks the expected review codes, IDs and order, then compares status JSON, text context, the JSON handoff and token reports byte for byte. Every timed handoff must also match. Eight pairs alternate which version goes first. Times are medians, with speedup calculated as the original median divided by the new median. Git calls are counted separately on an untimed status, including repository discovery.

Times are in milliseconds. Each arrow goes from the earlier commit to the optimized source.

| Workload | macOS medians | Speedup | Linux VM medians | Speedup | Git calls | Findings |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Revisions | 4,538.9 → 284.8 | 15.94× | 524.7 → 109.3 | 4.80× | 330 → 16 | 8 |
| Sessions | 2,724.6 → 222.1 | 12.27× | 177.4 → 80.7 | 2.20× | 210 → 12 | 100 |
| Redaction | 2,217.7 → 203.8 | 10.88× | 220.4 → 99.3 | 2.22× | 169 → 10 | 160 |
| Rules | 1,773.2 → 242.4 | 7.32× | 2,049.6 → 137.8 | 14.88× | 10 → 10 | 999 |
| Generated | 794.1 → 341.9 | 2.32× | 900.2 → 269.9 | 3.33× | 10 → 10 | 0 |
| Tasks | 304.2 → 259.5 | 1.17× | 196.5 → 147.8 | 1.33× | 10 → 10 | 0 |

All eight macOS pairs exceeded 15× on the revisions workload and 11× on the sessions workload. Seven of eight exceeded 10× for redaction. On Linux, all eight pairs exceeded 14× for repeated rules. The results vary by platform, including the relative cost of launching Git. The tasks control captures work that needs no historical comparisons.

The [macOS samples](runtime-results.json) use macOS 26.7.3 ARM64 with CPython 3.12.13 and Apple Git 2.54.0. The [Linux samples](runtime-linux.json) use an isolated Alpine 3.22.8 ARM64 VM with three virtual CPUs, 2 GiB of RAM, a memory-backed filesystem, CPython 3.12.16 and Git 2.49.1. Both compare commit `8d23a7c` with the same optimized Python sources. Each report includes source fingerprints. Fixture creation, import and the initial comparisons are outside the timings. The OS file cache can be warm. Compare versions within a given environment.

- **Tasks** uses 1,000 distinct work records at the current revision. This control has no historical comparisons or conflicting rules.
- **Revisions** adds a module in each of 160 successive commits, then changes eight of them in one commit. Each work record points to the commit that introduced its module. One recent-history walk and five comparisons replace 160 ancestry checks and 160 individual comparisons. All eight changed modules require review.
- **Sessions** opens 100 disjoint scopes on a linked branch one commit ahead of the reader. One ancestry lookup serves the whole read. All 100 different-revision warnings remain.
- **Rules** imports 1,000 file-specific requirements with matching wording except for one opposite instruction. The engine keeps all 999 contradictory pairs and skips comparisons between agreeing records.
- **Redaction** adds a private term matching a directory after 160 records mention files inside it. The fragments left by masking take one Git ignore check, down from 160. All 160 affected records need review.
- **Generated** adds 4,000 untracked files in an excluded directory alongside the 1,000 tasks. The harness checks that neither the private term nor the generated paths appear in the respective exports.

These are synthetic workloads. Gains depend on the cost of starting Git, the distribution of revisions and how much work can be shared. Distinct old anchors outside the recent-history window still need separate checks. A history containing many actual conflicts still has to produce each warning. CI checks correctness and query counts. It has no wall-clock threshold.

To repeat the comparison from a clone containing the original commit, use the locked environment below and a fresh directory for the baseline. The script runs code from both trees. Use only sources you trust.

```sh
baseline=$(mktemp -d)
git archive 8d23a7cb6134ef052140ba55815462557fcbd653 src/continuity | tar -x -C "$baseline"
uv run --frozen python benchmark/runtime.py --baseline "$baseline" --pairs 8
```

For one workload, append `--case` followed by `revisions`, `sessions`, `redaction`, `rules`, `generated` or `tasks`. On Windows, pass the path of a separate checkout of the original commit to `--baseline`.

## Reproduce

Run from a clean trusted checkout with Git on PATH. Clear any personal redaction settings for these **synthetic** runs. The harness creates temporary repositories, private databases and child Python processes. It needs no service, credentials or model weights.

```sh
uv sync --frozen --python 3.12
uv run --frozen python benchmark/run.py --check
uv run --frozen python benchmark/run.py --extended --check
uv run --frozen python benchmark/long_run.py --check
uv run --frozen python benchmark/reasoning/compare.py --check
uv run --frozen python benchmark/scale.py --records 400
uv run --frozen python benchmark/scale.py --records 1000
```

Use `--json` to print the full report. To inspect one Gatehouse limit, use `uv run --frozen python benchmark/run.py --extended --budget 384 --json`. The `--check` option compares the entire decoded report with the stored measurements. Investigate a difference before refreshing data. A change to Git output, the fixture source, formatting, the reader or ranking may affect results.

All token figures use the ceiling of complete UTF-8 bytes divided by four, counted separately per payload. They include framing and the final newline where present. They do not measure a provider tokenizer, money saved, accuracy of generated code, real-world recall, recording effort or wall-clock productivity. The two projects are deliberately small and related to the development process. Independent projects and human review are needed for broader conclusions.
