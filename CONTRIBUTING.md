# Contributing to Continuity

Start with a small reproducible problem. A helpful report includes the project version, OS, Git and Python versions, the intended outcome and a minimal **synthetic** repository. For sensitive issues use the [private reporting process](SECURITY.md).

## Local development

Use Python 3.11–3.14, Git 2.36+ and [uv](https://docs.astral.sh/uv/). Python 3.12 is the reference build environment. Dashboard development also needs Node.js 24+ and npm. The runtime has no third-party Python dependencies.

```sh
uv sync --frozen --python 3.12
uv run --frozen pytest -q
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen python scripts/schemas.py --check
uv run --frozen python scripts/demo_exports.py --check
uv run --frozen python scripts/check_docs.py
```

To run the browser suite, install the pinned developer packages and Chromium headless shell.

```sh
npm --prefix qa ci --ignore-scripts
npm --prefix qa exec -- playwright install chromium --only-shell
npm --prefix qa run format
npm --prefix qa test
```

On a minimal Linux machine you may need the browser's system dependencies. Inspect the [CI workflow](.github/workflows/ci.yml) before installing them. The browser harness uses the project virtual environment or the absolute interpreter in `CONTINUITY_PYTHON`. It checks desktop and mobile navigation, the handoff preview, search, static rendering, accessibility rules and unexpected requests.

## Changes and review

- Keep CLI parsing, browser presentation and state transitions separate. Read the [architecture](docs/architecture.md) and [state contract](docs/state.md) before changing persistence.
- For a bug, add a regression test that demonstrates the original failure. Use temporary checkouts and isolated state. Never use a real ledger, customer project, credential or transcript as a fixture.
- Preserve evidence provenance. A new import or extension must not register commands, silently promote claims or bypass current redaction.
- Changes to stored data need a version plan, migration and recovery tests. Update `scripts/schemas.py` and generate contracts with `uv run --frozen python scripts/schemas.py`. Explain compatibility impact.
- Changes to ranking, serialization or fixtures should include the [benchmark comparison](benchmark/README.md). Inspect changed rows, document regressions and keep the raw results reproducible. The goal is useful handoffs across tasks.
- For browser changes, review keyboard and small-screen behavior. Regenerate screenshots with `node qa/browser.mjs --screenshots`. See the [recording instructions](docs/release.md#record-the-demo) before changing the video.
- Keep new dependencies justified, pinned where applicable and reviewed for licensing and security. Update the [dependency review](docs/licenses.md) with any distribution changes.

Submit focused patches or pull requests when a contribution channel is available. Describe the user-visible change, validation performed, known limitations and migration steps. Do not include local state, generated packages, environments or unrelated file changes. Follow the [code of conduct](CODE_OF_CONDUCT.md).

Contribute only work you are authorized to share under [Apache-2.0](LICENSE). Retain required third-party notices and identify source and license for any proposed external material. Publishing packages, creating a public repository and issuing releases require explicit maintainer approval.
