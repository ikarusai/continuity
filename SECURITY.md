# Security and privacy

Continuity stores local development history and can run commands with the current user's privileges after explicit approval. Use a trusted Python installation, Git executable, PATH and local state directory. Review the project and its test code before authorizing a check.

## Reporting a problem

Use the project's private security advisory channel when available. For a private distribution, contact the maintainer who supplied the candidate through the same private channel. A public reporting address and hosted advisory workflow have not been set up for this local candidate.

Include the version, platform, minimal synthetic reproduction, expected behavior and impact. Remove personal information, access tokens, real project paths and customer data. Never attach a live database, backup, private handoff or unfiltered check log. Avoid public disclosure of an unpatched issue. If a credential was exposed, revoke or rotate it through its issuer and follow your organization's incident process.

## Trust boundaries

| Input | Treatment |
| --- | --- |
| Repository text and files | Never parsed as command plans. Continuity requests Git metadata, fingerprints visible changes and never stages or overwrites project files during normal operation. The explicit demo edits a new synthetic fixture. |
| Imported brief | Size-limited data with type, dependency, path and commit checks. Unknown command fields are ignored. Suggestions require review. Imported completion flags cannot close work. |
| Agent and developer actions | The CLI records declared authority. `--developer`, `review`, `relink` and `--yes` are explicit trust decisions. An agent with unrestricted shell access as your user can assert those flags or edit local state. Apply permissions in the host. |
| Output and notes | Untrusted text, including command output. Detection of some injection phrases is a secondary precaution. Unknown or disguised instructions can survive. No content is automatically executed or sent to a model. |
| Storage | Plaintext SQLite, local snapshots and backups outside the checkout. Owner-only permissions on POSIX, inherited user ACLs on Windows. Protect the account and disk. The event chain detects corruption but does not authenticate an author. |
| Dashboard | A standalone read-only HTML file with a restrictive content security policy, escaped data and local script and style hashes. It makes no application network requests. Opening it uses your configured browser and extensions. The copy action writes to your clipboard. |

### Checks are programs

`check add` records a local executable, arguments, timeout and capture preference in the current worktree's private registry. A registration does not authorize a future run. Check the name, executable location, binary digest and arguments with `verify --dry-run`. Home paths may be masked. If arguments are hidden, review the original registration separately. Remove and register a new check if in doubt.

- Each invocation requires a terminal confirmation or explicit `--yes`. A digest binds the reviewed command plan to the operation. Use `--at` when scripting against a specific event revision.
- Continuity runs an argument vector with standard input closed, a reduced environment, a timeout and [Python subprocess shell execution disabled](https://docs.python.org/3/library/subprocess.html#security-considerations). Windows batch scripts are refused. An explicitly selected interpreter can still run arbitrary code.
- The executable fingerprint covers the executable itself. Imported modules, shell scripts passed to an interpreter, project test discovery, system libraries, external tools, ignored inputs and filesystem races remain outside that guarantee.
- A check can modify files, access the network, read credentials from disk or leave child processes behind. POSIX timeout handling targets a process group. Windows terminates the immediate process. Use a disposable isolated environment with restricted credentials and network access for unfamiliar code.
- Default output capture keeps a SHA-256 digest and counters. Opting in to `--capture` may retain up to 600 characters of scrubbed output when the stream is at most 4 KiB. Larger output is omitted. Avoid secrets in argv, files or output. Command histories and OS process listings may record arguments independently.

Git operations use fixed argument vectors, disable hooks and filesystem monitoring, turn off configured content filters for status, disable optional locks and lazy network fetches, and avoid external diffs and submodule traversal. These measures cannot secure an untrusted Git executable, hostile OS account, malicious local configuration or a vulnerable Git installation. Keep dependencies patched and inspect unfamiliar repositories in isolation.

## Redaction and exclusions

The application has no telemetry, hosted API call, update check or automatic upload. Installation and development tools can download dependencies. Browser, editor, clipboard synchronization, check commands and optional host extensions have their own behavior.

- Set a project exclusion with `continuity exclude "private/*"`. Globs are case-insensitive. A basename pattern applies to matching components at any depth. Patterns are additive. There is no automatic re-inclusion of previously restricted paths.
- Structured file references are filtered against Git ignore rules and [built-in sensitive names](src/continuity/privacy.py), including common credential stores, environment files and private keys. Quoted and common unquoted file mentions are filtered on a best-effort basis. A restricted tracked edit blocks verification.
- The filter recognizes common credentials, marked assignments, authorization and cookie headers, private key blocks, URLs, email addresses, many phone and card numbers, IP addresses and home directories. Sensitive assignments can hide the rest of a line. Use short, separate factual notes.
- Set `CONTINUITY_REDACT_FILE` to an absolute path to a private, single-link UTF-8 file **outside the working tree**. Supply one literal phrase per line, 3–512 characters each, at most 128 entries and 64 KiB total. Matching is case-insensitive. Apply the same environment on every invocation. A term matching a structural ID can prevent export to preserve referential integrity. Choose opaque task and check IDs.
- Plain names, uncommon identifiers, encoded secrets, unusual paths and indirect identifying details can escape heuristics. Even hashes may reveal equality or allow guessing a low-entropy value. Do not use real sensitive material in examples. Manually review every handoff before sharing.

Export files are created exclusively. Existing files and links cannot be overwritten by that operation. Use a trusted private destination directory. Dashboard snapshots and status JSON contain substantially more history than a bounded handoff. New exclusions do not retroactively remove data from existing local events, backups, screenshots, previously copied content or existing exports. See [retention and recovery](docs/state.md#retention).
