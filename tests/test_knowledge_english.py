"""Independent English prose regressions. No held-out QA or private sources."""
import hashlib
import sqlite3

import pytest

import ls_prepost_mcp.knowledge_index as index


def doc(name, text, category="user_guide", visibility="public"):
    return index.Document(name, category, name, text, "test://" + name, "MIT", visibility)


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    path = tmp_path_factory.mktemp("guide") / "guide.sqlite"
    index.build_index(path, [
        doc("three", "Measure beam lengths."),
        doc("two", "Beam length."),
        doc("single", "length length length"),
        doc("different", "Measure beam lengths reliably", "command"),
        doc("hidden", "Measure beam lengths reliably. HiddenMarker", visibility="private"),
    ])
    return path


def test_partial_coverage_is_explicit_and_scoped_before_limit(sample):
    question = "How do I measure beam lengths reliably?"
    before = hashlib.sha256(sample.read_bytes()).digest()
    rows = index.search_index(sample, question, category="user_guide")
    assert [(r["source_id"], r["matched_terms"]) for r in rows] == [("three", 3), ("two", 2)]
    assert all(r["query_match"] == "english_partial" and r["requested_terms"] == 4 for r in rows)
    assert all(not r["executable"] and not r["private"] and r["sha256"] for r in rows)
    assert rows.diagnostics["english_partial"] == {"requested_terms": 4, "minimum_matched_terms": 2}
    assert "HiddenMarker" not in repr((rows, rows.diagnostics))
    assert index.search_index(sample, question, category="user_guide", limit=1) == rows[:1]
    assert index.search_index(sample, question, category="api") == []
    for scope, expected in [({}, "different"), (dict(category="user_guide", include_private=True), "hidden")]:
        strict = index.search_index(sample, question, **scope)
        assert [r["source_id"] for r in strict] == [expected]
        assert strict[0]["query_match"] == "code_only"
        assert "english_partial" not in strict.diagnostics and "matched_terms" not in strict[0]
    assert hashlib.sha256(sample.read_bytes()).digest() == before


def test_cannot_match_one_word_or_inflate_coverage_by_repeating_it(sample):
    for query in ("How do I measure axial beam lengths precisely?",
                  "How do I measure measure measuring measured axial beam lengths precisely?"):
        rows = index.search_index(sample, query, category="user_guide")
        assert [(r["source_id"], r["matched_terms"], r["requested_terms"]) for r in rows] == [
            ("three", 3, 5)]
        assert rows.diagnostics["english_partial"]["minimum_matched_terms"] == 3
    assert index.search_index(sample, "How can I measure multiple curved objects?") == []
    assert index.search_index(sample, "How can I LENGTH length axial curved?") == []


@pytest.mark.parametrize("token", ["BeamProbe", "beam_probe", "probe27", "API", "X", "fs", "LCID", "ME"])
def test_named_identifiers_remain_mandatory(tmp_path, token):
    path = tmp_path / "code.sqlite"
    index.build_index(path, [doc("wrong", "measure local beam length together", "api"),
                             doc("right", f"{token} runtime72 measure beam length", "api")])
    query = f"How can {token} runtime72 measure local beam lengths together?"
    rows = index.search_index(path, query)
    assert [r["source_id"] for r in rows] == ["right"]
    assert rows[0]["query_match"] == "english_partial" and rows[0]["matched_terms"] == 5
    assert index.search_index(path, query.replace("runtime72", "runtime73")) == []
    assert index.search_index(path, query.replace(token, "UnknownProbe")) == []


@pytest.mark.parametrize("query", [
    "measure beam lengths reliably", "measure beam lengths reliably measure beam lengths reliably",
    "Measure beam lengths within sample.k", "Compare beam lengths under --format",
    "Measure the beam lengths using example.settings()", "Measure beam lengths in 4.13.0",
    "Record *PART beam length fields", "Describe beam lengths in 中文", "How do I measure reliably?", "How do I measure beam *LENGTH?",
    "How do I measure beam lengths précisément?", "How do I measure beam 12345?",
    "How do I measure beam v27?", "How do I measure beam R11?", "How do I measure beam 4.11?",
    "How do I measure beam OR lengths reliably?", "How do I measure beam AND lengths reliably?",
    "How do I measure beam NOT lengths?", "How do I measure beam true?", "How do I measure beam FALSE?",
    "How do I measure beam flag ON?", "How do I measure beam flag on?", "How do I measure beam flag Off?",
    "How do I measure beam yes?", "How do I measure beam NO?",
    'How do I measure "beam lengths" reliably?', "How do I measure beam lengths reliably? 梁",
    "How do I measure beam length " + "quickly " * 40,
    "How do I measure beam lengths using twelve local offset curved purple orange green yellow blue nodes?",
])
def test_ambiguous_and_oversize_inputs_keep_strict_behavior(sample, query):
    rows = index.search_index(sample, query, category="user_guide")
    assert "english_partial" not in rows.diagnostics
    assert all(r["query_match"] != "english_partial" for r in rows)


@pytest.mark.parametrize("query,matched", [
    ("Measure beam lengths in the workshop.", 3),
    ("A guide to measuring beam lengths.", 3),
    # "measurement" and "measure" are not regular inflections. With only "beam" and
    # "length" matched in both rows, BM25 ranks the shorter document first.
    ("Precise measurement of the beam length.", 2),
    ("measure beam lengths reliably consistently automatically", 3),
    ("Tell me how I measure beam lengths.", 3),
    ("We measure beam lengths in the workshop.", 3),
    ("Tell us how to measure beam lengths.", 3),
])
def test_prose_does_not_require_question_syntax(sample, query, matched):
    rows = index.search_index(sample, query, category="user_guide")
    assert rows and rows[0]["source_id"] == {2: "two", 3: "three"}[matched]
    assert rows[0]["query_match"] == "english_partial"
    assert rows[0]["matched_terms"] == matched and matched * 2 >= rows[0]["requested_terms"]


def test_dense_question_has_bounded_cost_and_stable_order(tmp_path, monkeypatch):
    path = tmp_path / "dense.sqlite"
    words = "measure beam lengths local curved distinct axes offsets bending modes angles"
    index.build_index(path, (doc(f"fixture:{i}", words) for i in range(2000)))
    connect = sqlite3.connect
    steps = 0

    def bounded(*args, **kwargs):
        db = connect(*args, **kwargs)

        def progress():
            nonlocal steps
            steps += 1000
            return steps > 3_000_000

        db.set_progress_handler(progress, 1000)
        return db

    monkeypatch.setattr(index.sqlite3, "connect", bounded)
    query = f"How can I {words} precisely?"
    rows = index.search_index(path, query, limit=3)
    assert len(rows) == 3 and all(r["matched_terms"] == 11 for r in rows)
    assert [r["id"] for r in rows] == sorted(r["id"] for r in rows)
    assert 0 < steps <= 3_000_000
