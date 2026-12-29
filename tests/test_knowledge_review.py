"""A10 review regressions, including old indexes with inherited solver claims."""
import pytest

from ls_prepost_mcp import knowledge_index
from ls_prepost_mcp.domain.model.keyword_docs import VERIFIED_R11, _verified
from ls_prepost_mcp.keyword_documentation import KeywordField, KeywordWithoutFields
from ls_prepost_mcp.knowledge import (
    command_help,
    keyword_fields,
    search_commands,
    search_docs,
    search_knowledge,
    search_workflows,
)
from ls_prepost_mcp.knowledge_index import Document, build_index, repository_documents


def field(card, name="pid", proof=None):
    return KeywordField(card, None, 0, name, 0, 10, "Identifier", [], None,
                        proof or dict(evidence="documented"), "MIT", "example")


def install(tmp_path, monkeypatch, docs=(), fields=()):
    path = tmp_path / "test.sqlite"
    build_index(path, docs, fields)
    monkeypatch.setenv("LSPP_KNOWLEDGE_INDEX", str(path))
    return path


@pytest.mark.parametrize("parent,child", [
    ("*PART", "*PART_COMPOSITE"),
    ("*MAT_ELASTIC", "*MAT_ELASTIC_FLUID"),
    ("*CONSTRAINED_JOINT", "*CONSTRAINED_JOINT_GEARS"),
])
def test_a_solver_check_is_scoped_to_the_exact_keyword(parent, child):
    assert _verified(parent) == VERIFIED_R11[parent]
    assert child not in VERIFIED_R11 and _verified(child) is None


def test_old_index_cannot_republish_inherited_solver_claim_as_local_verification(tmp_path, monkeypatch):
    claim = dict(evidence="verified", detail=VERIFIED_R11["*PART"], attribution="Claude keyword_docs provider")
    install(tmp_path, monkeypatch, fields=[field("*PART", proof=claim), field("*PART_COMPOSITE", proof=claim)])
    exact, inherited = keyword_fields("PART", "pid")
    assert all(row["evidence_level"] == "documented" for row in (exact, inherited))
    assert exact["keyword_field"]["solver_status"] == claim
    historical = inherited["keyword_field"]["solver_status"]
    assert historical["evidence"] == "documented" and not historical["detail"]
    assert "verification_attribution" not in inherited


def test_scope_does_not_expose_private_exact_match_or_broaden_known_family(tmp_path, monkeypatch):
    install(tmp_path, monkeypatch, fields=[field("*PARTICLE_BLAST"), field("*PART_COMPOSITE"), field("*PART")])
    assert [row["keyword_field"]["entity_key"] for row in keyword_fields("PART", "pid")] == [
        "*PART", "*PART_COMPOSITE"]
    assert len(keyword_fields("PAR", "pid")) == 3


def test_keyword_field_normalizes_only_surrounding_spaces(tmp_path, monkeypatch):
    install(tmp_path, monkeypatch, fields=[field("*CONTACT_ERODING", "sfs")])
    assert keyword_fields(" *CONTACT_ERODING ", " SFS ") == keyword_fields("CONTACT_ERODING", "SFS")
    for bad in ("S FS", " ", "SFS."):
        with pytest.raises(ValueError):
            keyword_fields("CONTACT_ERODING", bad)


def test_public_command_table_is_documentation_not_a_source_example(tmp_path, monkeypatch):
    docs = list(repository_documents())
    catalogue = [d for d in docs if d.source_id == "library-cfile-support"]
    assert len(catalogue) == 1246 and any("Who even knows?" in d.text for d in catalogue)
    builder = next(d for d in docs if d.source_id == "native-command-builders" and "import keyword" in d.text)
    marker = next(d for d in catalogue if "Who even knows?" in d.text)
    install(tmp_path, monkeypatch, [builder, marker])
    item, = command_help("Who even knows")
    assert item["evidence_level"] == "documented" and item["executable"] is False
    assert item["version"] == "sha256:" + item["sha256"]
    assert item["line_start"] == marker.line_start and "Who even knows?" not in item["snippet"]
    actual = command_help("import keyword")[0]
    assert actual["evidence_level"] == "source_example" and actual["locator"] == builder.locator


def test_command_source_cannot_be_claimed_from_the_name_alone(tmp_path, monkeypatch):
    install(tmp_path, monkeypatch, [Document("native-command-builders", "command", "madeup", "example",
            "repo://src/ls_prepost_mcp/native/commands.py#madeup", "MIT", "public", "sha256:" + "a" * 64)])
    item, = search_docs("madeup")
    assert item["evidence_level"] == "documented"


def test_private_command_stays_hidden_without_an_explicit_request(tmp_path, monkeypatch):
    install(tmp_path, monkeypatch, [Document("private", "command", "privatecmd", "doc text",
                      "local://manual99", "copyright", "private", "v9")])
    assert command_help("privatecmd") == []
    hit, = command_help("privatecmd", include_private=True)
    assert hit["private"] and hit["evidence_level"] == "documented" and hit["version"] == "v9"


def test_private_read_cannot_be_relocated_under_checkout(tmp_path, monkeypatch):
    inner = tmp_path / "checkout"
    inner.mkdir()
    index = install(tmp_path, monkeypatch, [Document("manual", "command", "privatecmd", "text",
                                          "local://x", "copyright", "private")])
    moved = inner / index.name
    moved.write_bytes(index.read_bytes())
    monkeypatch.setattr(knowledge_index, "REPOSITORY", inner)
    monkeypatch.setenv("LSPP_KNOWLEDGE_INDEX", str(moved))
    with pytest.raises(ValueError, match="outside"):
        search_docs("privatecmd", include_private=True)


def test_unmatched_query_carries_expansion_without_inventing_results(tmp_path, monkeypatch):
    install(tmp_path, monkeypatch, [Document("doc", "command", "other", "absent", "repo://other", "MIT", "public")])
    rows = search_docs("旋转")
    assert rows == [] and rows.diagnostics["search_executed"]
    assert {"term": "旋转", "english": ["rotate", "rotation"]} in rows.diagnostics["query_expansion"]


def test_legacy_routes_keep_evidence_and_source_identity(tmp_path, monkeypatch):
    monkeypatch.delenv("LSPP_KNOWLEDGE_INDEX", raising=False)
    for hits in (search_knowledge("DataCenter"), search_commands("runpython"), search_workflows("ball_plate"),
                 search_workflows("mesh a box")):
        assert hits
        for row in hits:
            assert row["locator"] and row["source_id"] and row["version"]
            assert row["evidence_level"] in ("documented", "source_example")
    install(tmp_path, monkeypatch, [Document("doc", "user_guide", "reference", "api reference",
                                          "repo://example.md", "MIT", "public")])
    assert search_knowledge("reference") == search_docs("reference")
    row, = search_knowledge("reference")
    assert row["evidence_level"] == "documented" and row["version"] == "sha256:" + row["sha256"]


def test_provider_gap_is_an_attributed_diagnostic_without_synthetic_source_lines(tmp_path, monkeypatch):
    path = tmp_path / "gap.sqlite"
    card = KeywordWithoutFields("*XYZGAP", "fixture", "no_cards", [])
    build_index(path, [], fieldless=[card])
    monkeypatch.setenv("LSPP_KNOWLEDGE_INDEX", str(path))
    rows = keyword_fields("*XYZGAP", "missing")
    assert rows == []
    assert rows.diagnostics["keyword_without_fields"] == dict(
        entity_key="*XYZGAP", provider_structure="no_cards", verdict="unreviewed", version="fixture",
        source_id="keyword_docs:*XYZGAP", locator="keyword_docs://*XYZGAP")
    hit, = search_docs("XYZGAP")
    assert hit["locator"] == "keyword_docs://*XYZGAP"
    assert "line_start" not in hit and "line_end" not in hit
