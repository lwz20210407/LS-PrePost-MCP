"""A10 command examples are generated from nine reviewed, existing fragment imports."""

import ast
import hashlib
import sqlite3
from pathlib import Path

import pytest

from ls_prepost_mcp import knowledge_commands as source
from ls_prepost_mcp.knowledge import command_help
from ls_prepost_mcp.knowledge_index import Document, build_index, repository_documents
from tools.refresh_knowledge_evidence import _check_import_command, index_input_paths, index_metadata

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = Path("src/ls_prepost_mcp")
LOCATOR = "repo://src/ls_prepost_mcp/native/commands.py#import_keyword"


def test_reviewed_imports_name_existing_operations_and_fragment_files():
    declarations = source.IMPORT_CALLS
    assert len({row[3] for row in declarations}) == len(declarations) == 9
    assert {row[0] for row in declarations} == set(source.IMPORT_SOURCES)
    assert len(source.IMPORT_SOURCES) == 6
    assert {(PACKAGE / name).as_posix() for name in source.IMPORT_SOURCES} <= set(index_input_paths())
    row, = [doc for doc in source.documents(ROOT, Document) if doc.locator == LOCATOR]
    assert row.title == 'import keyword "mesh.k"'
    for name, start, end, filename, operation, topic in declarations:
        raw = (ROOT / PACKAGE / name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == source.IMPORT_SOURCES[name]
        function, = [node for node in ast.walk(ast.parse(raw)) if isinstance(node, ast.FunctionDef)
                     and node.name == operation and node.lineno <= start < end <= node.end_lineno]
        body = list(ast.walk(function))
        assignment, = [node for node in body if isinstance(node, ast.Assign) and node.lineno == start]
        variable = assignment.targets[0].id
        assert ast.unparse(assignment.value) == f"directory / {filename!r}"
        calls = [ast.unparse(node) for node in body if isinstance(node, ast.Call) and node.lineno == end]
        assert calls == [f"nc.import_keyword({variable})"]
        assert f'{topic} · {operation} ({name}:{start}-{end})\nimport keyword "{filename}"' in row.text


def test_crlf_and_source_drift_filter_only_affected_examples(tmp_path):
    folder = tmp_path / PACKAGE
    folder.mkdir(parents=True)
    for name in source.IMPORT_SOURCES:
        raw = (ROOT / PACKAGE / name).read_bytes().replace(b"\r\n", b"\n")
        (folder / name).write_bytes(raw.replace(b"\n", b"\r\n"))
    assert list(source._fragment_examples(tmp_path)) == list(source._fragment_examples(ROOT))
    with (folder / "gui_boundaries.py").open("ab") as stream:
        stream.write(b"# local-only content\n")
    (folder / "gui_segments.py").unlink()
    (folder / "unlisted.py").write_bytes(b"# local-only content\n")
    examples = "\n".join(source._fragment_examples(tmp_path))
    assert "local-only content" not in examples
    for name, _, _, filename, operation, _ in source.IMPORT_CALLS:
        allowed = name not in {"gui_boundaries.py", "gui_segments.py"}
        assert (operation in examples) == allowed
        assert (f'import keyword "{filename}"' in examples) == allowed


@pytest.fixture(scope="module")
def catalog(tmp_path_factory):
    path = tmp_path_factory.mktemp("command-catalog") / "commands.sqlite"
    rows = [doc for doc in repository_documents() if doc.category in {"command", "api"}]
    build_index(path, rows)
    return path


@pytest.mark.parametrize("query, filename, operation", [
    ("段集压力载荷", "pressure.k", "create_gui_segment_pressure"),
    ("Nonreflecting boundary", "nonreflecting.k", "create_gui_nonreflecting_boundary"),
    ("单元连接", "import-elements.k", "create_gui_elements"),
    ("Prescribed motion", "prescribed-motion.k", "create_gui_prescribed_motion"),
    ("节点载荷", "nodal-load.k", "create_gui_nodal_load"),
])
def test_command_lookup_attributes_an_import_of_an_existing_file(monkeypatch, catalog, query, filename, operation):
    monkeypatch.setenv("LSPP_KNOWLEDGE_INDEX", str(catalog))
    row, = command_help(query, limit=1)
    assert row["locator"] == LOCATOR and row["source_id"] == "native-command-builders"
    assert f'import keyword "{filename}"' in row["snippet"] and operation in row["snippet"]
    if filename == "pressure.k":
        assert "*LOAD_SEGMENT_SET" in row["snippet"] and "*DEFINE_CURVE" in row["snippet"]
    assert row["version"].startswith("sha256:") and row["evidence_level"] == "source_example"
    assert row["status"] == "reference_unverified" and row["executable"] is False
    assert not row["private"]


def test_capture_requires_all_pinned_sources(catalog, tmp_path):
    index_metadata(catalog, require_imports=True)
    with sqlite3.connect(catalog.as_uri() + "?mode=ro", uri=True) as db:
        with pytest.raises(ValueError, match="source missing or changed"):
            _check_import_command(db, tmp_path)


@pytest.mark.parametrize("mutation", [
    "UPDATE documents SET title='drift' WHERE locator=?",
    "UPDATE search_terms SET terms='extra tokens' WHERE id IN (SELECT id FROM documents WHERE locator=?)",
    "DELETE FROM documents WHERE locator=?",
])
def test_capture_rejects_tampering_with_command_or_terms(catalog, tmp_path, mutation):
    copy = tmp_path / "edited.sqlite"
    copy.write_bytes(catalog.read_bytes())
    with sqlite3.connect(copy) as db:
        assert db.execute(mutation, (LOCATOR,)).rowcount == 1
    with pytest.raises(ValueError, match="Indexed import command"):
        index_metadata(copy, require_imports=True)
