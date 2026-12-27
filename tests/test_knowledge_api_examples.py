"""Public scripting references are excerpts of reviewed project sources, never vendor manuals."""

import hashlib
import sqlite3
from pathlib import Path

import pytest

from ls_prepost_mcp import knowledge_api as api
from ls_prepost_mcp.knowledge import search_docs
from ls_prepost_mcp.knowledge_index import Document, build_index, repository_documents
from tools.refresh_knowledge_evidence import index_input_paths, index_metadata

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def examples():
    docs = [d for d in repository_documents() if d.category == "api"]
    assert len(docs) == len(api.EXAMPLES) == len({d.title for d in docs}) == 25
    return docs


@pytest.fixture(scope="module")
def catalog(examples, tmp_path_factory):
    path = tmp_path_factory.mktemp("catalog") / "calls.sqlite"
    build_index(path, examples)
    return path


def test_public_lines_and_revision_are_reproducible(examples):
    assert len(api.SOURCES) == 7 and set(api.SOURCES) <= set(index_input_paths())
    assert {doc.locator.removeprefix("repo://") for doc in examples} == set(api.SOURCES)
    for doc in examples:
        path = ROOT / doc.locator.removeprefix("repo://")
        assert path.resolve() == path and path.is_relative_to(ROOT)
        raw = path.read_bytes().replace(b"\r\n", b"\n")
        assert doc.version == "sha256:" + hashlib.sha256(raw).hexdigest()
        assert doc.license == "MIT" and doc.visibility == "public"
        assert 1 <= doc.line_start <= doc.line_end <= len(raw.splitlines())
        source = raw.decode().splitlines()[doc.line_start - 1:doc.line_end]
        assert doc.text.partition("\n")[2] == "\n".join(source)
        name = doc.title.rsplit(".", 1)[-1]
        assert name + "(" in doc.text and len(doc.text) < 600


def test_every_direct_api_query_finds_its_declared_call_site_first(monkeypatch, catalog, examples):
    monkeypatch.setenv("LSPP_KNOWLEDGE_INDEX", str(catalog))
    for doc in examples:
        row, = search_docs(doc.title + "()", category="api", limit=1)
        assert (row["title"], row["locator"]) == (doc.title, doc.locator)
        assert row["evidence_level"] == "source_example" and "Source hash" in row["evidence_scope"]
        assert row["status"] == "reference_unverified" and row["executable"] is False
        assert row["private"] is False and row["snippet"] == doc.text


@pytest.mark.parametrize("question, title", [
    ("SCL 从 binout 读取整数数组", "SCLBinoutReadIntArray"),
    ("SCL 内部索引和用户节点编号转换", "SCLGetInternalID"),
    ("Python 命令返回的数值个数", "LsPrePost.cmd_result_get_value_count"),
    ("SCL result state time array", "SCLGetDataCenterFloatArray"),
    ("cmd_result_get_value", "LsPrePost.cmd_result_get_value"),
    ("get_data", "DataCenter.get_data"),
    ("LsPrePost.switch_state", "LsPrePost.switch_state"),
])
def test_language_and_method_lookup(question, title, catalog, monkeypatch):
    monkeypatch.setenv("LSPP_KNOWLEDGE_INDEX", str(catalog))
    matches = search_docs(question, category="api", limit=3)
    assert title in [row["title"] for row in matches]


def test_private_manual_cannot_masquerade_as_project_code(tmp_path, monkeypatch, examples):
    example = next(d for d in examples if d.title == "SCLGetInternalID")
    manual = Document(api.SOURCE_ID, "api", example.title, "SecretPrivateMarker", example.locator,
                      "MIT", "private", example.version, example.line_start, example.line_end)
    path = tmp_path / "mixed.sqlite"
    build_index(path, [*examples, manual])
    monkeypatch.setenv("LSPP_KNOWLEDGE_INDEX", str(path))
    assert not search_docs("SecretPrivateMarker", category="api")
    row, = search_docs("SecretPrivateMarker", category="api", include_private=True)
    assert row["evidence_level"] == "documented" and row["private"] is True
    with pytest.raises(ValueError, match="public-only"):
        index_metadata(path)


def test_reference_and_bilingual_examples_share_results_without_displacing_named_calls(
        tmp_path, monkeypatch, examples):
    example = next(d for d in examples if d.title == "SCLGetDataCenterFloatArray")
    manual = Document("manual", "api", "Array reference",
                      "SCLGetDataCenterFloatArray SCL 浮点数组 " + "details " * 100,
                      "local://manual", "private", "private")
    path = tmp_path / "references.sqlite"
    build_index(path, [example, manual])
    monkeypatch.setenv("LSPP_KNOWLEDGE_INDEX", str(path))
    references = search_docs("SCL 浮点数组", category="api", include_private=True)
    assert [row["evidence_level"] for row in references] == ["documented", "source_example"]
    direct = search_docs("SCLGetDataCenterFloatArray 浮点数组", category="api", include_private=True)
    assert [row["title"] for row in direct] == [example.title, manual.title]
    row, = search_docs("SCL 浮点数组", category="api")
    assert row["title"] == example.title and not row["private"]


def test_build_never_executes_or_publishes_local_replacements(tmp_path):
    target = tmp_path / api.EMBEDDED
    target.parent.mkdir(parents=True)
    target.write_bytes((ROOT / api.EMBEDDED).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert list(api.documents(tmp_path, Document))
    marker = tmp_path / "executed"
    target.write_text(f'open({str(marker)!r}, "w").close()\n', encoding="utf8")
    target.with_name("unrelated.py").write_text("SCLGetInternalID(123,NODE)", encoding="ascii")
    assert not list(api.documents(tmp_path, Document)) and not marker.exists()


def test_symlink_source_is_excluded_even_when_bytes_match(tmp_path):
    link = tmp_path / api.MOTION
    link.parent.mkdir(parents=True)
    try:
        link.symlink_to(ROOT / api.MOTION)
    except OSError:
        pytest.skip("Local symlink creation unavailable")
    assert not list(api.documents(tmp_path, Document))


def test_release_catalog_requires_exact_reviewed_set(catalog):
    metadata, lookup = index_metadata(catalog)
    assert metadata["categories"] == {"api": 25} and len(lookup) == 25
    assert {row["source_id"] for row in lookup.values()} == {api.SOURCE_ID}


@pytest.mark.parametrize("sql", [
    "DELETE FROM documents WHERE title='SCLGetInternalID'",
    "UPDATE documents SET title='VendorManual' WHERE title='SCLGetInternalID'",
    "UPDATE documents SET line_end=line_end+1",
    "UPDATE documents SET text='modified'",
    "UPDATE documents SET visibility='private'",
    "UPDATE search_terms SET terms='changed'",
    "INSERT INTO search_terms SELECT id, terms FROM search_terms LIMIT 1",
])
def test_release_refuses_changed_api_content_or_search_terms(sql, tmp_path, catalog):
    path = tmp_path / "damaged.sqlite"
    path.write_bytes(catalog.read_bytes())
    with sqlite3.connect(path) as db:
        db.execute(sql)
    with pytest.raises(ValueError, match="public-only|Public API"):
        index_metadata(path)


def test_public_api_release_rejects_unregistered_document(examples, tmp_path):
    extra = Document("local-export", "api", "Injected", "unreviewed", "local://external", "MIT", "public")
    path = tmp_path / "unregistered.sqlite"
    build_index(path, [*examples, extra])
    with pytest.raises(ValueError, match="Public API"):
        index_metadata(path)
