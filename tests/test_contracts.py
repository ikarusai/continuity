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
