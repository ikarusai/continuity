"""Command-line adapter. All state transitions live in the engine."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import uuid
from pathlib import Path

from . import __version__
from .adapters import ADAPTERS
from .base import Error, Json, canonical, digest, write_new
from .project import Project
from .state import KINDS, PROGRESS


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="continuity",
        description="Carry Git-grounded project memory between coding sessions.",
        epilog="Start with init, record an explicit requirement, then run status. All data stays local.",
        allow_abbrev=False,
    )
    root.add_argument("--version", action="version", version=f"continuity {__version__}")
    root.add_argument("--repo", default=".", help="checkout root or a directory inside it")
    commands = root.add_subparsers(dest="command", required=True)

    def cmd(name, description, *, sub=commands, json_out=True, versioned=False, confirm=False):
        p = sub.add_parser(name, help=description, description=description, allow_abbrev=False)
        if json_out:
            p.add_argument("--json", action="store_true", help="emit one JSON value")
        if versioned:
            p.add_argument("--at", type=int, help="require this project event number")
        if confirm:
            p.add_argument("--yes", action="store_true", help="explicitly approve this operation")
        return p

    def paths(p):
        p.add_argument("--path", action="append", default=[], help="repo-relative path, repeatable")

    def focus(p):
        p.add_argument("--task", default="Continue open work", help="task or search terms")
        p.add_argument("--budget", type=int, help="maximum estimated tokens including formatting")
        p.add_argument("--output", "-o", type=Path, help="create a new file without overwriting")

    p = cmd(
        "demo",
        "Create or resume a synthetic Git repository. Start and finish run fixture checks",
        confirm=True,
        json_out=False,
    )
    p.add_argument("action", choices=["start", "resume", "finish"])
    p.add_argument("directory", type=Path)
    cmd("init", "Initialize local state for this Git project")
    p = cmd(
        "record",
        "Record a task or memory. Policy is a suggestion unless --developer is used",
        versioned=True,
    )
    p.add_argument("id")
    p.add_argument("kind", choices=KINDS)
    p.add_argument("text")
    p.add_argument("--developer", action="store_true", help="assert explicit developer authority")
    p.add_argument("--topic", default="", help="shared decision key for conflict detection")
    p.add_argument("--value", default="", help="topic choice or numeric bound such as '< 15 min'")
    p.add_argument("--scope", default="", help="compare this topic only within a named scope")
    p.add_argument(
        "--observe",
        action=argparse.BooleanOptionalAction,
        help="track Git changes to the named paths (default for dependencies with paths)",
    )
    p.add_argument("--evidence", help="also bind the observation to a current passing run")
    p.add_argument("--why", default="", help="required for a decision")
    p.add_argument("--reject", action="append", default=[], help="rejected alternative, repeatable")
    p.add_argument("--depends-on", action="append", default=[], help="prerequisite ID, repeatable")
    p.add_argument("--supersedes", help="active ID replaced by this developer record")
    paths(p)
    p = cmd(
        "review", "Accept or dismiss one suggestion as a developer", versioned=True, confirm=True
    )
    p.add_argument("id")
    p.add_argument("action", choices=["accept", "dismiss"])
    p.add_argument("--supersedes")
    p = cmd("relink", "Replace prerequisites after developer review", versioned=True, confirm=True)
    p.add_argument("id")
    p.add_argument("--why", required=True)
    choice = p.add_mutually_exclusive_group(required=True)
    choice.add_argument("--depends-on", action="append", default=[])
    choice.add_argument("--none", action="store_true", help="explicitly clear prerequisites")
    p = cmd(
        "reanchor",
        "Recheck an implementation observation at the current revision",
        versioned=True,
        confirm=True,
    )
    p.add_argument("id")
    p.add_argument("--why", required=True)
    p.add_argument("--evidence", help="current passing run")
    paths(p)
    p = cmd(
        "task",
        "Update progress. Verified requires a passing run linked to this task",
        versioned=True,
    )
    p.add_argument("id")
    p.add_argument("status", choices=PROGRESS)
    p.add_argument("--evidence", help="run ID from verify --task ID")
    p.add_argument("--note", default="")
    p = cmd("failure", "Remember a failed approach and what happened", versioned=True)
    p.add_argument("error")
    p.add_argument("--attempt", required=True)
    p.add_argument("--outcome", required=True)
    p.add_argument("--task")
    p.add_argument("--run", help="link the observed failed run for this task")
    paths(p)
    for name in ("resolve", "reopen"):
        p = cmd(
            name,
            name.capitalize() + " a reported failure or pending action",
            versioned=True,
            confirm=True,
        )
        p.add_argument("id", help="failure-N or action-N-M from status")
        p.add_argument("--why", required=True, help="describe the fix or reason for reopening")
        if name == "resolve":
            p.add_argument("--cause", default="", help="cause of the reported failure")
            p.add_argument("--evidence", help="later passing run covering the failed checks")
    sessions = cmd(
        "session", "Declare or close an agent's editing scope", json_out=False
    ).add_subparsers(dest="action", required=True)
    p = cmd("start", "Declare an active worktree session", sub=sessions, versioned=True)
    p.add_argument("id")
    p.add_argument("--agent", required=True)
    paths(p)
    p = cmd("end", "Close an active session", sub=sessions)
    p.add_argument("id")
    p.add_argument(
        "--other-worktree", action="store_true", help="explicitly close a linked session"
    )
    p = cmd(
        "checkpoint",
        "Capture Git, verified milestones, open work and current tests",
        versioned=True,
    )
    p.add_argument("--session")
    p.add_argument("--task", help="associate this checkpoint and its pending actions with a task")
    p.add_argument("--note", default="", help="reported context, never proof of completion")
    p.add_argument("--pending", action="append", default=[])
    p.add_argument("--milestone", action="append", default=[], help="verified task ID, repeatable")
    paths(p)
    p = cmd("status", "Inspect progress, blockers, overlapping sessions and stale evidence")
    p.add_argument("--strict", action="store_true", help="exit 1 on any review finding")
    p = cmd("history", "Inspect the event timeline or a record's history")
    p.add_argument("--id", help="restrict to a subject ID")
    p.add_argument("--limit", type=int, default=30)
    for name in ("context", "handoff"):
        p = cmd(
            name,
            "Compile a bounded task bundle" if name == "context" else "Export a portable handoff",
        )
        focus(p)
        p.add_argument("--bytes-per-token", type=float, help="override UTF-8 byte estimate")
        if name == "handoff":
            p.add_argument("--to", choices=sorted(ADAPTERS), default="generic")
    p = cmd("dashboard", "Write a private, interactive offline HTML snapshot", json_out=False)
    focus(p)
    p.add_argument("--open", action="store_true", help="also open in the default browser")
    group = cmd("check", "Manage local, worktree-specific commands", json_out=False).add_subparsers(
        dest="action", required=True
    )
    p = cmd("add", "Register a command without running it. Put -- PROGRAM ARG ... last", sub=group)
    p.add_argument("name")
    p.add_argument("--timeout", type=int, default=120, help="seconds, 1-3600")
    p.add_argument("--capture", action="store_true", help="keep a short scrubbed output excerpt")
    p.add_argument("--replace", action="store_true", help="change a registered command")
    p = cmd("remove", "Remove a registered check", sub=group)
    p.add_argument("name")
    cmd("list", "Preview registered checks", sub=group)
    p = cmd(
        "verify",
        "Replay local checks. Each invocation requires approval",
        versioned=True,
        confirm=True,
    )
    p.add_argument("names", nargs="*", help="check names, default all")
    p.add_argument("--task", help="link this run to one task ID")
    p.add_argument("--dry-run", action="store_true", help="preview commands only")
    p = cmd("doctor", "Inspect storage integrity, staleness and integration readiness")
    p.add_argument(
        "--state-dir", action="store_true", help="show only the private local state directory"
    )
    p = cmd("config", "View or set the default token budget and estimate")
    p.add_argument("--budget", type=int)
    p.add_argument("--bytes-per-token", type=float)
    p = cmd("exclude", "Restrict a relative path or glob in future captures and exports")
    p.add_argument("pattern")
    p = cmd(
        "import-brief", "Import 0.1.1 brief JSON as suggestions only", versioned=True, confirm=True
    )
    p.add_argument("file", type=Path)
    p = cmd("backup", "Create a private data-only backup, or list local backups")
    p.add_argument("--list", action="store_true")
    p = cmd(
        "recover", "Recover validated local events and revoke check registrations", confirm=True
    )
    p.add_argument("id")
    cmd("migrate", "Back up and migrate old local state", confirm=True)
    return root


def format_status(view: Json) -> str:
    git = view["git"]
    head = (git["head"] or "unborn")[:10]
    lines = [
        f"{view['project_name']}  {git['branch']} @ {head}  ·  event {view['revision']}  ·  {len(git['files'])} changed",
        "  ".join(f"{n} {status}" for status, n in view["tasks"].items()),
    ]
    for issue in view["reviews"]:
        detail = " ".join([*issue["ids"], *issue["paths"]])
        lines.append(f"! {issue['code']}  {issue['message']}  {detail}".rstrip())
    for row in view["records"]:
        if row["state"] != "active":
            continue
        label = row["status"] or row["authority"]
        evidence = f" [{row['evidence']}]" if row["evidence"] else ""
        rule = ""
        if row["topic"]:
            scope = "/" + row["scope"] if row.get("scope") else ""
            rule = f"  [{row['topic']}{scope} {row['value']}]"
        lines.append(f"  {label:10} {row['kind']} {row['id']}  {row['text']}{rule}{evidence}")
    for run in view["runs"]:
        if run["latest"] or run["task_latest"]:
            stale = " (stale)" if run["stale"] else ""
            task = f" [{run['task']}]" if run["task"] else ""
            lines.append(
                f"  {run['id']}{task}  {run['outcome']}{stale}  "
                + " ".join(c["name"] for c in run["checks"])
            )
    for session in view["sessions"]:
        if not session["ended"]:
            lines.append(
                f"  session {session['id']}  {session['agent']}  " + " ".join(session["paths"])
            )
    for failure in view["failures"]:
        if failure["worktree"] == view["worktree"]:
            lines.append(f"  {failure['id']}  {failure['status']}  {failure['error']}")
            if resolution := failure["resolution"]:
                proof = resolution["evidence"] or "developer review"
                lines.append(f"    {resolution['why']} [{proof}]")
    for action in view.get("actions", []):
        if action["worktree"] == view["worktree"] and action["status"] != "resolved":
            lines.append(f"  {action['id']}  {action['status']}  {action['text']}")
    for row in reversed(view["checkpoints"]):
        if row["worktree"] == view["worktree"]:
            lines.append(f"  checkpoint {row['seq']}  {row['note']}".rstrip())
            break
    if not view["records"]:
        lines.append("No records yet. Add a requirement or task with continuity record.")
    return "\n".join(lines)


def _emit(value, args, text: str | None = None) -> None:
    if getattr(args, "json", False):
        print(canonical(value))
    elif text is not None:
        print(text)
    elif isinstance(value, dict) and "type" in value:
        print(f"Recorded {value['type']} · event {value['seq']}")
    else:
        print(json.dumps(value, indent=2, ensure_ascii=False))


def _export(args, project: Project) -> int:
    if args.command == "dashboard":
        import webbrowser

        from .dashboard import render

        output = args.output or project.store.directory / f"dashboard-{uuid.uuid4().hex[:10]}.html"
        payload = render(project, task=args.task, budget=args.budget)
    else:
        from .adapters import ByteEstimate

        output = args.output
        counter = ByteEstimate(args.bytes_per_token) if args.bytes_per_token is not None else None
        bundle = project.bundle(
            args.task,
            budget=args.budget,
            target=getattr(args, "to", "generic"),
            as_json=args.json,
            counter=counter,
        )
        payload = bundle.text
        print(
            f"{bundle.tokens} tokens ({bundle.document['meter']['kind']}) · {bundle.document['omitted']} omitted",
            file=sys.stderr,
        )
    if output:
        write_new(output, payload.encode())
        uri = output.expanduser().resolve().as_uri()
        print(uri)
        if getattr(args, "open", False):
            webbrowser.open(uri)
    else:
        sys.stdout.write(payload)
    return 0


def _run_checks(a, p: Project) -> int:
    if a.command == "check" and a.action == "add":
        row = p.register(a.name, a.argv, timeout=a.timeout, capture=a.capture, replace=a.replace)
        _emit(row, a, f"Registered {a.name}. Review with continuity verify --dry-run.")
        return 0
    if a.command == "check" and a.action == "remove":
        p.remove_check(a.name)
        _emit({"removed": a.name}, a)
        return 0
    plan = p.plan(getattr(a, "names", []))
    preview = p.preview(plan)
    if a.command == "check" or a.dry_run:
        _emit(preview, a)
        return 0
    approved = a.yes
    if not approved and sys.stdin.isatty() and not a.json:
        if any(row["masked_arguments"] for row in preview.values()):
            raise Error(
                "Cannot show all arguments safely. Review the original registration before using --yes."
            )
        print(json.dumps(preview, ensure_ascii=False, indent=2), file=sys.stderr)
        print(
            "Checks run with your account's permissions. Run these commands here? [y/N] ",
            end="",
            file=sys.stderr,
            flush=True,
        )
        approved = sys.stdin.readline().strip().lower() in {"y", "yes"}
    if not approved:
        raise Error(
            "No checks run. Inspect verify --dry-run, then pass --yes to authorize this invocation."
        )
    result = p.verify(
        a.names, task=a.task, approved=True, expected=a.at, plan_digest=digest(canonical(plan))
    )
    lines = [f"{result['run']}  {result['outcome']}"]
    if prior := result["previous"]:
        lines.append(
            f"Previous {prior['id']} {prior['outcome']} · same tree {prior['same_tree']} · same output {prior['same_output']}"
        )
    for check in result["results"]:
        lines.append(
            f"  {check['name']}  {check['outcome']}  exit {check['exit']}  {check['elapsed_ms']} ms"
        )
        if check["excerpt"]:
            lines.append("  " + check["excerpt"])
    _emit(result, a, "\n".join(lines))
    return int(result["outcome"] != "passed")


def dispatch(a) -> int:
    if a.command == "demo":
        from .example import run

        sample, message = run(a.action, a.directory, a.yes)
        if message:
            print(message)
        if a.action == "resume":
            print(sample.bundle("Fix session expiry", target="codex", budget=1000).text, end="")
        else:
            print(format_status(sample.status()))
        return 0
    p = Project(a.repo)
    match a.command:
        case "init":
            created = p.store.init()
            _emit(
                {"created": created, "worktree": p.git.worktree},
                a,
                "Initialized local project memory."
                if created
                else "Project memory is already initialized.",
            )
        case "status":
            view = p.status()
            _emit(view, a, format_status(view))
            return int(a.strict and bool(view["reviews"]))
        case "doctor":
            if a.state_dir:
                path = str(p.store.directory)
                _emit({"state_directory": path}, a, path)
                return 0
            report = p.doctor()
            _emit(report, a)
            return int(bool(report["reviews"]))
        case "history":
            if not 1 <= a.limit <= 10000:
                raise Error("History limit must be between 1 and 10000.")
            rows = [item for item in p.status()["timeline"] if not a.id or item["subject"] == a.id][
                -a.limit :
            ]
            _emit(
                rows,
                a,
                "\n".join(
                    f"{r['seq']:5}  {r['time']}  {r['type']}  {r['subject']}  {r['detail']}"
                    for r in rows
                ),
            )
        case "context" | "handoff" | "dashboard":
            return _export(a, p)
        case "record":
            _emit(
                p.record(
                    a.id,
                    a.kind,
                    a.text,
                    paths=a.path,
                    developer=a.developer,
                    topic=a.topic,
                    value=a.value,
                    scope=a.scope,
                    observe=a.observe,
                    evidence=a.evidence,
                    why=a.why,
                    rejected=a.reject,
                    supersedes=a.supersedes,
                    depends_on=a.depends_on,
                    expected=a.at,
                ),
                a,
            )
        case "review":
            _emit(
                p.review(a.id, a.action, supersedes=a.supersedes, approved=a.yes, expected=a.at), a
            )
        case "relink":
            _emit(p.relink(a.id, a.depends_on, a.why, approved=a.yes, expected=a.at), a)
        case "reanchor":
            _emit(
                p.reanchor(
                    a.id, a.why, paths=a.path, evidence=a.evidence, approved=a.yes, expected=a.at
                ),
                a,
            )
        case "task":
            _emit(p.task(a.id, a.status, evidence=a.evidence, note=a.note, expected=a.at), a)
        case "failure":
            event = p.failure(
                a.error, a.attempt, a.outcome, task=a.task, paths=a.path, run=a.run, expected=a.at
            )
            _emit(event, a, f"Recorded failure-{event['seq']}")
        case "resolve":
            _emit(
                p.resolve(
                    a.id, a.why, cause=a.cause, evidence=a.evidence, approved=a.yes, expected=a.at
                ),
                a,
            )
        case "reopen":
            _emit(p.reopen(a.id, a.why, approved=a.yes, expected=a.at), a)
        case "session":
            if a.action == "start":
                _emit(p.start(a.id, a.agent, a.path, expected=a.at), a)
            else:
                _emit(p.end(a.id, other_worktree=a.other_worktree), a)
        case "checkpoint":
            result = p.checkpoint(
                session=a.session,
                task=a.task,
                note=a.note,
                pending=a.pending,
                paths=a.path,
                milestones=a.milestone,
                expected=a.at,
            )
            body = result["data"]
            _emit(
                result,
                a,
                f"Checkpoint {result['seq']} · {len(body['milestones'])} verified · {len(body['open'])} open · {len(body['checks'])} check runs",
            )
        case "check" | "verify":
            return _run_checks(a, p)
        case "config":
            _emit(p.settings(budget=a.budget, bytes_per_token=a.bytes_per_token), a)
        case "exclude":
            result = p.exclude(a.pattern)
            _emit(
                {"event": result["seq"]},
                a,
                "Exclusion added. Recreate previous exports to apply it.",
            )
        case "import-brief":
            _emit({"suggestions": p.import_brief(a.file, approved=a.yes, expected=a.at)}, a)
        case "backup":
            _emit(p.store.backups() if a.list else {"backup": p.store.backup()}, a)
        case "migrate" | "recover":
            if not a.yes:
                raise Error("Review the database operation and pass --yes to approve.")
            if a.command == "recover":
                _emit({"restored_events": p.store.recover(a.id), "checks_revoked": True}, a)
            else:
                _emit({"backup": p.store.migrate()}, a)
    return 0


def main(argv=None) -> int:
    if argv is None and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    if argv is None and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace", newline="\n")
    args = list(sys.argv[1:] if argv is None else argv)
    command = []
    if "--" in args:
        boundary = args.index("--")
        command, args = args[boundary + 1 :], args[:boundary]
    root = parser()
    a = root.parse_args(args)
    if command and (a.command != "check" or a.action != "add"):
        root.error("Only check add accepts a program after --.")
    a.argv = command
    try:
        return dispatch(a)
    except BrokenPipeError:
        return 1
    except KeyboardInterrupt:
        print("Interrupted. Inspect status before resuming.", file=sys.stderr)
        return 130
    except Error as exc:
        print(f"continuity: {exc}", file=sys.stderr)
    except sqlite3.DatabaseError:
        print(
            "continuity: SQLite operation failed. Inspect permissions, space and local backups.",
            file=sys.stderr,
        )
    except OSError as exc:
        print(
            f"continuity: {exc.strerror or 'I/O error'}. Check the input and permissions.",
            file=sys.stderr,
        )
    return 2
