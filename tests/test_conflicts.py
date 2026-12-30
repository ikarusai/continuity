"""Regression checks for conflict ordering and work per assessment."""

from itertools import combinations, product

from conftest import git

from continuity import state
from continuity.project import Project


def test_unequal_pairs_match_the_pairwise_scan_in_record_order():
    # Exhaust short runs, including alternating values and late exceptions.
    for length in range(8):
        for values in product("abc", repeat=length):
            rows = [(str(i), value) for i, value in enumerate(values)]
            expected = [(a, b) for (a, x), (b, y) in combinations(rows, 2) if x != y]
            assert list(state._disagreements(rows)) == expected


def rule(key, text="Use UTC.", topic="", value="", *, kind="constraint", status="active"):
    return {"id": key, "text": text, "kind": kind, "topic": topic, "value": value, "state": status}


def test_topic_priority_deduplication_and_wording_order():
    rows = [
        rule("one", topic="zone", value="UTC"),
        rule("two", "Never use UTC.", "zone", "Local"),
        rule("three", "Always use UTC.", "zone", "utc."),
        rule("four", "Avoid UTC."),
        rule("five", "Never use UTC.", status="superseded"),
        rule("six", "Never use UTC.", kind="task"),
        rule("seven", "Never use UTC.", kind="issue"),
        rule("eight", "Never use UTC.", status="dismissed"),
        rule("nine", "Three minutes", "expiry"),
        rule("ten", "Five minutes", "expiry"),
        rule("empty", "Always."),
        rule("nothing", "Never."),
    ]
    wording = "Possible opposite instructions. Review the wording."
    assert state.contradictions(rows) == [
        state.finding("contradiction", "Conflicting values for zone", "one", "two"),
        state.finding("contradiction", "Conflicting values for zone", "two", "three"),
        state.finding("contradiction", "Conflicting values for expiry", "nine", "ten"),
        state.finding("contradiction", wording, "one", "four"),
        state.finding("contradiction", wording, "three", "four"),
    ]


def test_repeated_rules_parse_once_per_field_including_a_real_exception(monkeypatch):
    calls = 0
    normalize = state._norm

    def counted(text):
        nonlocal calls
        calls += 1
        return normalize(text)

    monkeypatch.setattr(state, "_norm", counted)
    rows = [rule(str(i), topic="timezone", value="UTC") for i in range(1000)]
    rows[500] = rule("500", "Never use UTC.", "timezone", "Local")
    findings = state.contradictions(rows)
    assert calls <= 2 * len(rows)
    assert len(findings) == 999
    assert all("500" in f["ids"] for f in findings)
    assert all(f["message"] == "Conflicting values for timezone" for f in findings)


def test_session_overlaps_keep_pair_and_path_order():
    sessions = {
        "a": ["z", "b", "b", "k"],
        "b": ["z", "b", "k"],
        "closed": ["k", "b"],
        "c": ["k"],
        "d": ["b", "z"],
        "e": ["other"],
    }
    history = state.State()
    for key, paths in sessions.items():
        history.sessions[key] = {
            "id": key,
            "paths": paths,
            "worktree": "linked" if key == "d" else "local",
            "head": "tip",
            "last_seq": 1,
            "ended": key == "closed",
        }
    snapshot = {"head": "tip", "files": [{"path": "z"}, {"path": "b"}]}
    heads = {"linked": "tip", "local": "tip"}
    issues = state.session_findings(history, "local", snapshot, heads, lambda *_: "same")
    assert [(row["code"], row["ids"], row["paths"]) for row in issues] == [
        ("working-overlap", ["d"], ["b", "z"]),
        ("overlap", ["a", "b"], ["b", "k", "z"]),
        ("overlap", ["a", "c"], ["k"]),
        ("overlap", ["a", "d"], ["b", "z"]),
        ("overlap", ["b", "c"], ["k"]),
        ("overlap", ["b", "d"], ["b", "z"]),
    ]


def test_linked_sessions_query_each_revision_once_per_view(repo, project, tmp_path, monkeypatch):
    linked = tmp_path / "linked"
    git(repo, "worktree", "add", "-qb", "topic", str(linked))
    other = Project(linked)
    for group in ("one", "two"):
        git(linked, "commit", "--allow-empty", "-qm", group)
        for agent in ("review", "edit"):
            other.start(f"{group}-{agent}", agent, [agent + ".py"])
    calls = []
    original = project.git.ancestry

    def traced(older, newer):
        calls.append((older, newer))
        return original(older, newer)

    monkeypatch.setattr(project.git, "ancestry", traced)
    for _ in range(2):
        calls.clear()
        reviews = project.status()["reviews"]
        assert sum(r["code"] == "different-revision" for r in reviews) == 4
        assert len(calls) == len(set(calls)) == 2
    git(repo, "commit", "--allow-empty", "-qm", "Diverge")
    calls.clear()
    reviews = project.status()["reviews"]
    assert sum(r["code"] == "incompatible-revision" for r in reviews) == 4
    assert len(calls) == len(set(calls)) == 2
