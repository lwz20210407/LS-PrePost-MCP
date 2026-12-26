"""Small owned decks for the public-corpus source diagnostics."""

import json
from unittest.mock import Mock

import pytest

from ls_prepost_mcp.domain.model.deck import KeywordDeck
from ls_prepost_mcp.domain.model.schema import Unsupported
from tools import diagnose_public_corpus as cli
from tools.keyword_diagnostics import source_diagnostics

SET = "*SET_NODE_GENERAL\n      1001\n$ comment\n   SALEFAC         2         1\n"
MESH = "*ALE_STRUCTURED_MESH\n         2         1       123       321\n         4         4         4         1\n"
PARAMS = "*PARAMETER_EXPRESSION\n$ expression\nR     load 2*&stim\nR      dep &load+1\n"


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "execution_identity", lambda **kw: {})
    service = Mock(side_effect=AssertionError("Offline preflight instantiated Service"))
    monkeypatch.setattr(cli, "Service", service)

    def check(text, children=None, *, status="needs_review"):
        folder = tmp_path / "original"
        folder.mkdir()
        main = folder / "main.k"
        for name, body in {"main.k": "*KEYWORD\n" + text + "*END\n", **(children or {})}.items():
            (folder / name).write_text(body, encoding="ascii")
        output = tmp_path / "out"
        rc = cli.main(["--model", str(main), "--output", str(output)])
        record = json.loads((output / "diagnostic.json").read_text(encoding="utf8"))
        assert record["status"] == status
        assert rc == (0 if status == "offline_only" else 1)
        assert record["originals_unchanged"] and record["directory_listing_unchanged"]
        assert record["native_requested"] is False
        service.assert_not_called()
        return record
    return check


def test_expression_and_dependent_lines(run):
    diagnostics = run(PARAMS)["input_diagnostics"]
    assert [(i["file"], i["keyword_line"], i["line"], i["kind"], i["owner"], i["target"])
            for i in diagnostics["issues"]] == [
        ("main.k", 2, 4, "undefined_parameter", "load", "stim"),
        ("main.k", 2, 5, "unresolved_dependency", "dep", "load"),
    ]


def test_direct_curve_references_on_multiple_rows(run):
    body = "*DEFINE_CURVE_TITLE\nsample\n         3\n$ points\n" + f"{0:20}{'&stim':>20}\n1.0,&stim\n"
    diagnostics = run(body)["input_diagnostics"]
    assert [(i["line"], i["kind"], i["owner"], i["field"], i["target"])
            for i in diagnostics["issues"]] == [
        (6, "undefined_parameter", 3, "ordinate", "stim"),
        (7, "undefined_parameter", 3, "ordinate", "stim"),
    ]


def test_defined_parameter_in_parent(run):
    record = run("*PARAMETER\nR     stim       0.5\n*INCLUDE\nparams.k\n",
                 {"params.k": PARAMS + "*DEFINE_CURVE\n         3\n1.0,&stim\n"}, status="offline_only")
    assert record["input_diagnostics"]["issues"] == []


def test_nested_reference_has_source_and_chain(run):
    pytest.importorskip("ansys.dyna.core")
    record = run("*INCLUDE\nmesh.k\n", {"mesh.k": "*INCLUDE\nsets.k\n", "sets.k": SET})
    diagnostics = record["input_diagnostics"]
    assert diagnostics["issues"] == [
        dict(file="sets.k", keyword="*SET_NODE_GENERAL", keyword_line=1, line=4,
             kind="missing_source_mesh_id", owner=1001, option="SALEFAC", target=2,
             target_keyword="*ALE_STRUCTURED_MESH")
    ]
    assert [(x["file"], x["line"], x["child"]) for x in diagnostics["include_edges"]] == [
        ("main.k", 3, "mesh.k"), ("mesh.k", 2, "sets.k")
    ]


def test_later_mesh_definition_and_after_end(run):
    pytest.importorskip("ansys.dyna.core")
    report = run(SET + MESH + "*END\n" + SET.replace("         2", "         7"), status="offline_only")
    assert report["input_diagnostics"]["mesh_ids"] == [2]
    assert report["input_diagnostics"]["issues"] == []


def test_unverifiable_layout_never_implies_a_missing_mesh(run, monkeypatch):
    original = KeywordDeck.layout

    def fail_mesh(deck, block):
        if block.name == "*ALE_STRUCTURED_MESH":
            raise Unsupported("Unsupported layout")
        return original(deck, block)

    monkeypatch.setattr(KeywordDeck, "layout", fail_mesh)
    diagnostics = run(MESH + SET)["input_diagnostics"]
    assert diagnostics["status"] == "incomplete"
    assert diagnostics["issues"] == []
    assert diagnostics["limitations"][0]["keyword"] == "*ALE_STRUCTURED_MESH"


@pytest.mark.parametrize("pid", [2, 3])
def test_overlapping_part_namespaces_are_not_deduplicated(run, pid):
    pytest.importorskip("ansys.dyna.core")
    body = "*PART\none\n         1         1         1\ntwo\n         2         1         1\n"
    report = run(body + f"*ICFD_PART\n{pid:10}         1         1\n",
                 status="needs_review" if pid == 2 else "offline_only")
    issues = report["input_diagnostics"]["issues"]
    if pid == 2:
        assert len(issues) == 1 and issues[0]["kind"] == "shared_structural_icfd_pid"
        assert issues[0]["structural"][0]["line"] == 6
        assert issues[0]["icfd"][0]["line"] == 8
    else:
        assert issues == []


def test_missing_include_cannot_be_diagnosed_as_missing_id(run):
    report = run(SET + "*INCLUDE\nmissing.k\n", status="input_limited")
    assert not report["input_tree"]["ok"]
    assert "input_diagnostics" not in report


@pytest.mark.parametrize("body", [
    "*END\n*INCLUDE\nmissing.k\n",
    "    *INCLUDE\nmissing.k\n",
    "*INCLUDE_PATH\nmissing_dir\n*INCLUDE\nsub.k\n",
    "*INCLUDE_PATH\nmissing_dir\n*INCLUDE_TRANSFORM\nsub.k\n\n\n\n\n",
    "*INCLUDE\n$" + "{FILE}\n",
])
def test_incomplete_inputs_do_not_report_a_clean_preflight(run, body):
    record = run(body, {"sub.k": "*END\n"}, status="input_limited")
    assert record["preflight"] in ("input_snapshot_rejected", "input_placeholder")


def test_commented_out_include_is_allowed(run):
    run("*INCLUDE\n$ disabled alternative\n", status="offline_only")


@pytest.mark.parametrize("definition,kind", [
    ("*PARAMETER_EXPRESSION\nRx,&other\n", "unresolved_dependency"),
    ("*PARAMETER\nCx,garbage\n", "non_numeric_curve_field"),
])
def test_declared_curve_value_is_not_an_absent_parameter(run, definition, kind):
    report = run(definition + "*DEFINE_CURVE\n1\n0,&x\n")
    issue = report["input_diagnostics"]["issues"][-1]
    assert (issue["kind"], issue["target"]) == (kind, "x")


def test_malformed_parameter_warning_is_not_discarded(run):
    report = run("*PARAMETER\nQname,2\n")
    assert report["input_diagnostics"]["limitations"] == [dict(kind="additional_parser_warnings", count=1)]


def test_source_bytes_are_bound_to_the_preflight(tmp_path):
    source = tmp_path / "main.k"
    source.write_text("*KEYWORD\n*END\n")
    _, identities = cli.input_tree(source, [source], keyword=True)
    source.write_text("*KEYWORD\n*END\n$ added\n")
    with pytest.raises(ValueError, match="preflight inventory"):
        source_diagnostics(source, identities, (tmp_path,))


def test_model_outputs_and_native_opt_in_are_constrained(tmp_path):
    source = tmp_path / "main.k"
    source.write_text("*KEYWORD\n*END\n")
    for output, extra in [(tmp_path / "bad", []), (tmp_path.parent / "bad", ["--run-native", "--executable", "x"])]:
        with pytest.raises(SystemExit):
            cli.main(["--model", str(source), "--output", str(output), *extra])


def test_transform_admission_is_offline_only(tmp_path, monkeypatch):
    source = cli.ROOT / "examples/native/include_transform/main.k"
    monkeypatch.setattr(cli, "execution_identity", lambda **kw: {})
    output = tmp_path / "diagnostic"
    assert cli.main(["--model", str(source), "--output", str(output)]) == 0
    record = json.loads((output / "diagnostic.json").read_text(encoding="utf8"))
    assert record["status"] == "offline_only"
    assert record["preflight"] == "transform_requires_round_trip"
    assert record["input_tree"]["unsupported_native_variants"] == ["*INCLUDE_TRANSFORM"]
