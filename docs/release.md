# Build and inspect a local candidate

The build scripts do not publish, create tags, configure remotes or sign files. Use a **trusted, clean Git checkout** and a new output directory. The build reads the committed tree through `git archive` and refuses tracked changes and untracked, non-ignored files. A generated Gatehouse repository inside the source tree counts as an untracked directory. Use a separate checkout for builds.

## Reference build

Use Git, uv 0.13.15 and CPython 3.12.13 for the reference environment. The development lockfile selects Hatchling 1.28.0. Installation of developer tools may require the network. The package build itself uses the local environment.

```sh
git status --short
git rev-parse HEAD
uv sync --frozen --python 3.12.13
uv run --frozen pytest -q
uv run --frozen python scripts/schemas.py --check
uv run --frozen python scripts/check_docs.py
uv run --frozen python scripts/demo_exports.py --check
uv run --frozen python scripts/build.py
uv run --frozen python scripts/verify_artifacts.py dist
uv run --frozen python scripts/build.py --out .out/second
```

On macOS or Linux compare the builds with `diff -r dist .out/second`. In PowerShell compare `Get-Content dist/SHA256SUMS` with `Get-Content .out/second/SHA256SUMS` using `Compare-Object`. Verify both directories using the script. It rejects unexpected entries. The script **executes the supplied software** in temporary directories. Use it only for builds you trust. For a download, check the manifest and its source first using the [installation guide](install.md).

| Output for 0.2.0rc2 | Use |
| --- | --- |
| `ikarus_continuity_cli-0.2.0rc2-py3-none-any.whl` | Install the command in a Python environment. |
| `ikarus_continuity_cli-0.2.0rc2.tar.gz` | Inspect the source distribution, documentation, contracts and fixtures. |
| `continuity-0.2.0rc2.pyz` | Run without installing a Python package. Supply Python and Git. |
| `gatehouse-demo-0.2.0rc2.zip` | Extract the app, examples and demo guide, then create the synthetic Git repository locally. |
| `continuity-0.2.0rc2-demo.mp4` | Watch the recorded failure and recovery. |
| `SHA256SUMS` | Compare SHA-256 digests for all five files. |

The [build script](../scripts/build.py) accepts only approved source locations and rejects links, private state and selected sensitive file types. It verifies tracked content against the source archive and package code against the wheel, checks license files, fixes archive ZIP metadata and sets `SOURCE_DATE_EPOCH=1704067200` and `PYTHONHASHSEED=0`. The date is a packaging constant. Record the actual Git revision separately.

The [artifact verifier](../scripts/verify_artifacts.py) checks the manifest, reconstructs the wheel from the source distribution outside Git, compares it byte for byte, checks the demo inventory and installs the wheel in a temporary environment with downloads disabled. It runs the wheel command and the zipapp independently through a failing check, handoff, dashboard, repair, strict status and doctor. Both installations also exercise symptom lookup, the resolved report, pending actions across checkpoints, conflicting bounds, shared proof and an edited Git observation. The zipapp is exercised using isolated Python without site packages.

Repeatability is measured for identical source bytes and the reference toolchain. Compression libraries, packaging tools or a different Python build can change bytes. A checksum proves a match to the given manifest. It does not prove publisher identity. The candidate is unsigned.

## Record the demo

The tracked screenshots and MP4 are build **inputs**. Rebuilding packages does not re-record them. Regenerating media creates new timestamps and may change timing, rendering or compression. Review recordings before committing them.

Install developer and browser dependencies as described in [Contributing](../CONTRIBUTING.md). Use macOS or Linux with the project environment at `.venv`, Chromium and a local FFmpeg supporting libx264.

```sh
uv run --frozen python scripts/demo_exports.py
node qa/browser.mjs --screenshots
node qa/tour.mjs
```

The recorder starts actual commands as child processes and displays their stdout in a local presentation window, with exit codes, headings and captions. It navigates the actual generated HTML, replays the deliberately failing test, applies the synthetic edit, reruns the checks and displays the resulting Git diff. The final screens show the failure's cause, confirmed resolution, evidence and the open documentation follow-up. It never connects to a provider. The video is silent. The [demo guide](../demo/README.md) provides a text walkthrough.

## Before a public release

- Review the [verification record](verification.md), platform gaps, [benchmarks](../benchmark/README.md) and all changed fixtures. Repeat CI on the intended hosting platform.
- Review the [license inventory](licenses.md), rights and attribution, artifact contents, secret scan, dependency advisories and [reporting channel](../SECURITY.md).
- Choose publication destinations, a support policy, a signing identity and the public security contact with the maintainer. Obtain explicit approval before creating a public repository, pushing any refs or distributing a release.
