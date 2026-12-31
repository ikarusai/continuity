# Candidate verification

The 197-test counts and coverage below describe the original local 0.2.0rc2 candidate before the CLI encoding fix. The [test sources](../tests) and [CI workflow](../.github/workflows/ci.yml) are available for independent verification. The [hosted run for 06b89fe](https://github.com/ikarusai/continuity/actions/runs/52892089515) passed macOS and Ubuntu on Python 3.11–3.14 and the audit job. The overall workflow failed on Windows. No live provider testing or registry publication is claimed.

## Compatibility

| Environment | Scope |
| --- | --- |
| macOS 26.7.3, Apple Silicon, Git 2.54.0 | All 197 tests passed on each of CPython 3.11.15, 3.12.13, 3.13.18 and 3.14.10. The combined statement and branch coverage score was 94% on 3.12.13, the reference for browser checks, timing comparisons and builds. |
| Alpine Linux 3.22.8, aarch64, Git 2.49.1, Python 3.12.16 | All 197 tests passed in an isolated VM without network access or shared folders. Git ran without optional hook templates. Both Gatehouse variants, Switchyard, the 1,000-record check and the full retrieval and reasoning replay passed. Elapsed times in the new report come from macOS. |
| Windows | Installation instructions and a CI matrix are supplied. The initial Windows jobs failed on Python 3.11–3.14 in CLI and scoped-rule tests. The fix applies UTF-8 to redirected diagnostics and adds a regression test. See [current CI results](https://github.com/ikarusai/continuity/actions/workflows/ci.yml) for individual revisions. POSIX-only permission, hook and symlink tests have explicit platform guards. |
| Other Linux distributions, CPU architectures and browser engines | Not independently tested. Git 2.36 is the intended lower bound, with newer versions used for the recorded runs. |

## Test scope

The Python suite covers reducer behavior, authority and dependency transitions, deterministic budgeting, schema validation, Git anchors, linked worktrees, stale byte changes, staged content, contradictions, interrupted writes, concurrent writers, backups, recovery, migrations, verification and the CLI. The Gatehouse end-to-end path opens a separate process, observes a real failure, rejects unsupported completion and replays the repaired test.

The browser harness uses Chromium with Playwright and axe-core. It exercises desktop and mobile navigation, search, large histories, empty projects, offline behavior, escaping hostile content, keyboard controls, clipboard fallback, preview equality with CLI output and the resumed state. Automated accessibility rules cannot establish full accessibility or replace assistive technology testing.

The [before and after report](../benchmark/reasoning/README.md) covers the same 288 queries per revision plus rule intersections, Git observations, cited check reuse and earlier actions. The test suite separately checks ambiguous matches and missing prerequisites, evidence after a regression, worktree isolation, restricted child paths and mixed event histories.

The [synthetic benchmark reports](../benchmark/README.md) include all cases, failures and budget limits. A maintained manual note is included as a strong baseline. The results measure exact fact availability and check exits under a scripted reader. They cannot establish model quality or productivity.

The earlier 0.1.1 brief adapter was also exercised locally with a synthetic, matching-HEAD brief from the older read-only tool. Its imported closed work remained pending. Editing the anchored file raised review findings. The older implementation is optional and is absent from this repository.

## Security and packaging checks

- Ruff checks Python lint and formatting. Prettier checks browser source and QA scripts. The schema and documentation checks verify local links, version labels, Python example syntax and generated contracts.
- Bandit 1.9.4 reported zero medium or high severity issues. Six low-severity findings concern importing or using subprocesses in the Git adapter, explicit check runner and demo. All three use argument vectors. One low-severity finding classified the numeric `bytes_per_token` default of 4.0 as a password. No rule suppressions were added.
- The offline zizmor 1.34.0 auditor reported no workflow findings. The earlier candidate had separate pip-audit, npm audit and Gitleaks scans. The runtime dependency set remains empty. Repeat advisory and secret checks on the final release tree before distribution.
- The [build process](release.md) checks archive membership, licenses, checksums, source-to-wheel reconstruction and actual offline runs. Both installed forms exercise symptom retrieval, conflicting rules, observation changes, the resolution lifecycle and earlier checkpoint actions. The browser recordings use the project fixture and synthetic state only.

For a new candidate, run the [contributor checks](../CONTRIBUTING.md), [benchmark commands](../benchmark/README.md#reproduce) and [reference build](release.md#reference-build) from a fresh clone. Compare the working tree before and after. Treat changes to the tracked outputs as a review requirement.
