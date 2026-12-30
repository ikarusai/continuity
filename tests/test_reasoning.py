"""Executable examples for scoped, deterministic policy comparisons."""

import itertools
import operator
import sys

import pytest
from conftest import cli, codes

from continuity import constraints
from continuity.base import Error
from continuity.state import contradictions


def rule(project, key, value, *, scope="", developer=True, supersedes=None):
    project.record(
        key,
        "constraint",
        "Permitted lifetime",
        topic="ttl",
        scope=scope,
        value=value,
        developer=developer,
        supersedes=supersedes,
    )


def test_all_bound_pairs_and_output_order():
    # Integer endpoints with samples at and between every boundary.
    ops = {
        "<": operator.lt,
        "<=": operator.le,
        "=": operator.eq,
        ">": operator.gt,
        ">=": operator.ge,
    }
    group = []
    allowed = {}
    for i, (op, n) in enumerate(itertools.product(ops, [-4, 0, 2, 6])):
        key = str(i)
        group.append((key, constraints.parse(op + str(n))))
        allowed[key] = {x for x in range(-5, 8) if ops[op](x, n)}
    expected = [
        (a, b) for a, b in itertools.combinations(allowed, 2) if allowed[a].isdisjoint(allowed[b])
    ]
    assert constraints.disjoint_pairs(group) == expected


@pytest.mark.parametrize(
    ("a", "b", "disagree"),
    [
        ("< 900 s", ">= 900 s", True),
        ("= 900 s", "15 minutes", False),
        ("<= .1 s", "100 ms", False),
        ("≤ 0.1 s", "> 100 ms", True),
        ("15 MIN", "≥ 0.25 hours", False),
        ("1 day", "24 h", False),
        ("0.001 ms", "1 µs", False),
        ("900 seconds", "600 seconds", True),
        ("> 2", ">= 42", False),
        ("== 2", "< 2", True),
        ("> -1", "< 0", False),
        ("1 MiB", "1024 KiB", False),
        ("1 GB", "1000 MB", False),
        ("1 KB", "1 KiB", True),
        ("UTC", "utc.", False),
        ("off", "on", True),
    ],
)
def test_policy_values(a, b, disagree):
    rows = [
        {
            "id": k,
            "value": v,
            "kind": "constraint",
            "state": "active",
            "authority": "developer",
            "topic": "limit",
            "text": "Rule",
        }
        for k, v in (("a", a), ("b", b))
    ]
    blockers = {}
    assert bool(contradictions(rows, blockers=blockers)) == disagree
    assert bool(blockers) == disagree


def test_scope_mixed_units_unknown_and_suggestions(project):
    rule(project, "prod", "900 s", scope="prod")
    rule(project, "test", "600 s", scope="test")
    assert not project.status()["reviews"]
    rule(project, "warning", "< 3 s", scope="prod", developer=False)
    rule(project, "unknown", "3 furlongs", scope="prod")
    rule(project, "size", "3 KiB", scope="prod")
    project.record("run", "task", "Run tool", depends_on=["prod"])
    view = project.status()
    assert codes(view) == {"contradiction"}
    assert all("test" not in issue["ids"] for issue in view["reviews"])
    assert all(not r["review"] for r in view["records"])
    with pytest.raises(Error, match="topic"):
        project.record("missing", "constraint", "Bad", scope="prod")
    with pytest.raises(Error):
        rule(project, "unsafe", "1", scope="../tmp")


def test_mixed_values_preserve_decimal_and_percent_distinctions(project):
    rule(project, "one", "1")
    rule(project, "fraction", ".1")
    rule(project, "percentage", "1%")
    rule(project, "unknown", "Approximately one")
    rows = {r["id"]: r for r in project.status()["records"]}
    assert rows["one"]["review"] == ["conflict:fraction"]
    assert rows["fraction"]["review"] == ["conflict:one"]
    assert not rows["percentage"]["review"] and not rows["unknown"]["review"]


def test_conflict_propagates_to_a_verified_task_and_recovers(project):
    rule(project, "ceiling", "< 900 s")
    project.record(
        "policy", "decision", "Limit age", why="Compliance", developer=True, depends_on=["ceiling"]
    )
    project.record("clock", "task", "Verify clock", depends_on=["policy"])
    project.record("other", "task", "Unrelated")
    project.register("suite", [sys.executable, "-I", "-c", "pass"])
    run = project.verify(task="clock", approved=True)
    project.task("clock", "verified", evidence=run["run"])
    rule(project, "floor", ">= 15 min")
    view = project.status()
    by_id = {r["id"]: r for r in view["records"]}
    assert by_id["clock"]["status"] == "claimed"
    assert "dependency:policy" in by_id["clock"]["review"]
    assert by_id["ceiling"]["review"] == ["conflict:floor"]
    assert view["runs"][0]["current"] and not by_id["other"]["review"]
    new = project.verify(task="clock", approved=True)
    with pytest.raises(Error, match="prerequisites"):
        project.task("clock", "verified", evidence=new["run"])
    bundle = project.bundle("clock", as_json=True)
    assert {i.get("value") for i in bundle.document["items"] if i.get("topic") == "ttl"} == {
        "< 900 s",
        ">= 15 min",
    }
    assert "contradiction" in bundle.document["warnings"]
    rule(project, "compatible", ">= 1 min", developer=False)
    project.review("compatible", "accept", supersedes="floor", approved=True)
    run = project.verify(task="clock", approved=True)
    project.task("clock", "verified", evidence=run["run"])
    assert not project.status()["reviews"]


def test_scope_and_value_survive_cli(repo, project):
    cli(
        repo,
        "record",
        "short",
        "constraint",
        "Maximum time",
        "--topic",
        "limit",
        "--scope",
        "prod",
        "--value",
        "< 30 s",
        "--developer",
    )
    assert "limit/prod < 30 s" in cli(repo, "status").stdout
    assert r"limit/prod \u003c 30 s" in cli(repo, "handoff", "--task", "short").stdout
    item = project.bundle("short", as_json=True).document["items"][0]
    assert (item["topic"], item["scope"], item["value"]) == ("limit", "prod", "< 30 s")
