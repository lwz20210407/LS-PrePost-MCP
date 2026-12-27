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


def test_products_match_the_real_capture_commit():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=25)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Source history needs a complete checkout")
    assert git("rev-parse", RUN["head"] + "^{tree}").decode().strip() == RUN["tree"]
    assert len(RUN["sources"]) == 13 and "src/ls_prepost_mcp/workflows.py" in RUN["sources"]
    for path, expected in RUN["sources"].items():
        assert sha(git("show", RUN["head"] + ":" + path).replace(b"\r\n", b"\n")) == expected


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_original_raw_suffix_produces_the_exact_recipe_template_review_and_l2(profile, tmp_path, monkeypatch):
    service = Service(Settings(tmp_path))
    sid = RUN["capture"]["session"]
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
    assert stopped["native_sha256"] == RUN["capture"]["source"] and stopped["status"] == "succeeded"
    expected = RUN["conversions"][profile]
    monkeypatch.setattr("ls_prepost_mcp.jobs.uuid", SimpleNamespace(uuid4=lambda: UUID(hex=expected["id"])))
    result = service.record_to_recipe(stopped["raw_commands"], bindings=RUN["bindings"],
                                      expected_counts={"nodes": 6, "elements": 2})
    data = result["data"]
    assert not data["executed"] and data["review_sha256"] == expected["review"]
    assert data["removed_view_lines"] == [1, 2] and data["unverified_lines"] == [7]
    assert data["replay_status"] == "unverified" and result["warnings"]
    files = {Path(row["path"]).name: sha(Path(row["path"]).read_bytes()) for row in result["artifacts"]}
    assert len(files) == 5 and files == expected["artifacts"]
    assert files["test_recording_l2.py"] == PREVIOUS["artifacts"]["test_recording_l2.py"]
    spec, template, _, _ = load_recipe(data["recipe"], review_sha256=expected["review"])
    assert template.endswith("genselect clear\r\n")
    for trial in RUN["trials"]:
        rendered = render_cfile(template, validate_parameters(spec.parameters, trial["parameters"]))
        assert sha(rendered.encode()) == trial["program_sha256"]


def test_each_original_measurement_matches_the_two_shell_geometry():
    block = MODEL.decode().split("*NODE\n")[1].split("*ELEMENT_SHELL")[0].splitlines()
    points = {int(r.split(",")[0]): tuple(map(float, r.split(",")[1:])) for r in block}
    assert len(points) == 6
    assert [trial["entry"] for trial in RUN["trials"]] == ["compact.run_recipe", "generated_pytest"]
    assert len({trial["job"] for trial in RUN["trials"]}) == 2
    last = None
    for trial, (ref, end), prior in zip(RUN["trials"], [(11, 23), (41, 53)], PREVIOUS["trials"], strict=True):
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
