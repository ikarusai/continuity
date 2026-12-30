import json
import random
import sys

import pytest

from continuity.adapters import ADAPTERS, ByteEstimate, Portable
from continuity.base import Error, canonical
from continuity.compiler import compile_bundle
from continuity.privacy import Policy


def populate(project):
    # Leave more than one budget of records even after grouping identical metadata.
    for i in range(36):
        project.record(f"copy-{i}", "convention", f"Keep page {i} readable.", developer=True)
    project.record(
        "clock",
        "requirement",
        "Authentication expires after 900 seconds.",
        developer=True,
        paths=["clock.py"],
    )
    project.record("auth", "task", "Authentication overdue boundary.", paths=["clock.py"])
    project.failure("Clock failed", "Rounded time", "Still failed", task="auth")


@pytest.mark.parametrize("json_out", [True, False])
def test_budget_is_applied_to_complete_serialization(project, json_out):
    populate(project)
    b = project.bundle("authentication", budget=280, as_json=json_out)
    assert b.text == project.bundle("authentication", budget=280, as_json=json_out).text
    assert b.document["omitted"] > 0
    assert ByteEstimate().count(b.text) == b.tokens <= 280
    assert "900 seconds" in b.text and "clock.py" in b.text
    if json_out:
        assert json.loads(b.text) == b.document
        assert canonical(b.document) + "\n" == b.text


def test_counter_source_and_retrieval_extension(project):
    class LocalCounter:
        kind = "tokenizer"
        name = "test code points"

        def count(self, text):
            return len(text)

    class PreferSecond:
        def score(self, task, item):
            return 4 if item["id"] == "b" else 0

    project.record("a", "task", "First")
    project.record("b", "task", "Second")
    output = project.bundle(
        "work",
        target=Portable("example", "Read carefully."),
        budget=1200,
        counter=LocalCounter(),
        retrieval=PreferSecond(),
    )
    assert output.tokens == len(output.text)
    assert output.document["meter"]["kind"] == "tokenizer"
    assert output.document["items"][0]["id"] == "b"
    assert output.document["to"] == "example"


def test_every_adapter_works_offline(project):
    project.record("a", "constraint", "No uploads", developer=True)
    for adapter in ADAPTERS:
        bundle = project.bundle("测试", target=adapter)
        assert "No uploads" in bundle.text
        assert bundle.document["to"] == adapter
        assert bundle.document["meter"]["kind"] == "estimate"
    with pytest.raises(Error, match="Unknown"):
        project.bundle("test", target="network")


def test_tiny_or_invalid_budgets_fail_honestly(project):
    for b in (0, -1, 1, 64, 2_000_000):
        with pytest.raises(Error):
            project.bundle("testing", budget=b)
    with pytest.raises(Error):
        project.settings(bytes_per_token=float("nan"))
    with pytest.raises(Error):
        project.settings(budget=7)
    project.settings(budget=500, bytes_per_token=2.5)
    result = project.bundle("测试")
    assert result.document["meter"]["budget"] == 500
    assert result.tokens == ByteEstimate(2.5).count(result.text)


def test_no_code_or_entire_history_is_scanned_into_context(project, repo):
    (repo / "clock.py").write_text("NEVER_INCLUDE_SOURCE")
    project.record("earlier", "decision", "Cache forever", why="Performance", developer=True)
    project.record(
        "latest",
        "decision",
        "Bound cache",
        why="Correctness",
        developer=True,
        supersedes="earlier",
        rejected=["Avoid global state"],
    )
    output = project.bundle("clock", budget=1000)
    assert "NEVER_INCLUDE_SOURCE" not in output.text and "Cache forever" not in output.text
    assert "Bound cache" in output.text and "Correctness" in output.text


def test_scoped_exit_beats_agent_claim_and_long_excerpt(project):
    project.record("ttl", "requirement", "Expire at the deadline", developer=True)
    project.record("units", "constraint", "Measure in seconds", developer=True, depends_on=["ttl"])
    project.record("fix-clock", "task", "Test the deadline", depends_on=["units"])
    project.register(
        "boundary", [sys.executable, "-c", "print('a'*590); raise SystemExit(1)"], capture=True
    )
    failed = project.verify(task="fix-clock", approved=True)
    project.task("fix-clock", "claimed", note="The agent said everything passed")
    for number in range(10):
        project.record(
            f"unrelated-{number}", "requirement", "Audit user preferences", developer=True
        )
    bundle = project.bundle("fix-clock", budget=205)
    assert bundle.document["items"][0]["id"] == failed["run"]
    assert "boundary failed (exit 1)" in bundle.text
    assert "Expire at the deadline" in bundle.text
    assert "a" * 590 not in bundle.text
    assert "a" * 590 in project.bundle("fix-clock", budget=4000).text


@pytest.mark.parametrize("as_json", [False, True])
def test_byte_fast_path_matches_full_recount_for_unicode_and_omissions(project, as_json):
    class Recount:
        kind = "estimate"

        def __init__(self, exact):
            self.name = exact.name
            self.count = exact.count

    rng = random.Random(144)
    for number in range(25):
        title = rng.choice(
            ["Δοκιμή", "検証", "arbitrary <tag>", "ß", "🗂️", "backslash \\"]
        ) * rng.randint(1, 6)
        project.record(f"note-{number}", "task", title)
    view = project.status()
    policy = Policy([], lambda paths: set())
    for _ in range(25):
        fast = ByteEstimate(rng.choice([1.25, 2.48, 4.0, 7.75]))
        options = {"budget": rng.randrange(520, 2500), "as_json": as_json, "policy": policy}
        first = compile_bundle(view, "検証", counter=fast, **options)
        second = compile_bundle(view, "検証", counter=Recount(fast), **options)
        assert first == second
        assert first.tokens <= options["budget"]


@pytest.mark.parametrize("fault", ["bad-kind", "bad-size", "bad-score"])
def test_counter_and_retrieval_contracts_fail_closed(project, fault):
    class Meter:
        kind = "provider" if fault == "bad-kind" else "estimate"
        name = "sample"

        def count(self, text):
            return -1 if fault == "bad-size" else len(text)

        def score(self, task, item):
            return float("nan") if fault == "bad-score" else 1

    project.record("clock", "task", "Repair the boundary.")
    with pytest.raises(Error):
        project.bundle("deadline", counter=Meter(), retrieval=Meter())
