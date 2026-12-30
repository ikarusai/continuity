"""Emit the public JSON Schema contracts. Only the tests require a schema library."""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = ROOT / "schemas"
TEXT = {"type": "string"}
POS = {"type": "integer", "minimum": 1}
COUNT = {"type": "integer", "minimum": 0}
BOOL = {"type": "boolean"}
DATE = {"type": "string", "format": "date-time"}
NIL = {"type": "null"}
ID = {"type": "string", "pattern": "^[a-z0-9][a-z0-9._-]{0,63}$"}
RUN = {"type": "string", "pattern": "^run-[1-9][0-9]*$"}
TREE = {"type": "string", "pattern": "^[a-f0-9]{16}$"}
HASH = {"type": "string", "pattern": "^[a-f0-9]{64}$"}
COMMIT = {"type": "string", "pattern": "^([a-f0-9]{40}|[a-f0-9]{64})$"}
KINDS = {
    "enum": ["requirement", "constraint", "convention", "decision", "dependency", "task", "issue"]
}
AUTH = {"enum": ["developer", "suggestion", "agent"]}
PROGRESS = {"enum": ["pending", "failed", "claimed", "verified"]}
OUTCOME = {"enum": ["passed", "failed", "unstable", "unfinished"]}


def array(item=TEXT):
    return {"type": "array", "items": item}


def maybe(value):
    return {"oneOf": [value, NIL]}


def obj(**fields):
    return {
        "type": "object",
        "properties": fields,
        "required": list(fields),
        "additionalProperties": False,
    }


def ref(name):
    return {"$ref": "#/$defs/" + name}


def const(value):
    return {"const": value}


def schema(name, content, definitions=None):
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "urn:ikarus:continuity:" + name + ":v1",
        "title": "Continuity " + name + " v1",
        **({"$defs": definitions} if definitions else {}),
        **content,
    }


META = {"seq": POS, "time": DATE, "worktree": TREE}
MEMORY = {
    "id": ID,
    "kind": KINDS,
    "text": TEXT,
    "authority": AUTH,
    "paths": array(),
    "depends_on": array(ID),
    "topic": TEXT,
    "value": TEXT,
    "why": TEXT,
    "rejected": array(),
    "supersedes": maybe(ID),
    "legacy": maybe(obj(commit=COMMIT, review=BOOL)),
    "quarantined": BOOL,
}
SESSION = {"id": ID, "agent": TEXT, "paths": array(), "head": maybe(COMMIT), "stamp": HASH}
FAILURE = {
    "task": maybe(ID),
    "paths": array(),
    "error": TEXT,
    "attempt": TEXT,
    "outcome_text": TEXT,
}
CHECKPOINT = {
    "session": maybe(ID),
    "git": ref("git"),
    "paths": array(),
    "note": TEXT,
    "milestones": {"type": "object", "propertyNames": ID, "additionalProperties": RUN},
    "pending": array(),
    "open": array(ID),
    "checks": array(obj(run=RUN, outcome=OUTCOME, current=BOOL)),
    "reviews": array(),
}
START = {"task": maybe(ID), "git": ref("git"), "checks": array(obj(name=ID, spec=HASH))}
FINISH = {
    "run": RUN,
    "results": array(ref("result")),
    "after": HASH,
    "outcome": {"enum": ["passed", "failed", "unstable"]},
    "previous": maybe(
        obj(id=RUN, outcome=OUTCOME, same_tree=BOOL, same_output=BOOL, same_commands=BOOL)
    ),
}
DEFS = {
    "git": obj(
        head=maybe(COMMIT),
        branch=TEXT,
        stamp=HASH,
        restricted_tracked=BOOL,
        files=array(
            obj(
                path=TEXT,
                status={"type": "string", "minLength": 2, "maxLength": 2},
                fingerprint=TEXT,
                index=HASH,
            )
        ),
    ),
    "settings": obj(
        budget={"type": "integer", "minimum": 64, "maximum": 1000000},
        bytes_per_token={"type": "number", "minimum": 0.5, "maximum": 16},
    ),
    "result": obj(
        name=ID,
        exit=maybe({"type": "integer"}),
        outcome={"enum": ["passed", "failed", "error", "timeout"]},
        elapsed_ms=COUNT,
        output_hash=maybe(HASH),
        bytes=COUNT,
        excerpt=TEXT,
        truncated=BOOL,
    ),
}
EVENTS = {
    "init": obj(project={"type": "string", "pattern": "^[a-f0-9]{32}$"}),
    "migration": obj(**{"from": POS, "to": POS}),
    "recovery": obj(through=POS),
    "memory.add": obj(**MEMORY),
    "memory.review": obj(id=ID, action={"enum": ["accept", "dismiss"]}, supersedes=maybe(ID)),
    "memory.relink": obj(id=ID, depends_on=array(ID), why=TEXT),
    "task.update": obj(id=ID, status=PROGRESS, note=TEXT, evidence=maybe(RUN)),
    "session.start": obj(**SESSION),
    "session.end": obj(id=ID),
    "checkpoint": obj(**CHECKPOINT),
    "failure": obj(**FAILURE),
    "settings": ref("settings"),
    "policy.exclude": obj(pattern=TEXT),
    "check.config": obj(name=ID, spec=maybe(HASH)),
    "check.start": obj(**START),
    "check.finish": obj(**FINISH),
}


def contracts():
    event = obj(
        v=const(1),
        **META,
        type={"enum": list(EVENTS)},
        data={"type": "object"},
        prev=HASH,
        hash=HASH,
    )
    event["allOf"] = [
        {"if": {"properties": {"type": const(name)}}, "then": {"properties": {"data": body}}}
        for name, body in EVENTS.items()
    ]
    status = obj(
        schema=const("continuity.status/v1"),
        project_name=TEXT,
        revision=POS,
        worktree=TREE,
        worktree_count=COUNT,
        git=ref("git"),
        settings=ref("settings"),
        records=array(
            obj(
                **MEMORY,
                **META,
                state={"enum": ["active", "superseded", "dismissed"]},
                replaced_by=maybe(ID),
                status=maybe(PROGRESS),
                evidence=maybe(RUN),
                progress_note=TEXT,
                updated=POS,
                review=array(),
            )
        ),
        tasks=obj(pending=COUNT, claimed=COUNT, failed=COUNT, verified=COUNT),
        reviews=array(obj(code=TEXT, message=TEXT, ids=array(), paths=array())),
        runs=array(
            {
                "oneOf": [
                    obj(
                        **START,
                        **META,
                        id=RUN,
                        results={"const": []},
                        outcome=const("unfinished"),
                        current=BOOL,
                        latest=BOOL,
                        stale=array(),
                    ),
                    obj(
                        **START,
                        **META,
                        **FINISH,
                        id=RUN,
                        finished=DATE,
                        current=BOOL,
                        latest=BOOL,
                        stale=array(),
                    ),
                ]
            }
        ),
        sessions=array(obj(**META, **SESSION, ended=maybe(DATE), last_seq=POS)),
        failures=array(obj(**META, **FAILURE)),
        checkpoints=array(obj(**META, **CHECKPOINT)),
        timeline=array(obj(**META, type={"enum": list(EVENTS)}, subject=TEXT, detail=TEXT)),
        checks=array(ID),
    )
    handoff = obj(
        schema=const("continuity.handoff/v1"),
        to=TEXT,
        task=TEXT,
        revision=POS,
        git=obj(head=maybe(COMMIT), branch=TEXT, stamp=HASH),
        checkpoint={"enum": ["none", "matching", "stale"]},
        warnings=array(),
        safety=TEXT,
        guidance=TEXT,
        meter=obj(kind={"enum": ["estimate", "tokenizer"]}, name=TEXT, budget=POS),
        omitted=COUNT,
        items=array(
            obj(
                kind=TEXT,
                id=TEXT,
                text=TEXT,
                paths=array(),
                status=TEXT,
                authority={"enum": ["developer", "agent", "suggestion", "observation", "reported"]},
            )
        ),
    )
    return {
        "event": schema("event", event, DEFS),
        "status": schema("status", status, DEFS),
        "handoff": schema("handoff", handoff),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for name, data in contracts().items():
        path = DIRECTORY / (name + "-v1.schema.json")
        content = json.dumps(data, indent=2) + "\n"
        if args.check:
            if path.read_text() != content:
                raise SystemExit("Regenerate " + path.name + " using python scripts/schemas.py")
        else:
            path.write_text(content, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
