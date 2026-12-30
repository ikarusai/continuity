import json
import sys

import pytest
from conftest import ROOT
from jsonschema import Draft202012Validator, ValidationError


def validator(name):
    schema = json.loads((ROOT / "schemas" / f"{name}-v1.schema.json").read_text())
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def test_actual_events_and_views_match_published_schemas(project):
    project.settings(budget=2000)
    project.exclude("private/*")
    project.record("rule", "requirement", "Work offline.", topic="network", value="off")
    project.review("rule", "accept", approved=True)
    project.record("task", "task", "Test offline.", depends_on=["rule"])
    project.start("cli", "Local agent", ["clock.py"])
    project.failure("Network unavailable", "Opened a socket", "Closed it", task="task")
    project.register("unit", [sys.executable, "-c", "print(42)"])
    project.verify(task="task", approved=True)
    run = project.verify(task="task", approved=True)
    project.task("task", "verified", evidence=run["run"])
    project.checkpoint(session="cli")
    project.end("cli")
    v = validator("event")
    for event in project.store.inspect():
        v.validate(event)
    status = validator("status")
    status.validate(project.status())
    handoff = validator("handoff")
    doc = json.loads(project.bundle("offline", as_json=True).text)
    handoff.validate(doc)
    with pytest.raises(ValidationError):
        handoff.validate({**doc, "exec": ["shell"]})
    with pytest.raises(ValidationError):
        v.validate({**project.store.inspect()[0], "data": {"arbitrary": True}})


def test_mixed_history_and_handoff_contracts(repo, project):
    from continuity.example import finish, start
    from continuity.store import EVENT_TYPES

    old = project.record("legacy", "requirement", "Originally recorded", developer=True)
    project.record("runtime", "dependency", "UTC", paths=["clock.py"], developer=True)
    project.reanchor("runtime", "Reviewed", approved=True)
    project.record(
        "duration",
        "constraint",
        "Max duration",
        developer=True,
        scope="prod",
        topic="ttl",
        value="<= 20 min",
    )
    project.record("work", "task", "UTC implementation", depends_on=["runtime", "duration"])
    cp = project.checkpoint(task="work", pending=["Check conversion"])
    key = f"action-{cp['seq']}-1"
    project.resolve(key, "Converted", approved=True)
    project.reopen(key, "Check limits", approved=True)
    assert old["v"] == 1 and project.store.inspect()[old["seq"] - 1] == old
    assert cp["v"] == 2
    versions = {
        1: validator("event"),
        2: Draft202012Validator(
            json.loads((ROOT / "schemas" / "event-v2.schema.json").read_text())
        ),
    }
    Draft202012Validator.check_schema(versions[2].schema)
    for version, contract in versions.items():
        assert set(contract.schema["properties"]["type"]["enum"]) == EVENT_TYPES[version]
    demo_path = repo.parent / "gatehouse"
    start(demo_path, approved=True)
    demo = finish(demo_path, approved=True)
    status, handoff = validator("status"), validator("handoff")
    for engine in (project, demo):
        events = engine.store.inspect()
        for event in events:
            versions[event["v"]].validate(event)
        status.validate(engine.status())
        for budget in (350, 8000):
            handoff.validate(
                engine.bundle("UTC implementation", budget=budget, as_json=True).document
            )
    for name in ("before", "after"):
        handoff.validate(json.loads((ROOT / "demo" / (name + ".json")).read_text(encoding="utf-8")))
