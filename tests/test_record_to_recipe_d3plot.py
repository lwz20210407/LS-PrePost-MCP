"""Recorded d3plot viewing commands are opt-in batch candidates, never executed by import."""

import json
import runpy
from pathlib import Path

import pytest

from ls_prepost_mcp.automation.recipes import load_recipe, validate_parameters
from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.server import build_server
from ls_prepost_mcp.service import Service

IMAGE = dict(name="result.png", kind="png")
RAW = ('isometric x\r\nac\r\n  state\t16\r\nfringe 1\r\npfringe\r\n'
       'print png "result.png" opaque enlisted "OGL1x1"\r\n').encode()


@pytest.fixture
def recorder(tmp_path, monkeypatch):
    (tmp_path / "view.cfile").write_bytes(RAW)
    calls = []

    def intercept(self, language, code, **options):
        calls.append((language, code, options))
        return JobResult(operation="run_script", status="succeeded", backend="lsprepost",
                         data={"native_echo": {"errors": [], "decoding_lossy": False}}).model_dump(mode="json")

    monkeypatch.setattr(Service, "run_script", intercept)
    return Service(Settings(tmp_path)), calls


@pytest.mark.parametrize("mode,window", [("opaque", "OGL1x1"), ("nogamma", "PlotWindow-1")])
def test_png_recognition_requires_the_native_builders_exact_syntax(mode, window):
    from ls_prepost_mcp.automation.recorded_recipes import _png_output

    line = nc.print_png("result.png", mode, window)
    assert _png_output(" \t" + line + "\r\n") == IMAGE
    for invalid in (line.replace(mode, "typo"), line.replace(window, "other"), line + " extra",
                    line.replace("png ", "png  "), line.replace("result.png", "result.txt")):
        assert _png_output(invalid) is None


def test_d3plot_dispatch_binds_state_and_component_with_image_contract(recorder):
    service, calls = recorder
    response = service.record_to_recipe("view.cfile", file_type="d3plot", expected_counts={"states": 24})
    data = response["data"]
    assert not calls and data["executed"] is False and data["replay_status"] == "unverified"
    assert data["parameters"] == dict(state=16, fringe=1) and data["outputs"] == [IMAGE]
    assert data["file_type"] == "d3plot" and data["unverified_lines"] == data["removed_view_lines"] == []
    assert data["bindings"] == [dict(line=3, field="state", name="state"),
                                dict(line=4, field="fringe", name="fringe")]
    path = Path(data["recipe"])
    spec, text, _, _ = load_recipe(path, review_sha256=data["review_sha256"])
    assert spec.input_kind == "d3plot" and spec.contexts == ["batch"] and not spec.versions_verified
    assert render_cfile(text, validate_parameters(spec.parameters, {})).encode() == RAW
    audit = json.loads((path.parent / "audit.json").read_bytes())
    assert audit["recorded_images"] == [IMAGE] and audit["view_sensitive"]
    with pytest.raises(ValueError, match="model kind"):
        service.run_recipe(str(path), model="d3plot", review_sha256=data["review_sha256"])
    assert not calls
    result = service.run_recipe(str(path), parameters=dict(state=24, fringe=20), file_type="d3plot",
                                model="d3plot", review_sha256=data["review_sha256"])
    assert result["data"]["recipe"]["parameters"] == dict(state=24, fringe=20)
    (language, code, options), = calls
    assert language == "cfile" and options["file_type"] == "d3plot" and options["outputs"] == [IMAGE]
    assert code.encode() == RAW.replace(b"\t16", b"\t24").replace(b"fringe 1", b"fringe 20")


@pytest.mark.parametrize("params", [
    dict(state=0), dict(state=25), dict(state=1.5), dict(state=True), dict(state="1;exit"),
    dict(fringe=0), dict(fringe=10000), dict(fringe=False), dict(component=3),
])
def test_invalid_frame_or_component_rejected_before_dispatch(recorder, params):
    service, calls = recorder
    data = service.record_to_recipe("view.cfile", expected_counts={"states": 24}, file_type="d3plot")["data"]
    with pytest.raises(ValueError, match="Recipe parameters"):
        service.run_recipe(data["recipe"], model="d3plot", file_type="d3plot", parameters=params)
    assert not calls


@pytest.mark.parametrize("options", [
    dict(file_type="d3part"), dict(file_type=None), dict(file_type="d3plot", expected_counts={"states": 15}),
    dict(file_type="d3plot", outputs=[dict(name="result.png", kind="text")]),
    dict(file_type="keyword", bindings=[dict(line=3, field="state", name="frame")]),
])
def test_wrong_model_or_output_contract_leaves_no_partial_candidate(recorder, options):
    service, calls = recorder
    with pytest.raises(ValueError):
        service.record_to_recipe("view.cfile", **options)
    assert not calls and not service.jobs.root.exists()


def test_generated_d3plot_test_dispatches_the_reviewed_result_model(recorder, monkeypatch):
    service, calls = recorder
    data = service.record_to_recipe("view.cfile", file_type="d3plot")["data"]
    path = Path(data["recipe"])
    monkeypatch.setattr(Settings, "from_env", lambda: service.settings)
    monkeypatch.setenv("LSPP_RECORDING_MODEL", "d3plot")
    monkeypatch.setenv("LSPP_RECORDING_PARAMETERS", '{"state":12,"fringe":17}')
    monkeypatch.setenv("LSPP_REVIEWED_RECORDING_SHA256", data["review_sha256"])
    runpy.run_path(str(path.parent / "test_recording_l2.py"))["test_recorded_recipe"]()
    (_, code, options), = calls
    assert "state\t12" in code and "fringe 17" in code and options["file_type"] == "d3plot"


def test_repeated_state_requires_explicit_line_selection(recorder):
    service, _ = recorder
    source = service.settings.workspace / "view.cfile"
    source.write_bytes(b"state 2\r\n" + RAW)
    result = service.record_to_recipe("view.cfile", file_type="d3plot")
    assert result["data"]["parameters"] == {"fringe": 1}
    assert any("explicit line bindings" in warning and "state" in warning for warning in result["warnings"])
    binding = dict(line=4, field="state", name="frame")
    value = service.record_to_recipe("view.cfile", file_type="d3plot", bindings=[binding])
    assert not value["warnings"]
    spec, code, _, _ = load_recipe(value["data"]["recipe"])
    assert render_cfile(code, validate_parameters(spec.parameters, {"frame": 9})).encode() == (
        source.read_bytes().replace(b"\t16", b"\t9")
    )


def test_literal_replay_keeps_unsubstituted_commands_and_explicit_empty_outputs(recorder):
    service, _ = recorder
    result = service.record_to_recipe("view.cfile", bindings=[], outputs=[], file_type="d3plot")
    spec, code, _, _ = load_recipe(result["data"]["recipe"])
    assert code.encode() == RAW and not spec.outputs and not spec.parameters["properties"]
    assert any("lack matching output checks" in note for note in result["warnings"])


@pytest.mark.parametrize("name", ["../outside.png", "NUL.png", "lspost.png", "C:/pictures/result.png", "view.csv"])
def test_invalid_image_names_remain_unverified_without_guessing_a_safe_destination(recorder, name):
    service, _ = recorder
    original = RAW.replace(b"result.png", name.encode())
    (service.settings.workspace / "view.cfile").write_bytes(original)
    result = service.record_to_recipe("view.cfile", file_type="d3plot")
    data = result["data"]
    assert data["unverified_lines"] == [6] and data["removed_view_lines"] == []
    spec, code, _, _ = load_recipe(data["recipe"])
    assert not spec.outputs and render_cfile(code, data["parameters"]).encode() == original


@pytest.mark.parametrize("extra", ["state 0", "state 2;exit", "fringe 10000", "fringe 1.5", "fringe 3 extra"])
def test_unsupported_result_commands_are_never_rewritten(recorder, extra):
    service, _ = recorder
    source = extra.encode() + b"\r\n" + RAW
    (service.settings.workspace / "view.cfile").write_bytes(source)
    result = service.record_to_recipe("view.cfile", file_type="d3plot")
    assert result["data"]["unverified_lines"] == [1]
    _, code, _, _ = load_recipe(result["data"]["recipe"])
    assert render_cfile(code, dict(state=2, fringe=17)).splitlines()[0] == extra


@pytest.mark.parametrize("source", [
    RAW.replace(b"\r\n", b"\r"),
    RAW.replace(b"pfringe\r\n", b"pfringe\r"),
    RAW.replace(b"\r\n", b"\n"),
])
def test_view_sensitive_line_endings_retain_camera_and_original_bytes(recorder, source):
    service, calls = recorder
    (service.settings.workspace / "view.cfile").write_bytes(source)
    data = service.record_to_recipe("view.cfile", file_type="d3plot")["data"]
    assert not calls and data["outputs"] == [IMAGE] and data["removed_view_lines"] == []
    path = Path(data["recipe"])
    audit = json.loads((path.parent / "audit.json").read_bytes())
    assert audit["view_sensitive"] and audit["unverified_lines"] == []
    assert [row["source_line"] for row in audit["retained"]] == list(range(1, 7))
    spec, text, _, _ = load_recipe(path, review_sha256=data["review_sha256"])
    assert render_cfile(text, validate_parameters(spec.parameters, {})).encode() == source


def test_compound_print_line_keeps_views_even_when_unverified(recorder):
    service, _ = recorder
    original = b'top\npfringe; print png "example.png" opaque enlisted "OGL1x1"\n'
    (service.settings.workspace / "view.cfile").write_bytes(original)
    result = service.record_to_recipe("view.cfile", file_type="d3plot")
    assert result["data"]["unverified_lines"] == [2] and not result["data"]["removed_view_lines"]
    _, code, _, _ = load_recipe(result["data"]["recipe"])
    assert code.encode() == original


@pytest.mark.parametrize("name", ["other.PNG", "result.png", "RESULT.png"])
def test_print_contracts_require_unique_local_destinations(recorder, name):
    service, _ = recorder
    additional = nc.print_png(name, "nogamma", "PlotWindow-1")
    (service.settings.workspace / "view.cfile").write_bytes(RAW + additional.encode())
    result = service.record_to_recipe("view.cfile", file_type="d3plot")
    if name == "other.PNG":
        assert result["data"]["outputs"] == [IMAGE, dict(name=name, kind="png")]
    else:
        assert result["data"]["outputs"] == [] and result["warnings"]


def test_both_profiles_accept_explicit_result_model_kind(recorder):
    service, calls = recorder
    args = dict(recording="view.cfile", file_type="d3plot")
    tool = build_server(service.settings, "full")._tool_manager.get_tool("record_to_recipe")
    assert tool.parameters["properties"]["file_type"]["enum"] == ["keyword", "d3plot"]
    assert tool.fn_metadata.arg_model.model_validate(args).file_type == "d3plot"
    result = CompactTools(service).lspp_run_operation("record_to_recipe", args, "direct")
    assert result["data"]["file_type"] == "d3plot" and result["data"]["outputs"] == [IMAGE] and not calls
