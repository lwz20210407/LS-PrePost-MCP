"""A07. Replay the seven GUI command bytes and verify both conversions without starting LS-PrePost."""

import hashlib
import json
import math
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from recording_replay_identity import (
    CURRENT_KEYWORD_L2,
    compare_generation,
    verify_current_artifacts,
    verify_current_capture,
)

from ls_prepost_mcp.automation.recipes import load_recipe, validate_parameters
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.service import Service
from ls_prepost_mcp.sessions import process_identity

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence"
OBSERVATIONS = (FOLDER / "a07-gui-capture/observations.json").read_bytes().replace(b"\r\n", b"\n")
RUN = json.loads(OBSERVATIONS)
HANDOFF = (FOLDER / "a07-mcp-handoff/observations.json").read_bytes().replace(b"\r\n", b"\n")
REFRESH = json.loads(HANDOFF)
PANELS = (FOLDER / "a07-recording-review/panels.json").read_bytes().replace(b"\r\n", b"\n")
CURRENT = json.loads(PANELS)
CAPTURES = pytest.mark.parametrize("observed", [RUN, REFRESH, CURRENT], ids=["D24", "D34", "D65"])
HISTORY = (FOLDER / "a07-linked-measurement/observations.json").read_bytes().replace(b"\r\n", b"\n")
PREVIOUS = json.loads(HISTORY)
MODEL = (ROOT / "examples/native/part_sets/panels.k").read_bytes().replace(b"\r\n", b"\n")
RAW = (b"top\r\nshad\r\nmeasure axes set 0\r\nmeasure scalefactor 1\r\n"
       b"measure dist N11 N23\r\nmeasure dist N37 N11\r\ngenselect clear\r\n")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def test_gui_report_preserves_the_unknown_command_and_confirms_interactive_session_close():
    assert sha(OBSERVATIONS) == "3755bd5e4f68de656e40973cf01c236ce63240b7ea81aea5e3feb89b7d67a013"
    assert sha(HISTORY) == "d2f0f7fc2d1b956aba54f7bd23c791ec9974d6be1b6f50db6401053ec85fec62"
    assert not re.search(rb'(?i)"[A-Z]:[\\/]|\\\\|native-config|APPDATA', OBSERVATIONS)
    assert RUN["head"] == "3be03cd9c772762c03c14fcb9b51b1caed88efb5"
    assert RUN["snapshot"] == "a8222b3803e6f2aa8ec63a1be645e598ad437c90fc8529f2ccea250e5f6f62ae"
    assert RUN["model"] == sha(MODEL.replace(b"\n", b"\r\n")) == PREVIOUS["model"]
    assert RUN["version"] == "4.13.0.1" and RUN["exe"] == PREVIOUS["executable_sha256"]
    assert RUN["bindings"] == PREVIOUS["bindings"]
    capture = RUN["capture"]
    assert capture["entry"] == "full" and capture["transport"] == "win32"
    assert capture["managed_steps"] == 0 and capture["isolated"] == "windows_job"
    assert capture["closed"] == "closed" and not capture["after_alive"] and capture["profile_unchanged"]
    assert capture["mode"] == ("created" if capture["start_offset"] is None else "append")
    assert capture["bytes"] == len(RAW) == 115 and capture["source"] == sha(RAW) == PREVIOUS["source"]
    assert len(capture["lines"]) == 7 and len({row["control_id"] for row in capture["lines"]}) == 1
    seen = b""
    for i, (saved, line) in enumerate(zip(capture["lines"], RAW.splitlines(keepends=True), strict=True), 1):
        seen += line
        assert saved["index"] == i and saved["command"] == line.decode().strip()
        assert saved["through_byte"] == len(seen) and saved["sha256"] == sha(seen)
    assert sha(RAW[:98]) == PREVIOUS["base_recording_sha256"]
    assert RUN["conversions"]["full"]["id"] != RUN["conversions"]["compact"]["id"]


def test_import_review_stops_partial_workflows_and_freezes_the_original_bytes(tmp_path):
    assert sha(HANDOFF) == "1695f6fb6a5d1fd0485ed34cd5ad4f96fd3505e1e91cd8b836f36bef495d7656"
    assert REFRESH["head"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert REFRESH["snapshot"] == "82ac3fe02007a027ca8170915a4d91764c22061d2d87b148f4a9a1cc0cb42067"
    assert REFRESH["full_capture_files"] == 158
    assert all(REFRESH[k] == RUN[k] for k in ("model", "version", "exe", "bindings"))
    capture = REFRESH["capture"]
    assert capture["lines"] == RUN["capture"]["lines"] and capture["source"] == sha(RAW)
    assert capture["transport"] == "win32" and capture["isolated"] == "windows_job"
    assert capture["entry"] == "full" and capture["bytes"] == len(RAW) and capture["managed_steps"] == 0
    assert capture["closed"] == "closed" and not capture["after_alive"] and capture["profile_unchanged"]
    assert capture["mode"] == ("created" if capture["start_offset"] is None else "append")
    assert capture["session"] != RUN["capture"]["session"]
    record = REFRESH["handoff"]
    assert record["review_required"] and not record["automatic_execution"]
    assert len({record["typed_job"], *(item["id"] for item in REFRESH["conversions"].values())}) == 3
    service = Service(Settings(tmp_path))
    source = tmp_path / "recording.cfile"
    source.write_bytes(RAW)
    typed = service.import_command_recording(path=str(source), units="model")
    assert typed["status"] == record["status"] == "needs_review"
    data = typed["data"]
    assert data["unrecognized_commands"] == record["unknown"]
    assert [item["line"] for item in record["unknown"]] == record["unrecognized"] == [3, 4, 5, 6]
    workflow = Path(typed["artifacts"][0]["path"])
    assert json.loads(workflow.read_bytes())["steps"] == record["steps"]
    inspected = service.inspect_workflow(path=str(workflow))
    assert inspected["status"] == record["inspection"] == "invalid"
    assert not inspected["ready"] and not inspected["executed"]
    assert inspected["errors"] == record["errors"] == [dict(step_id=None, message="Workflow requires review")]
    batch = data["batch_conversion"]
    assert batch["available"] and batch["operation"] == "record_to_recipe" and not batch["executed"]
    assert batch["source_sha256"] == record["frozen"] == sha(RAW)
    assert batch["arguments"]["bindings"] == [] and batch["unverified_lines"] == record["unverified"] == [7]
    source.write_bytes(b"exit\r\n")
    assert Path(batch["arguments"]["recording"]).read_bytes() == RAW


@CAPTURES
def test_products_match_the_real_capture_commit(observed):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=25)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Source history needs a complete checkout")
    assert git("rev-parse", observed["head"] + "^{tree}").decode().strip() == observed["tree"]
    assert len(observed["sources"]) == 13 and "src/ls_prepost_mcp/workflows.py" in observed["sources"]
    for path, expected in observed["sources"].items():
        assert sha(git("show", observed["head"] + ":" + path).replace(b"\r\n", b"\n")) == expected


@CAPTURES
@pytest.mark.parametrize("profile", ["full", "compact"])
def test_original_raw_suffix_recreates_the_recipe_template_and_review_with_new_l2(observed, profile, tmp_path, monkeypatch):
    service = Service(Settings(tmp_path))
    sid = observed["capture"]["session"]
    folder = service._session_manager().directory(sid)
    folder.mkdir(parents=True)
    atomic_json(folder / "session.json", dict(process=process_identity(os.getpid()), state="ready",
                                              model_kind="d3plot", staged_model=None))
    logfile = folder / "lspost.cfile"
    logfile.write_bytes(b"$ session before recording\r\n")
    service.start_session_recording(sid)
    with logfile.open("ab") as stream:
        stream.write(RAW)
    stopped = service.stop_session_recording(sid)
    assert stopped["native_sha256"] == observed["capture"]["source"] and stopped["status"] == "succeeded"
    recording = stopped["raw_commands"]
    if observed is not RUN and profile == "compact":
        imported = service.import_command_recording(path=recording, units="model")
        recording = imported["data"]["batch_conversion"]["arguments"]["recording"]
        assert Path(recording).read_bytes() == RAW and recording != stopped["raw_commands"]
    expected = observed["conversions"][profile]
    monkeypatch.setattr("ls_prepost_mcp.jobs.uuid", SimpleNamespace(uuid4=lambda: UUID(hex=expected["id"])))
    result = service.record_to_recipe(recording, bindings=observed["bindings"],
                                      expected_counts={"nodes": 6, "elements": 2})
    data = result["data"]
    assert not data["executed"] and data["review_sha256"] == expected["review"]
    assert data["removed_view_lines"] == [1, 2] and data["unverified_lines"] == [7]
    assert data["replay_status"] == "unverified" and result["warnings"]
    if observed is CURRENT:
        verify_current_artifacts(result, expected["artifacts"], CURRENT_KEYWORD_L2)
    else:
        compare_generation(result, expected["artifacts"])
        assert expected["artifacts"]["test_recording_l2.py"] == PREVIOUS["artifacts"]["test_recording_l2.py"]
    spec, template, _, _ = load_recipe(data["recipe"], review_sha256=expected["review"])
    assert template.endswith("genselect clear\r\n")
    for trial in observed["trials"]:
        rendered = render_cfile(template, validate_parameters(spec.parameters, trial["parameters"]))
        assert sha(rendered.encode()) == trial["program_sha256"]


@CAPTURES
def test_each_original_measurement_matches_the_two_shell_geometry(observed):
    block = MODEL.decode().split("*NODE\n")[1].split("*ELEMENT_SHELL")[0].splitlines()
    points = {int(r.split(",")[0]): tuple(map(float, r.split(",")[1:])) for r in block}
    assert len(points) == 6
    assert [trial["entry"] for trial in observed["trials"]] == ["compact.run_recipe", "generated_pytest"]
    assert len({trial["job"] for trial in observed["trials"]}) == 2
    last = None
    for trial, (ref, end), prior in zip(observed["trials"], [(11, 23), (41, 53)], PREVIOUS["trials"], strict=True):
        start, finish = (datetime.fromisoformat(trial[k]) for k in ("started_at", "finished_at"))
        assert start < finish and (last is None or last <= start)
        last = finish
        assert trial["status"] == "succeeded" and trial["exit"] == 0 and trial["isolation"] == "windows_job"
        assert trial["launch_mode"] == "c" and not trial["graphics"]
        assert trial["counts"] == {"nodes": 6, "elements": 2, "states": 1}
        assert trial["program_sha256"] == prior["program_sha256"] and trial["measurements"] == prior["measurements"]
        assert trial["parameters"] == {"reference": ref, "target": end}
        for measurement, (a, b) in zip(trial["measurements"], [(ref, end), (37, ref)], strict=True):
            assert (measurement["start"], measurement["end"]) == (a, b)
            for key, x, y in zip(("dx", "dy", "dz"), points[a], points[b], strict=True):
                assert measurement[key] == y - x
            assert math.isclose(measurement["distance"], math.dist(points[a], points[b]), rel_tol=1e-5)


def test_new_terminal_controls_use_the_same_gui_recording():
    assert sha(PANELS) == "d78ea9d9b98c04a733d41b953b3c9e51e936e35a42455d9a32eea206a2a45903"
    verify_current_capture(CURRENT, RAW)
    assert CURRENT["full_capture_files"] == 268 and CURRENT["model"] == REFRESH["model"]
    assert CURRENT["capture"]["session"] not in {RUN["capture"]["session"], REFRESH["capture"]["session"]}
    assert CURRENT["bindings"] == REFRESH["bindings"] and CURRENT["capture"]["lines"] == REFRESH["capture"]["lines"]
    assert CURRENT["handoff"]["frozen"] == sha(RAW)
    assert len({row["job"] for row in CURRENT["trials"] + CURRENT["uncontracted"]}) == 5
    assert len({row["conversion"] for row in CURRENT["uncontracted"]}) == 3


@pytest.mark.parametrize("index,control,pair", [(0, "default", (11, 23)), (1, "exit", (41, 53)), (2, "quit", (53, 41))])
def test_default_generated_l2_counts_do_not_promote_an_uncontracted_job(tmp_path, monkeypatch, index, control, pair):
    trial = CURRENT["uncontracted"][index]
    assert trial["case"] == control and not trial["verified"] and trial["status"] == "unverified"
    assert trial["returncode"] == 0 and trial["marker"] == sha(b"6 2 1\r\n")
    assert trial["counts"] == dict(nodes=6, elements=2, states=1)
    raw = RAW if index == 0 else RAW + control.encode() + b"\r\n"
    filename = "native.cfile" if index == 0 else control + ".cfile"
    (tmp_path / filename).write_bytes(raw)
    monkeypatch.setattr("ls_prepost_mcp.jobs.uuid", SimpleNamespace(uuid4=lambda: UUID(hex=trial["conversion"])))
    result = Service(Settings(tmp_path)).record_to_recipe(filename)
    data = result["data"]
    assert not data["executed"] and not data["outputs"] and data["unverified_lines"] == [7]
    assert data["review_sha256"] == trial["review"] and data["removed_view_lines"] == [1, 2]
    folder = Path(data["recipe"]).parent
    assert trial["source"] == sha(raw) and (folder / "source.cfile").read_bytes() == raw
    assert trial["script"] == CURRENT_KEYWORD_L2 == sha((folder / "test_recording_l2.py").read_bytes())
    audit = json.loads((folder / "audit.json").read_bytes())
    assert trial["terminal_lines"] == audit.get("terminal_lines", []) == ([8] if index else [])
    spec, template, _, _ = load_recipe(data["recipe"], review_sha256=trial["review"])
    assert not spec.expected_counts and not spec.outputs and sha(template.encode()) == trial["template"]
    start, end = pair
    assert trial["parameters"] == dict(start_id=start, end_id=end)
    program = render_cfile(template, validate_parameters(spec.parameters, trial["parameters"])).encode()
    command = b'new\nopen keyword "input_data"\n' + program + b'\nrunscript "complete.scl"\nexit\n'
    assert sha(command) == trial["command_file"]
    assert command.splitlines().count(b"exit") == 1 and b"quit" not in command
    block = MODEL.decode().split("*NODE\n")[1].split("*ELEMENT_SHELL")[0].splitlines()
    points = {int(r.split(",")[0]): tuple(map(float, r.split(",")[1:])) for r in block}
    for item, (a, b) in zip(trial["measurements"], [(start, end), (37, 11)], strict=True):
        assert (item["start"], item["end"]) == (a, b)
        assert math.isclose(item["distance"], math.dist(points[a], points[b]), rel_tol=1e-5)
