"""A07. Tie each opaque GUI command to the D65 batch input without launching LS-PrePost."""

import json
import runpy
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from recording_replay_identity import digest, verify_current_capture

from ls_prepost_mcp.automation.recipes import load_recipe
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/a07-recording-review"
TRACE = (EVIDENCE / "opaque.json").read_bytes().replace(b"\r\n", b"\n")


def unique_line(stream, command):
    line, = [i for i, row in enumerate(stream.splitlines(keepends=True), 1) if row == command]
    return line


@pytest.mark.parametrize("case, removed, position, command, echo", [
    ("panels", [1, 2], 7, b"genselect clear\r\n", (21, 781)),
    ("bolt", [3, 4], 10, b"range avgfrng none\r\n", (14, 329)),
])
def test_unknown_command_reaches_the_batch_input_once(tmp_path, monkeypatch, case, removed, position, command, echo):
    assert digest(TRACE) == "9b4d8b8ed4d0ebf71d8911696f728b0f9560413f25ab211c9fb043c6cbcc6452"
    trace = json.loads(TRACE)[case]
    run = json.loads((EVIDENCE / f"{case}.json").read_bytes())
    raw = b"".join(row["command"].encode() + b"\r\n" for row in run["capture"]["lines"])
    verify_current_capture(run, raw)
    assert trace["source"] == digest(raw) and trace["unknown_sha256"] == digest(command)
    assert trace["source_line"] == unique_line(raw, command) == position
    assert trace["conversion"]["full"]["input"] == "native.cfile"
    compact = run["conversions"]["compact"]
    if case == "panels":
        name, kind, model = "source.cfile", "keyword", "panels.k"
        inputs, signature = 1, run["model"]
        assert run["handoff"]["frozen"] == digest(raw)
        opener = b'open keyword "input_data"\n'
        options = dict(bindings=run["bindings"], expected_counts=dict(nodes=6, elements=2))
    else:
        name, kind, model = "native.cfile", "d3plot", "d3plot"
        inputs, signature = run["source"]["files"], run["source"]["family_sha256"]
        opener = b'openc d3plot "d3plot"\n'
        options = dict(expected_counts=dict(nodes=2126, elements=1502, states=102))

    assert trace["conversion"]["compact"]["input"] == name
    folder = tmp_path / "recordings"
    folder.mkdir()
    source = folder / name
    source.write_bytes(raw)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    with pytest.raises(ValueError, match="outside the configured allowed roots"):
        Service(Settings(workspace)).record_to_recipe(str(source), file_type=kind, **options)
    service = Service(Settings(workspace, allowed_roots=(folder,)))
    fixed = UUID(hex=compact.get("job", compact.get("id")))
    monkeypatch.setattr("ls_prepost_mcp.jobs.uuid", SimpleNamespace(uuid4=lambda: fixed))
    data = service.record_to_recipe(str(source), file_type=kind, **options)["data"]
    source.write_bytes(b"exit\r\n")
    path = Path(data["recipe"])
    assert (path.parent / "source.cfile").read_bytes() == raw
    assert data["executed"] is False and data["replay_status"] == "unverified"
    assert data["removed_view_lines"] == removed and data["unverified_lines"] == [position]
    assert data["review_sha256"] == compact["review"]
    spec, template, _, _ = load_recipe(path, review_sha256=compact["review"])
    assert spec.versions_verified == [] and all(m["status"] == "unverified" for m in spec.execution_modes.values())
    audit = json.loads((path.parent / "audit.json").read_bytes())
    entry, = [r for r in audit["retained"] if r["kind"] == "unverified"]
    assert entry["source_line"] == position
    assert entry["template_line"] == trace["template_line"] == unique_line(template.encode(), command) == position - 2

    class Dispatched(Exception):
        pass

    calls = []

    def intercept(self, language, code, **kwargs):
        calls.append((language, code.encode(), kwargs))
        raise Dispatched

    monkeypatch.setattr(Service, "run_script", intercept)
    monkeypatch.setattr(Settings, "from_env", lambda: service.settings)
    monkeypatch.setenv("LSPP_RECORDING_MODEL", model)
    monkeypatch.delenv("LSPP_RECORDING_PARAMETERS", raising=False)
    monkeypatch.delenv("LSPP_REVIEWED_RECORDING_SHA256", raising=False)
    generated = runpy.run_path(str(path.parent / "test_recording_l2.py"))["test_recorded_recipe"]
    with pytest.raises(pytest.skip.Exception, match="Review recipe"):
        generated()
    assert not calls
    # The explicit MCP call can submit the candidate without setting the L2 opt-in.
    with pytest.raises(Dispatched):
        service.run_recipe(str(path), model=model, file_type=kind)
    assert unique_line(calls.pop()[1], command) == position - 2
    assert len(trace["replays"]) == len(run["trials"]) == 2
    for actual, trial in zip(trace["replays"], run["trials"], strict=True):
        assert actual["job"] == trial["job"] and actual["recipe_result_sha256"] == trial["receipt"]
        assert actual["input_files"] == inputs and actual["input_sha256"] == signature
        if case == "panels":
            assert actual["native_echo_sha256"] == trial["echo"]
        assert (actual["echo_line"], actual["echo_byte_start"]) == echo
        with pytest.raises(Dispatched):
            if trial["entry"] == "generated_pytest":
                monkeypatch.setenv("LSPP_REVIEWED_RECORDING_SHA256", compact["review"])
                monkeypatch.setenv("LSPP_RECORDING_PARAMETERS", json.dumps(trial["parameters"]))
                generated()
            else:
                assert trial["entry"] == "compact.run_recipe"
                service.run_recipe(str(path), trial["parameters"], model, file_type=kind, review_sha256=compact["review"])
        language, program, kwargs = calls.pop()
        assert (language, kwargs["context"], kwargs["file_type"], kwargs["model"]) == ("cfile", "batch", kind, model)
        assert digest(program) == trial["program_sha256"] and unique_line(program, command) == position - 2
        wrapper = b"new\n" + opener + program + b'\nrunscript "complete.scl"\nexit\n'
        assert digest(wrapper) == actual["commands_sha256"]
        assert unique_line(wrapper, command) == trace["command_line"] == position

    # An edited opaque command cannot inherit the old review, even if all bindings are unchanged.
    (path.parent / "template.cfile").write_bytes(template.encode().replace(command, b""))
    with pytest.raises(ValueError, match="reviewed SHA-256"):
        service.run_recipe(str(path), model=model, file_type=kind, review_sha256=compact["review"])
    with pytest.raises(pytest.skip.Exception, match="Review recipe"):
        generated()
    assert not calls


def test_view_filter_stops_at_unknown_command_before_still(tmp_path):
    png = b'print png "a07bolt.png" opaque enlisted "OGL1x1"\r\n'
    unknown = b"  range\tavgfrng  none  \r\n"
    raw = b"top\r\nfront\r\n" + unknown + b"isometric x\r\n" + png
    (tmp_path / "source.cfile").write_bytes(raw)
    data = Service(Settings(tmp_path)).record_to_recipe("source.cfile", file_type="d3plot")["data"]
    assert data["removed_view_lines"] == [1] and data["unverified_lines"] == [3]
    assert (Path(data["recipe"]).parent / "template.cfile").read_bytes() == raw[len(b"top\r\n"):]


def test_embedded_model_path_is_opaque_and_survives_conversion(tmp_path):
    opened = b'open keyword "old model.k"\r\n'
    recording = opened + b"measure dist N11 N23\r\n"
    (tmp_path / "source.cfile").write_bytes(recording)
    data = Service(Settings(tmp_path)).record_to_recipe("source.cfile", bindings=[])["data"]
    assert data["executed"] is False and data["unverified_lines"] == [1]
    assert (Path(data["recipe"]).parent / "template.cfile").read_bytes() == recording
