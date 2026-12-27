"""A07. Host conversion and strict dispatch boundaries. No LS-PrePost execution."""
import ast
import hashlib
import json
from pathlib import Path

import pytest

from ls_prepost_mcp.automation.recipes import load_recipe, validate_parameters
from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.server import build_server
from ls_prepost_mcp.service import Service

RAW = (b"top\r\nshad\r\nmeasure axes set 0\r\nmeasure scalefactor 1\r\n"
       b"measure dist N11 N23\r\nmeasure dist N37 N11\r\n")
MODEL = b"*KEYWORD\n*NODE\n11,-1,0,2\n23,0,0,2\n37,0,1,2\n*END\n"


@pytest.fixture
def service(tmp_path):
    (tmp_path / "native.cfile").write_bytes(RAW)
    (tmp_path / "model.k").write_bytes(MODEL)
    return Service(Settings(tmp_path))


def test_recorded_measurement_generates_discoverable_candidate_and_l2_skeleton(service):
    result = JobResult.model_validate(service.record_to_recipe("native.cfile", expected_counts={"nodes": 3}))
    assert result.stage == "preparation" and result.status == "succeeded" and result.backend == "host"
    assert not result.data["executed"] and result.data["replay_status"] == "unverified"
    assert result.data["removed_view_lines"] == [1, 2] and not result.data["unverified_lines"]
    path = Path(result.data["recipe"])
    spec, code, _, _ = load_recipe(path)
    assert spec.channel == "cfile" and spec.task_id == "A07" and spec.contexts == ["batch"]
    assert spec.expected_counts == {"nodes": 3} and not spec.versions_verified
    assert spec.l2_case == "test_recording_l2.py::test_recorded_recipe"
    assert not service.find_recipe(task_id="A07")
    found, = service.find_recipe(task_id="A07", include_candidates=True)
    assert found["tier"] == "candidate" and found["reference"] == str(path)
    assert (path.parent / "source.cfile").read_bytes() == RAW
    assert render_cfile(code, validate_parameters(spec.parameters, {})).encode() == RAW[11:]
    params = validate_parameters(spec.parameters, dict(start_id=37, end_id=11))
    assert render_cfile(code, params).encode() == RAW[11:].replace(b"N11 N23", b"N37 N11")
    assert hashlib.sha256(path.read_bytes() + b"\0" + code.encode()).hexdigest() == result.data["review_sha256"]
    tree = ast.parse((path.parent / "test_recording_l2.py").read_bytes())
    assert [node.name for node in tree.body if isinstance(node, ast.FunctionDef)] == ["test_recorded_recipe"]
    assert len(result.artifacts) == 5
    for file in result.artifacts:
        assert file.verification == "verified"
        assert file.sha256 == hashlib.sha256(Path(file.path).read_bytes()).hexdigest()


def test_opaque_lines_retained_verbatim_for_explicit_trusted_replay_only(service, monkeypatch):
    raw = b"$ recording\n  unknown  x; y  \r\n" + RAW + b"genselect clear\n"
    (service.settings.workspace / "native.cfile").write_bytes(raw)
    calls = []

    def observed(language, code, **kwargs):
        calls.append((language, code, kwargs))
        return JobResult(operation="run_script", status="unverified").model_dump(mode="json")

    monkeypatch.setattr(service, "run_script", observed)
    result = service.record_to_recipe("native.cfile")
    assert not calls and result["data"]["unverified_lines"] == [2, 9]
    path = Path(result["data"]["recipe"])
    audit = json.loads((path.parent / "audit.json").read_bytes())
    assert [row["source_line"] for row in audit["retained"]] == [1, 2, 5, 6, 7, 8, 9]
    assert [row["source_line"] for row in audit["retained"] if row["kind"] == "unverified"] == [2, 9]
    replay = service.run_recipe(str(path), dict(start_id=23, end_id=37), model="model.k")
    assert replay["status"] == "unverified" and replay["data"]["recipe"]["origin"] == "user_definition_unverified"
    (language, code, options), = calls
    assert language == "cfile" and code.encode() == raw.replace(RAW[:11], b"").replace(b"N11 N23", b"N23 N37")
    assert options["context"] == "batch"
    with pytest.raises(ValueError, match="Recipe parameters"):
        service.run_recipe(str(path), dict(start_id="11;exit"), model="model.k")
    assert len(calls) == 1


def test_original_line_indices_numeric_literals_and_view_sensitive_capture(service):
    raw = ('top\r\nparameter gain -2.5e1\n  genselect node add node 11  \n'
           '  measure\t dist  N11 \tN23 \r\nprint png "plot.png"\n').encode()
    (service.settings.workspace / "native.cfile").write_bytes(raw)
    bindings = [dict(line=2, field="value", name="gain"), dict(line=3, field="entity_id", name="node"),
                dict(line=4, field="end_id", name="last")]
    result = service.record_to_recipe("native.cfile", bindings, outputs=[dict(name="plot.png",kind="png")])
    spec, template, _, _ = load_recipe(result["data"]["recipe"])
    assert spec.outputs[0].name == "plot.png"
    assert not result["data"]["removed_view_lines"] and result["data"]["unverified_lines"] == [5]
    assert result["data"]["parameters"] == dict(gain=-25.0, node=11, last=23)
    values = validate_parameters(spec.parameters, dict(gain=1.5, node=99, last=37))
    assert render_cfile(template, values).encode() == raw.replace(b"-2.5e1", b"1.5").replace(
        b"node 11", b"node 99").replace(b"N23", b"N37")


def test_literal_replay_without_bindings_preserves_unknown_and_declared_dependency_checks(service):
    source = service.settings.workspace / "native.cfile"
    source.write_bytes(RAW + b'runscript "missing.scl"\n')
    result = service.record_to_recipe("native.cfile", [])
    spec, code, _, _ = load_recipe(result["data"]["recipe"])
    assert not spec.parameters["properties"] and code.encode() == source.read_bytes()[11:]
    with pytest.raises(ValueError, match="(?i)dependency|declare|script"):
        service.run_recipe(result["data"]["recipe"], model="model.k")


@pytest.mark.parametrize("bad", [b"\0measure dist N1 N2", b"", b"top\nshad\n", b"unknown {{x}}\n",
                                 b"foo\x85bar", b"# comment\n", b"abc\n" * 10001, b"A" * (1024**2 + 1)],
                         ids=["nul","empty","views","placeholder","encoding","comment","lines","size"])
def test_invalid_recordings_create_no_candidate(service, bad):
    (service.settings.workspace / "native.cfile").write_bytes(bad)
    with pytest.raises(ValueError):
        service.record_to_recipe("native.cfile")
    assert not service.jobs.root.exists()


@pytest.mark.parametrize("binding", [dict(line=1,field="start_id",name="value"),
                                     dict(line=5,field="start_id",name="bad;name"),
                                     dict(line=5,field="text",name="field"),
                                     dict(line=True,field="value",name="value"),
                                     dict(line=99,field="end_id",name="end")])
def test_no_interpolation_of_unreviewed_lines_or_arbitrary_tokens(service, binding):
    with pytest.raises(ValueError):
        service.record_to_recipe("native.cfile", [binding])
    assert not service.jobs.root.exists()


def test_duplicate_bindings_incorrect_counts_and_unsafe_outputs(service):
    item = dict(line=5,field="start_id",name="first")
    for options in (dict(bindings=[item, item]), dict(bindings=[item,dict(item, line=6)]),
                    dict(outputs=[dict(name="../escape.k", kind="keyword")]),
                    dict(expected_counts={"nodes": True}), dict(expected_counts={"unknown": 2})):
        with pytest.raises(ValueError):
            service.record_to_recipe("native.cfile", **options)
    assert not service.jobs.root.exists()


def test_compact_direct_route_and_full_strict_schema(service):
    compact = CompactTools(service)
    description = compact.lspp_describe_operation("automation.record_to_recipe")
    assert description["migration_target_registered"] and description["legacy_until"] is None
    result = compact.lspp_run_operation("record_to_recipe", dict(recording="native.cfile"), "direct")
    assert result["status"] == "succeeded" and not result["data"]["executed"]
    tool = build_server(service.settings, "full")._tool_manager.get_tool("record_to_recipe")
    assert tool.parameters["additionalProperties"] is False
    with pytest.raises(ValueError):
        tool.fn_metadata.arg_model.model_validate(dict(recording="native.cfile", execute=True))
