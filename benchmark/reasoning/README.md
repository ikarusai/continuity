# Continuity before and after

**At a budget of 384 estimated tokens, complete Switchyard handoffs rose from 21/48 to 48/48.** Symptom-only queries gained the most, from 0/12 to 12/12. All 48 upgraded handoffs together used 18,254 estimated tokens, up from 18,152. That is about two extra estimated tokens per query. The same 12 tasks are queried four ways. These scores measure retrieval on known synthetic fixtures.

| Query at 384 | Both requirements / 12 | Decision / 12 | Prior failure / 12 | Correct check / 12 | Task / 12 | All six records / 12 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ID | 12 → 12 | 12 → 12 | 12 → 12 | 12 → 12 | 12 → 12 | 12 → 12 |
| Title | 12 → 12 | 12 → 12 | 12 → 12 | 12 → 12 | 6 → 12 | 6 → 12 |
| Reworded title | 10 → 12 | 7 → 12 | 7 → 12 | 11 → 12 | 3 → 12 | 3 → 12 |
| Symptom | 1 → 12 | 0 → 12 | 0 → 12 | 12 → 12 | 0 → 12 | 0 → 12 |

[Earlier retrieval results](before/recall.json) · [Upgraded retrieval results](after/recall.json) · [Queries](queries.json) · [Scorer](recall.py) · [How the implementation works](../../docs/reasoning.md)

## What changed in the handoff

The query “Workers can finish at the exact deadline when they should already be locked out.” names neither the task ID nor the comparison operator. In the earlier 384-token output, a check for the correct task appeared among other results. The upgraded handoff puts the failed check first, then the two deadline rules, the decision to use an exclusive upper bound, the previous equality mistake and the editor's claim. Compare the `examples_384.symptom` entries in the two retrieval reports.

## All six budgets

Each row covers 48 handoffs. A complete result requires the expected typed IDs and text for the task, both requirements, governing decision, previous failure and scoped check with the correct exit. A mention, a pointer to a check or a shortened attempt cannot stand in for a full record. The smaller set requires both requirements, the decision and the check.

| Estimated limit | Smaller set / 48 | Full prior failure / 48 | Complete / 48 | Total estimated tokens |
| ---: | ---: | ---: | ---: | ---: |
| 256 | 31 → 48 | 3 → 30 | 0 → 0 | 12,087 → 12,101 |
| 384 | 31 → 48 | 31 → 48 | 21 → 48 | 18,152 → 18,254 |
| 560 | 33 → 48 | 32 → 48 | 21 → 48 | 26,675 → 26,658 |
| 1,000 | 34 → 48 | 34 → 48 | 21 → 48 | 47,640 → 47,781 |
| 2,000 | 48 → 48 | 47 → 48 | 27 → 48 | 95,699 → 95,721 |
| 8,000 | 48 → 48 | 48 → 48 | 48 → 48 | 128,605 → 119,204 |

**The 256-token limit still matters.** Even selecting the right six items in advance would cost 269–318 estimated tokens with the upgraded renderer at the 384 setting. No 256-token handoff contained the complete task record. The smaller set survived every time. At 8,000, both versions could include every target. The unchanged diagnostic ranking experiment in the raw reports uses a separate scoring rule. It is excluded from these production results.

## Rules, observations and past work

The [direct probes](probes.py) ran the same developer actions in fresh local Git repositories. Each rule pair shared a topic and was linked to a task with an actual passing check.

| Values | Earlier finding and task | Upgraded finding and task |
| --- | --- | --- |
| `900 s` and `900 s` | Clear, verified | Clear, verified |
| `900 s` and `15 min` | Contradiction, verified | Clear, verified |
| `< 900 s` and `>= 900 s` | Clear, verified | Contradiction, blocked |
| `900 s` and `600 s` | Contradiction, verified | Contradiction, blocked |

In both blocked cases the task remains pending and the successful test exit is preserved. The constraints retain their actual values in the handoff.

| Other probe | Earlier | Upgraded |
| --- | --- | --- |
| Native fact and its dependent task flagged after an edit, dirty then committed | 0/2 | 2/2 |
| Correct native review behavior over all five snapshots | 3/5 | 5/5 |
| Earlier task's cited `run-5` after another task uses the same check | Missing despite zero omissions | Included alongside `run-8` |
| Failure after the scripted repair | Same report as before the fix | `failure-21` ties failed `run-19` to the cause, fix and passing `run-28` |
| Documentation action after an unrelated clock checkpoint | Missing despite zero omissions | Still open and exported |

The other three Git states were the original checkout, an unrelated commit and restored original content. None required review. Imported facts already detected the two changes. The Gatehouse repair now explicitly records and approves the known cause and fix. A passing test alone cannot tell the application what fixed a bug. The [lifecycle tests](../../tests/test_experience.py) exercise an unconfirmed pass, stale proof, a regression and manual reopening separately.

[Earlier probe data](before/probes.json) · [Upgraded probe data](after/probes.json) · [Resolution in the dashboard](../../docs/media/resolution.png)

## Original workflow benchmarks

The original [Gatehouse](../run.py) and [Switchyard](../long_run.py) readers look for exact text. They credit a verbatim failed approach retained in a short labeled excerpt. The stricter six-record measurement above requires the whole report.

| Workflow and limit | Earlier | Upgraded |
| --- | ---: | ---: |
| Short Gatehouse, 256, recovered requirements / 24 | 24 | 24 |
| Short Gatehouse, 256, decisions / 8 | 0 | 8 |
| Short Gatehouse, 256, repeated attempts | 7 | 0 |
| Longer Gatehouse, 256, recovered requirements / 24 | 21 | 24 |
| Longer Gatehouse, 256, decisions / 8 | 0 | 8 |
| Longer Gatehouse, 256, repeated attempts | 8 | 0 |
| Longer Gatehouse, 384, decisions / 8 | 5 | 8 |
| Longer Gatehouse, 560, estimated tokens across eight handoffs | 4,451 | 4,392 |
| Switchyard, 256, prior approaches by ID / 12 | 2 | 12 |
| Switchyard, 256, prior approaches by title / 12 | 0 | 12 |

The 256-token Gatehouse readings of test exits and checkpoint freshness stayed correct in all 16 cases. Repeated attempts are real replays triggered by a scripted reader. The results do not predict which edits a person or model would make. [Full workflow results and limitations](../README.md)

## Runtime cost

We compared the already optimized `93dfcfb` with the upgraded runtime on the same Mac. Each row pools the [first eight pairs](after/runtime.json) and [24 further pairs](after/runtime-repeat.json). The numbers are medians of 32 fresh CLI processes per version, per workload. The sign is the change in elapsed time. Negative values are faster.

| Original workload | Before, ms | After, ms | Time change | Git calls, before → after | Review findings |
| --- | ---: | ---: | ---: | ---: | ---: |
| 160 distinct revision anchors | 405.6 | 365.6 | −9.9% | 16 → 13 | 8 |
| 100 sessions | 258.6 | 256.1 | −1.0% | 12 → 12 | 100 |
| 160 redacted paths | 225.2 | 229.2 | +1.8% | 10 → 10 | 160 |
| 1,000 rules | 316.5 | 321.0 | +1.4% | 10 → 10 | 999 |
| Excluded generated files | 422.5 | 421.1 | −0.3% | 10 → 10 | 0 |
| 1,000 imported tasks | 325.3 | 323.7 | −0.5% | 10 → 10 | 0 |

The [unchanged runtime harness](../runtime.py) alternates the launch order, checks byte parity for status, plain context and JSON handoff, and verifies all timed handoffs. These controls use imported suggestions. Handoffs for reviewed tasks intentionally change. The Git counts come from an untimed status read. In the revision case, two tree comparisons replaced five. The other five workloads moved by less than 2% in either direction. Background load varied across runs, so small differences cannot establish a lasting speedup or slowdown. See the [original methodology](../README.md#runtime-comparison).

### Many paths observed at the same revision

The [paired scale reader](scale_pairs.py) ran the unchanged [scale harness](../scale.py) eight times per version at each size, alternating order. The rows below show medians in milliseconds. An empty commit moves HEAD, forcing comparison with the earlier revision while leaving the source unchanged. Each handoff used 797 estimated tokens. A subsequent edit flagged the expected single record in every trial.

| Records | Import, ms | Unchanged status, ms | Handoff after commit, ms | Tree comparisons | Handoff speedup |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 400 | 114.5 → 115.5 | 153 → 155 | 363.5 → 187 | 13 → 1 | 1.94× |
| 1,000 | 206 → 217 | 234 → 263 | 990 → 357 | 32 → 2 | 2.77× |

The largest improvement comes from batching the Git comparisons that an empty commit requires. The unchanged status path avoids those comparisons already. Its 1,000-record median was 29 ms slower on this run. Machine load changed during these trials. Use the [individual samples](scale.json) to inspect variation. These measurements include API work for each operation and exclude Python process startup and fixture creation. The six CLI workloads above include Python startup.

### Check against the original performance baseline

An independent [eight-pair replay](after/runtime-original.json) uses `8d23a7c`, the baseline that preceded the earlier runtime optimization. It shows the **cumulative** effect of that work and the four upgrades. Keep this comparison separate from the incremental measurements above.

| Workload | Earlier median, ms | Upgraded median, ms | Speedup |
| --- | ---: | ---: | ---: |
| Revisions | 5,293.1 | 318.7 | 16.61× |
| Sessions | 3,517.1 | 281.2 | 12.51× |
| Redaction | 3,553.5 | 291.2 | 12.20× |
| Rules | 1,981.0 | 264.1 | 7.50× |
| Generated files | 976.3 | 451.5 | 2.16× |
| Imported tasks | 298.5 | 257.8 | 1.16× |

All six controls produced identical status, context and handoff bytes within each paired run. Revision histories went from 330 Git processes to 13 on the instrumented read. These timing ratios describe those workloads on this machine. The ordinary task control improved by much less. Machine load differed between experiments. Compare timings only within the same run. The [original benchmark instructions](../README.md#runtime-comparison) use the historical baseline.

## Reproduce

The starting revision was `93dfcfb42f6d21273ec81540665733ba1ccf4ef2`. The implementation was measured at `e583a89b729ead55ef4d462d49607900a05f7855` on macOS with CPython 3.12.13. Both versions used the same three audit input files. Switchyard has 24 sessions, 193 events and 12 tasks. Each version produced 288 text handoffs, counting the full serialized UTF-8 length divided by four and rounded up. The queries were written with the tasks in view and used during development. The fixtures do not measure model reasoning, productivity, provider token usage or generalization to unseen projects.

From the root of a trusted Git checkout, run the following commands. The first prints the saved comparison. The second recreates the current retrieval and reasoning results in disposable projects, checks every case and verifies the totals. Timings are displayed from the saved samples. It ignores the interpreter and Git revision metadata when comparing reruns.

```sh
python3.12 -IB benchmark/reasoning/compare.py
python3.12 -IB benchmark/reasoning/compare.py --check
```

To repeat the baseline, use a local clone that contains the earlier commit. The scripts need the Git checkout to report its revision. These commands create a new temporary directory, leave the current checkout intact and use only synthetic data.

```sh
scratch=$(mktemp -d)
git clone --quiet --no-hardlinks . "$scratch/earlier"
git -C "$scratch/earlier" checkout --quiet --detach 93dfcfb42f6d21273ec81540665733ba1ccf4ef2
mkdir -p "$scratch/earlier/benchmark/reasoning"
cp benchmark/reasoning/recall.py benchmark/reasoning/probes.py benchmark/reasoning/queries.json "$scratch/earlier/benchmark/reasoning/"
python3.12 -IB "$scratch/earlier/benchmark/reasoning/probes.py" > "$scratch/probes.json"
python3.12 -IB "$scratch/earlier/benchmark/reasoning/recall.py" > "$scratch/recall.json"
diff -u benchmark/reasoning/before/probes.json "$scratch/probes.json"
diff -u benchmark/reasoning/before/recall.json "$scratch/recall.json"
```

Use the same earlier checkout for elapsed times. Run these sequentially, on an idle machine when possible. Every command creates disposable fixtures.

```sh
python3.12 -IB benchmark/reasoning/scale_pairs.py --baseline "$scratch/earlier" --pairs 8
uv run --frozen python benchmark/runtime.py --baseline "$scratch/earlier" --pairs 8
uv run --frozen python benchmark/runtime.py --baseline "$scratch/earlier" --pairs 24
```

An interpreter patch version change affects the `python` metadata in those diffs. The original workflow reports are at `93dfcfb:benchmark/results.json`, `93dfcfb:benchmark/extended.json` and `93dfcfb:benchmark/switchyard.json`. See the [workflow reproduction commands](../README.md#reproduce).
