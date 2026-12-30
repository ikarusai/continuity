# Candidate verification

This record covers local checks on the standalone 0.2.0rc1 candidate. The [test sources](../tests) and [CI workflow](../.github/workflows/ci.yml) are available for independent verification. No hosted CI run, live provider integration, Windows result or registry publication is claimed.

## Compatibility

| Environment | Scope |
| --- | --- |
| macOS 26.7.3, Apple Silicon, Git 2.54.0 | Python 3.11, 3.12, 3.13 and 3.14 suite. Python 3.12.13 is the reference for the browser checks, benchmarks and package builds. |
| Alpine Linux 3.22.8, aarch64, Git 2.49.1, Python 3.12.16 | Isolated local VM, no network or host shared filesystem. The Python suite and all three benchmark reports were checked with Alpine packages. |
| Windows | Installation instructions and a CI matrix are supplied. Native execution has not been verified. POSIX-only permission, hook and symlink tests have explicit platform guards. |
| Other Linux distributions, CPU architectures and browser engines | Not independently tested. Git 2.36 is the intended lower bound, with newer versions used for the recorded runs. |

## Test scope

The Python suite covers reducer behavior, authority and dependency transitions, deterministic budgeting, schema validation, Git anchors, linked worktrees, stale byte changes, staged content, contradictions, interrupted writes, concurrent writers, backups, recovery, migrations, verification and the CLI. The Gatehouse end-to-end path opens a separate process, observes a real failure, rejects unsupported completion and replays the repaired test.

The browser harness uses Chromium with Playwright and axe-core. It exercises desktop and mobile navigation, search, large histories, empty projects, offline behavior, escaping hostile content, keyboard controls, clipboard fallback, preview equality with CLI output and the resumed state. Automated accessibility rules cannot establish full accessibility or replace assistive technology testing.

The [synthetic benchmark reports](../benchmark/README.md) include all cases, failures and budget limits. A maintained manual note is included as a strong baseline. The results measure exact fact availability and check exits under a scripted reader. They cannot establish model quality or productivity.

The earlier 0.1.1 brief adapter was also exercised locally with a synthetic, matching-HEAD brief from the older read-only tool. Its imported closed work remained pending. Editing the anchored file raised review findings. The older implementation is optional and is absent from this repository.

## Security and packaging checks

- Ruff checks Python lint and formatting. Prettier checks browser source and QA scripts. The schema and documentation checks verify local links, version labels, Python example syntax and generated contracts.
- Bandit 1.9.4 reported zero medium or high severity issues. Six low-severity findings concern importing or using subprocesses in the Git adapter, explicit check runner and demo. All three use argument vectors. One low-severity finding classified the numeric `bytes_per_token` default of 4.0 as a password. No rule suppressions were added.
- The offline zizmor 1.34.0 auditor reported no workflow findings. pip-audit 2.10.1 found no known vulnerabilities across 19 locked Python dependency versions, including both conditional rpds-py versions and the Windows dependency. npm audit found none for the browser tooling. Gitleaks 8.30.1 reported no secrets in the candidate source. Advisory results are point-in-time observations. A successful scan cannot guarantee the absence of vulnerabilities or sensitive data.
- The [build process](release.md) checks archive membership, licenses, checksums, source-to-wheel reconstruction and actual offline runs. The browser recordings use the project fixture and synthetic state only.

For a new candidate, run the [contributor checks](../CONTRIBUTING.md), [benchmark commands](../benchmark/README.md#reproduce) and [reference build](release.md#reference-build) from a fresh clone. Compare the working tree before and after. Treat changes to the tracked outputs as a review requirement.
