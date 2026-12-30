"""Tests with queries and topics outside the benchmark fixtures."""

import sys

from continuity.adapters import SAFETY, ByteEstimate, Lexical
from continuity.compiler import compile_bundle
from continuity.privacy import Policy


def test_prepared_lexical_query_never_changes_another_query():
    row = {"id": "checkout", "paths": ["orders.py"], "text": "Store purchase receipts"}
    query = "Purchase receipts"
    prepared = Lexical(query)
    assert prepared.score(query, row) == Lexical().score(query, row) > 0
    assert prepared.score("unknown", row) == 0
    assert prepared.score(query, row) == Lexical().score(query, row)


def test_matches_prerequisite_across_two_hops_and_keeps_proof(project):
    project.record("r1", "requirement", "Persist purchase receipts for refunds", developer=True)
    project.record(
        "d1",
        "decision",
        "Store the ledger locally",
        why="Reliable history",
        developer=True,
        depends_on=["r1"],
    )
    project.record("t1", "task", "Implement checkout", depends_on=["d1"])
    project.register("suite", [sys.executable, "-I", "-c", "pass"])
    run = project.verify(task="t1", approved=True)
    project.task("t1", "verified", evidence=run["run"])
    for n in range(8):
        project.record(f"p{n}", "constraint", "Compress old images on disk", developer=True)
        project.record(f"t{n + 2}", "task", f"Optimize media {n}", depends_on=[f"p{n}"])
    result = project.bundle("A customer lost a receipt after a refund", budget=300)
    assert result.document["focus"] == ["t1"]
    assert {run["run"], "t1", "d1", "r1"} <= {item["id"] for item in result.document["items"]}
    assert result.tokens == ByteEstimate().count(result.text) <= 300
    assert result.document["omitted"] > 0
    assert "incomplete-context" not in result.document["warnings"]


def test_custom_score_on_requirement_can_focus_linked_task(project):
    class LocalRetriever:
        def score(self, task, item):
            return 4 if item["id"] == "handover" else 0

    project.record("handover", "requirement", "Rotate devices", developer=True)
    project.record("swap", "task", "Repair logistics", depends_on=["handover"])
    project.record("fonts", "task", "Render the header")
    result = project.bundle("移行", retrieval=LocalRetriever())
    assert result.document["focus"] == ["swap"]


def test_ties_unknown_text_and_ignored_suggestions(project):
    project.record("suggested", "decision", "Rasterize glyphs", why="Sketch only")
    project.record("prior", "requirement", "Keep invoices", developer=True)
    project.record("next", "requirement", "Keep metadata", developer=True, supersedes="prior")
    for key in ("one", "two"):
        project.record(key, "task", "Change routes", depends_on=["next"])
    a = project.bundle("Keep metadata")
    assert a.document["focus"] == ["one", "two"] and "ambiguous-task" in a.text
    assert a == project.bundle("Keep metadata")
    b = project.bundle("one")
    assert "ambiguous-task" not in b.document["warnings"]
    for query in ("lost invoices", "Rasterize glyphs", "plasma reactor"):
        doc = project.bundle(query).document
        assert "focus" not in doc and "no-task-match" in doc["warnings"]


def test_check_reuse_keeps_the_original_run(project):
    project.register("test", [sys.executable, "-I", "-c", "pass"])
    runs = {}
    for key in ("first", "second"):
        project.record(key, "task", "Exercise workflows")
        runs[key] = project.verify(task=key, approved=True)["run"]
        project.task(key, "verified", evidence=runs[key])
    for key in runs:
        items = project.bundle(key, budget=8000, as_json=True).document["items"]
        assert items[0]["kind"] == "check" and items[0]["id"] == runs[key]
        assert items[0]["status"] == "passed"
        assert {i["id"] for i in items if i["kind"] == "check"} == set(runs.values())


def test_missing_link_is_explicit_even_when_small_items_fit(project):
    project.record("oversize", "requirement", "Policy details " * 120, developer=True)
    project.record("follow", "task", "Follow the policy", depends_on=["oversize"])
    for as_json in (False, True):
        b = project.bundle("follow", budget=350, as_json=as_json)
        assert b.tokens <= 350 and b.document["missing"] == ["oversize"]
        assert "incomplete-context" in b.document["warnings"]
        assert b.document["omitted"] == 1


def test_earlier_failure_keeps_task_scope_after_an_unrelated_pass(project, repo):
    project.register(
        "gate",
        [sys.executable, "-IB", "-c", "from pathlib import Path; assert Path('ok').exists()"],
    )
    for task in ("first", "other"):
        project.record(task, "task", "Run checks")
    failed = project.verify(task="first", approved=True)["run"]
    (repo / "ok").touch()
    project.verify(task="other", approved=True)
    view = project.status()
    assert not view["runs"][1]["latest"] and view["runs"][1]["task_latest"]
    assert any(r["code"] == "check-failed" and failed in r["ids"] for r in view["reviews"])
    first = project.bundle("first").document["items"][0]
    assert first["id"] == failed and first["status"] == "stale failed"


def test_grouped_records_and_verbatim_attempt_match_a_full_recount(project):
    class Recount:
        kind = "estimate"
        name = ByteEstimate().name
        count = ByteEstimate().count

    for key in ("latency", "loss"):
        project.record(key, "requirement", "Monitor the réseau 🛰️.", developer=True)
    project.record("link", "task", "Pair the radios", depends_on=["latency", "loss"])
    attempt = "Reboot the <router>"
    project.failure("Connection dropped. " * 75, attempt, "No improvement.", task="link")
    view = project.status()
    policy = Policy([], lambda paths: set())
    for as_json in (False, True):
        for budget in (204, 239, 256, 384, 500, 620, 2000):
            options = {"budget": budget, "as_json": as_json, "policy": policy}
            bundle = compile_bundle(view, "link", **options)
            assert bundle == compile_bundle(view, "link", counter=Recount(), **options)
            assert bundle.tokens <= budget and SAFETY in bundle.text
    small = project.bundle("link", budget=256)
    excerpt = next(i for i in small.document["items"] if i["kind"] == "attempt")
    assert excerpt["id"] == view["failures"][0]["id"]
    assert excerpt["text"] == attempt and "<router>" not in small.text
    assert excerpt["authority"] == "reported" and small.document["omitted"] == 1
    full = project.bundle("link", budget=2000)
    assert full.document["omitted"] == 0 and "No improvement." in full.text
