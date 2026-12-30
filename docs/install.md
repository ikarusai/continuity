# Install and run

The CLI requires **Python 3.11 or newer** and **Git 2.36 or newer** on PATH. Use a trusted Git installation and a local filesystem. For exact systems exercised, see the [verification record](verification.md). The candidate is prepared locally. No package registry or public download is needed.

## Run one file

Check the supplied `SHA256SUMS` against the candidate you received. A checksum detects a different file. Verify who supplied the manifest independently.

| Platform | Check | Run |
| --- | --- | --- |
| macOS | `shasum -a 256 -c SHA256SUMS` | `python3 continuity-0.2.0rc2.pyz --version` |
| Linux | `sha256sum -c SHA256SUMS` | `python3 continuity-0.2.0rc2.pyz --version` |
| Windows PowerShell | `Get-FileHash .\continuity-0.2.0rc2.pyz -Algorithm SHA256` | `py -3.12 .\continuity-0.2.0rc2.pyz --version` |

On Windows compare the displayed hash with the corresponding manifest entry. Select a supported Python version installed on your machine. Git for Windows should be available to native processes. For installations where `python3` resolves to an older system Python, substitute a current interpreter, such as `python3.12`. The zipapp includes the dashboard and demo. It runs without downloading Python packages.

## Install the command from a wheel

On macOS and Linux, from the candidate folder, create an isolated environment and activate it.

```sh
python3 -m venv "$HOME/.venvs/continuity"
. "$HOME/.venvs/continuity/bin/activate"
python -m pip install --no-index --no-deps ./ikarus_continuity_cli-0.2.0rc2-py3-none-any.whl
continuity --version
```

On Windows use PowerShell. The following commands work without activating a script or changing PowerShell policy.

```powershell
py -3.12 -m venv "$HOME\.venvs\continuity"
& "$HOME\.venvs\continuity\Scripts\python.exe" -m pip install --no-index --no-deps .\ikarus_continuity_cli-0.2.0rc2-py3-none-any.whl
& "$HOME\.venvs\continuity\Scripts\continuity.exe" --version
```

Use the full executable path in place of `continuity` or put that environment's Scripts folder on your current session's PATH. A command named `continuity` from another package can shadow this one. Check `continuity --version` and the resolved executable before use.

## Install from source

With [uv](https://docs.astral.sh/uv/), run `uv tool install .` in a trusted source checkout. Alternatively, activate a virtual environment and run `python -m pip install .`. Building from source can download the build backend. For development use `uv sync --frozen` and `uv run continuity --help`.

Use `continuity --repo PATH init` once per repository. A directory inside a checkout also works. An initial commit is optional. Worktrees that share a Git common directory share project events. Check registration is per worktree.

## Remove or move

Uninstall from the environment that supplied the command with `python -m pip uninstall ikarus-continuity-cli` or `uv tool uninstall ikarus-continuity-cli`. This leaves local memory intact. Review the [state location and recovery guide](state.md) before moving a checkout or deleting data. A copy of a repository on a different path or disk may have a different project identity.
