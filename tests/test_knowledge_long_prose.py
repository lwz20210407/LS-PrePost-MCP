"""Synthetic long queries and owned command coverage, independent of A10 evaluation data."""

import hashlib
import sqlite3
from pathlib import Path

import pytest

from ls_prepost_mcp import knowledge_commands
from ls_prepost_mcp import knowledge_index as index
from ls_prepost_mcp.keyword_documentation import KeywordField

PROSE = (
    "I am comparing a pair of imported brackets in a prototype assembly. "
    "How can I trace disconnected holes next to the outer mounting flange?"
)
NAMED = (
    "In my postprocessing workflow I want to inspect the peak strain tensor "
    "for part surfaces using ViewerSlice42 before saving anything."
)


def doc(name, text, category="user_guide", visibility="public"):
    return index.Document(name, category, name, text, "local://" + name, "MIT", visibility, "1")


def test_long_query_rank_visibility_and_minimum(tmp_path):
    path = tmp_path / "long.sqlite"
    index.build_index(
        path,
        [
            doc("public", "Disconnected holes in the flange."),
            doc("near", "Two disconnected holes."),
            doc("wrong-category", "Imported brackets, outer mounting flange, disconnected holes.", "command"),
            doc(
                "hidden",
                "Disconnected holes, outer mounting flange in bracket assembly. HiddenMarker",
                visibility="private",
            ),
        ],
    )
    before = hashlib.sha256(path.read_bytes()).digest()
    rows = index.search_index(path, PROSE, category="user_guide", limit=1)
    assert [r["source_id"] for r in rows] == ["public"]
    assert rows[0]["query_match"] == "english_long" and rows[0]["matched_terms"] == 3
    assert rows[0]["requested_terms"] == 13 and not rows[0]["executable"]
    assert rows.diagnostics["english_long"] == dict(
        minimum_matched_terms=3, required_terms=0, requested_terms=13, concept_limit=32
    )
    assert "unverified" in rows.diagnostics["warnings"][-1]
    assert "HiddenMarker" not in repr((rows, rows.diagnostics))
    more = index.search_index(path, PROSE, category="user_guide", include_private=True)
    assert {r["source_id"] for r in more} == {"hidden", "public"}
    assert not index.search_index(path, PROSE, category="recipe")
    assert hashlib.sha256(path.read_bytes()).digest() == before


def test_code_like_tokens_remain_required(tmp_path):
    path = tmp_path / "named.sqlite"
    index.build_index(
        path,
        [
            doc("right", "ViewerSlice42 strain tensor"),
            doc("wrong", "ViewerSlice420 peak strain tensor part surfaces"),
        ],
    )
    rows = index.search_index(path, NAMED)
    assert [r["source_id"] for r in rows] == ["right"]
    assert rows.diagnostics["english_long"]["required_terms"] == 1
    for key in ("ViewerSlice41", "no", "without", "R51", "TensorSlice", "ABC", "id", "flag_x", "147"):
        assert not index.search_index(path, NAMED.replace("ViewerSlice42", key))


def test_explicit_card_and_field_scope_do_not_fall_back_to_another_card(tmp_path):
    path = tmp_path / "entities.sqlite"
    fields = [
        KeywordField(
            name, None, 1, "height", 0, 8, "Thickness parameter for custom_layer", [], None, {}, "MIT", "1"
        )
        for name in ("*CUSTOM_LAYER", "*CUSTOM_LAYER_ALT")
    ]
    index.build_index(path, [], fields)
    query = (
        "I need to modify the thickness parameter for *CUSTOM_LAYER in the second copy of "
        "an input model before sending it through the production solver."
    )
    rows = index.search_index(path, query, category="keyword")
    assert [r["keyword_field"]["entity_key"] for r in rows] == ["*CUSTOM_LAYER"]
    assert rows[0]["query_match"] == "english_long"
    assert not index.search_index(path, query, category="keyword", keyword_filter=("*CUSTOM_LAYER", "other"))


def test_strict_lookup_wins(tmp_path):
    path = tmp_path / "strict.sqlite"
    index.build_index(path, [doc("strict", PROSE), doc("short", "Disconnected holes in the flange.")])
    results = index.search_index(path, PROSE)
    assert [item["source_id"] for item in results] == ["strict"]
    assert all("english" not in k for k in results.diagnostics)


@pytest.mark.parametrize(
    "text",
    [
        "trace disconnected mounting flange guide",
        "search --text example.k",
        "How do I measure beam lengths using twelve local offset curved purple orange green yellow blue nodes?",
        PROSE + " AND bracket",
        PROSE + " 'must match'",
        PROSE + " --input",
        PROSE + " v4.12",
        PROSE + " /tmp/output.k",
        PROSE + " 其他",
        PROSE + " file.name()",
        PROSE + " suffix" * 70,
        PROSE + " " + " ".join("token" + str(i) for i in range(35)),
    ],
)
def test_no_approximation_for_operators_compact_names_and_oversize_text(text):
    assert index._long_english(text) is None


def test_multiplicity_and_punctuation_preserve_groups():
    query = PROSE.replace("mounting flange", "mounting flange’s").replace("holes", "holes—holes")
    assert index._long_english(query) == index._long_english(PROSE)


def test_dense_long_query_bounded(tmp_path, monkeypatch):
    path = tmp_path / "dense.sqlite"
    index.build_index(path, (doc(str(i), "Disconnected holes in the flange.") for i in range(2000)))
    connect = sqlite3.connect
    steps = 0

    def instrument(*args, **kwargs):
        nonlocal steps
        db = connect(*args, **kwargs)

        def progress():
            nonlocal steps
            steps += 1000
            return steps > 3_000_000

        db.set_progress_handler(progress, 1000)
        return db

    monkeypatch.setattr(index.sqlite3, "connect", instrument)
    rows = index.search_index(path, PROSE, limit=3)
    assert len(rows) == 3 and 0 < steps <= 3_000_000
    assert [r["id"] for r in rows] == sorted(r["id"] for r in rows)


def test_owned_command_rows_match_published_functions_and_fixture_lines():
    root = Path(__file__).resolve().parents[1]
    builders = list(knowledge_commands.examples())
    docs = list(knowledge_commands.documents(root, index.Document))
    command_count = len({(b, b(*args).split()[0]) for b, args, _ in builders})
    assert len(builders) >= 50 and len(docs) == command_count + len(knowledge_commands.EXAMPLES)
    for builder, args, _ in builders:
        (row,) = [
            r
            for r in docs
            if r.locator.endswith("#" + builder.__name__) and builder(*args) in r.text.splitlines()
        ]
        assert builder(*args) in row.text.splitlines()
        source = (root / "src/ls_prepost_mcp/native/commands.py").read_text(encoding="utf8")
        assert source.splitlines()[row.line_start - 1].startswith("def " + builder.__name__ + "(")
    for doc in docs[command_count:]:
        source = (root / doc.source_id).read_text(encoding="utf8")
        assert doc.text.splitlines()[1:] == source.splitlines()[doc.line_start - 1 : doc.line_end]
    assert all(
        r.visibility == "public" and r.license == "MIT" and r.version.startswith("sha256:") for r in docs
    )


def test_local_command_file_changes_do_not_enter_public_index(tmp_path):
    for relative, _, _ in knowledge_commands.EXAMPLES:
        p = tmp_path / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("measure local secret markers")
    arbitrary = tmp_path / "examples/native/private.cfile"
    arbitrary.write_text("meshing confidential")
    docs = list(knowledge_commands.documents(tmp_path, index.Document))
    assert all(r.source_id == "native-command-builders" for r in docs)
    assert "secret" not in repr(docs) and "confidential" not in repr(docs)
