"""A07. Verify the original GUI recording and both public D3plot stress replays offline."""

import hashlib
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from recording_replay_identity import (
    CURRENT_D3PLOT_L2,
    compare_generation,
    verify_current_artifacts,
    verify_current_capture,
)

from ls_prepost_mcp.automation.recipes import load_recipe, validate_parameters
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.service import Service

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence"
ARCHIVE = (FOLDER / "a07-gui-bolt/observations.json").read_bytes().replace(b"\r\n", b"\n")
RUN = json.loads(ARCHIVE)
REPLAY = (FOLDER / "a07-bolt-replay/observations.json").read_bytes().replace(b"\r\n", b"\n")
LATEST = json.loads(REPLAY)
BOLT = (FOLDER / "a07-recording-review/bolt.json").read_bytes().replace(b"\r\n", b"\n")
CURRENT = json.loads(BOLT)
CAPTURES = pytest.mark.parametrize("observed_run", [RUN, LATEST, CURRENT], ids=["D24", "D34", "D65"])
COUNTS = dict(nodes=2126, elements=1502, states=102)
RAW = (b"background 1 1 1\r\nstate 52\r\nisometric x\r\nrotang 22\r\nrz\r\nac\r\nfringe 1\r\nrange avgfrng none\r\n"
       b'showlegend 1\r\ntimestamp 1\r\nprint png "a07bolt.png" opaque enlisted "OGL1x1"\r\n')
NOISY = RAW.replace(b"isometric x", b"top\r\nfront\r\nisometric x")


def sha(value):
    return hashlib.sha256(value).hexdigest()


def test_bolt_capture_confirms_append_ownership_and_complete_log_prefixes():
    assert sha(ARCHIVE) == "eca217a3d1d8d1ad023b7a603f839627deab2a4327567f6269db21e0ed9c7be0"
    assert not re.search(rb'(?i)"[A-Z]:[\\/]|\\\\|native-config|APPDATA', ARCHIVE)
    assert RUN["head"] == "3be03cd9c772762c03c14fcb9b51b1caed88efb5"
    assert RUN["snapshot"] == "a8222b3803e6f2aa8ec63a1be645e598ad437c90fc8529f2ccea250e5f6f62ae"
    previous = json.loads((FOLDER / "a07-gui-capture/observations.json").read_bytes())
    assert RUN["version"] == previous["version"] == "4.13.0.1" and RUN["exe"] == previous["exe"]
    assert RUN["capture"]["session"] != previous["capture"]["session"]
    source = json.loads((FOLDER / "q02-fringe-display/titles.json").read_bytes())["sources"]["bolt"]
    assert source == RUN["source"] and source["files"] == 103
    assert source["family_sha256"] == "a809adac0dae474d958849968b23c28a696ea460471c3b618baad06499cd260b"
    capture = RUN["capture"]
    assert capture["entry"] == "full" and capture["transport"] == "win32"
    assert capture["managed_steps"] == 0 and capture["isolated"] == "windows_job"
    assert capture["closed"] == "closed" and not capture["after_alive"] and capture["profile_unchanged"]
    assert capture["mode"] == "append" and capture["start_offset"] > 0
    assert capture["bytes"] == len(RAW) and capture["source"] == sha(RAW)
    assert len(capture["lines"]) == 11 and len({m["control_id"] for m in capture["lines"]}) == 1
    prefix = b""
    for i, (saved, line) in enumerate(zip(capture["lines"], RAW.splitlines(keepends=True), strict=True), 1):
        prefix += line
        assert saved["index"] == i and saved["command"] == line.decode().strip()
        assert saved["through_byte"] == len(prefix) and saved["sha256"] == sha(prefix)


def test_d34_starts_with_a_failed_session_and_keeps_five_earlier_counterexamples():
    assert sha(REPLAY) == "46a3d9a76d8c6a5335aa6941f3c26187243dd5039ec6f4760fc0b91a6dc6b01f"
    assert not re.search(rb'(?i)"[A-Z]:[\\/]|\\\\|native-config|APPDATA', REPLAY)
    assert LATEST["head"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert LATEST["snapshot"] == "82ac3fe02007a027ca8170915a4d91764c22061d2d87b148f4a9a1cc0cb42067"
    failed = LATEST["failed_start"]
    assert failed["head"] == LATEST["head"] and failed["source_snapshot_sha256"] == LATEST["snapshot"]
    assert failed["producer_sha256"] == LATEST["producer"] and failed["version"] == LATEST["version"]
    assert failed["product_lf_sha256"] == LATEST["sources"]["src/ls_prepost_mcp/sessions.py"]
    assert failed["raw"]["count"] == 128 and failed["returncode"] == 1 and failed["profile_unchanged"]
    assert not failed["opened_model"] and not failed["raw_capture"] and failed["requests"] == failed["batch_jobs"] == 0
    assert failed["typed_error"].endswith("start_gui_session: Expecting value: line 1 column 1 (char 0)")
    assert failed["status_at_exit"] == "starting" and failed["final_identity_matches"]
    assert len({failed["session_id"], RUN["capture"]["session"], LATEST["capture"]["session"]}) == 3
    assert LATEST["full_capture_files"] == 552 and LATEST["different_pixels"] == 1_202_609
    for key in ("source", "exe", "version", "bindings", "template", "probes", "first_failure", "failed_fit",
                "failed_front", "failed_top", "desktop_failure", "caption_masks", "layer_mask"):
        assert LATEST[key] == RUN[key]
    for key, previous in RUN["capture"].items():
        assert (LATEST["capture"][key] != previous) == (key in {"desktop", "session", "report"})
    assert {x["job"] for x in LATEST["trials"]}.isdisjoint(x["job"] for x in RUN["trials"])
    for item, previous in zip(LATEST["trials"], RUN["trials"], strict=True):
        assert item["image"] == previous["image"]
    changed = {path for path, digest in LATEST["sources"].items() if digest != RUN["sources"][path]}
    assert changed == {"src/ls_prepost_mcp/" + path for path in (
        "workflows.py", "automation/recorded_recipes.py", "automation/recipes.py", "core/script_parameters.py",
        "script_tools.py", "server.py", "compact_server.py",
    )}


@CAPTURES
def test_product_hashes_belong_to_the_measured_revision(observed_run):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=25)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Source objects require full Git history")
    assert git("rev-parse", observed_run["head"] + "^{tree}").decode().strip() == observed_run["tree"]
    assert len(observed_run["sources"]) == 15 and "src/ls_prepost_mcp/fringe_image.py" in observed_run["sources"]
    for name, digest in observed_run["sources"].items():
        assert sha(git("show", observed_run["head"] + ":" + name).replace(b"\r\n", b"\n")) == digest


def test_preserve_missing_zoom_and_obscured_labels_as_failed_runs():
    missing, obscured = RUN["first_failure"], RUN["failed_fit"]
    assert missing["exit"] == obscured["exit"] == 1 and missing["closed"] and missing["guard_unchanged"]
    assert missing["job_count"] == missing["png_count"] == 0 and missing["lines"] == 4
    assert missing["unconfirmed"] == "zoom 0.82" and missing["reported_at_index"] == 5
    fit = RAW.replace(b"rotang 22\r\nrz\r\n", b"")
    assert sha(fit[:missing["bytes"]]) == missing["capture"] and sha(fit) == obscured["capture"]
    assert obscured["rejection"] == "legend_occluded"
    assert len(obscured["batch"]) == 2
    for old, new in zip(obscured["batch"], RUN["trials"], strict=True):
        assert len(old["occlusion_pixels"]) == 11 and min(old["occlusion_pixels"]) > 0
        assert old["job"] != new["job"] and old["image"] != new["image"]["image_sha256"]
        assert old["program"] != new["program_sha256"]
    assert RUN["probes"]["layer"] == [False, True, True]
    assert RUN["probes"]["reference"] != RUN["probes"]["occluded"]
    front, sparse, interrupted = RUN["failed_front"], RUN["failed_top"], RUN["desktop_failure"]
    assert front["exit"] == sparse["exit"] == interrupted["exit"] == 1
    assert front["rejection"] == "title_background_overlap" and sparse["rejection"] == "sparse_central_fringe"
    assert front["capture"] == sha(fit.replace(b"isometric x", b"front"))
    assert sparse["capture"] == sha(fit.replace(b"isometric x", b"top"))
    assert [obj["title_margin_nonwhite_pixels"] for obj in front["batch"]] == [409, 200]
    assert all(obj["clear_tick_boxes"] == 11 for obj in front["batch"])
    assert [obj["region_pixels"] for obj in sparse["batch"]] == [4534, 41391]
    assert [obj["passes_region"] for obj in sparse["batch"]] == [False, True]
    for obj in sparse["batch"]:
        assert obj["passes_region"] is (obj["region_pixels"] * 200 >= 1530 * 1980)
    assert interrupted["capture"] == sha(b"background 1 1 1\r\nstate 52\r\n")
    assert interrupted["rejection"] == "interactive_desktop_unavailable" and interrupted["job_count"] == 0
    assert interrupted["close_request_failed"] and interrupted["stable_sources"]
    archives = [missing, obscured, front, sparse, interrupted]
    assert len({entry["inventory_sha256"] for entry in archives}) == 5
    assert len({entry["capture"] for entry in archives} | {sha(RAW)}) == 6


@CAPTURES
@pytest.mark.parametrize("profile", ["full", "compact"])
def test_exact_gui_recording_recreates_template_and_review_with_new_l2(observed_run, profile, tmp_path, monkeypatch):
    original = observed_run["conversions"][profile]
    fixed = UUID(hex=original["job"])
    monkeypatch.setattr("ls_prepost_mcp.jobs.uuid", SimpleNamespace(uuid4=lambda: fixed))
    (tmp_path / "native.cfile").write_bytes(NOISY if observed_run is CURRENT else RAW)
    result = Service(Settings(tmp_path)).record_to_recipe("native.cfile", file_type="d3plot", expected_counts=COUNTS)
    data = result["data"]
    assert not data["executed"] and data["replay_status"] == "unverified" and result["warnings"]
    if observed_run is CURRENT:
        assert data["removed_view_lines"] == [3, 4] and data["unverified_lines"] == [10]
    else:
        assert data["removed_view_lines"] == [] and data["unverified_lines"] == [8]
    assert data["parameters"] == {"state": 52, "fringe": 1} and data["bindings"] == observed_run["bindings"]
    assert data["outputs"] == [dict(name="a07bolt.png", kind="png")]
    assert data["review_sha256"] == original["review"]
    if observed_run is CURRENT:
        verify_current_artifacts(result, original["files"], CURRENT_D3PLOT_L2)
    else:
        compare_generation(result, original["files"], recognized_views=(1, 4, 5))
    spec, template, _, _ = load_recipe(data["recipe"], review_sha256=original["review"])
    assert sha(template.encode()) == observed_run["template"]
    assert spec.input_kind == "d3plot" and spec.expected_counts == COUNTS and spec.requires_model
    for row in observed_run["trials"]:
        code = render_cfile(template, validate_parameters(spec.parameters, row["parameters"]))
        assert sha(code.encode()) == row["program_sha256"]
        assert row["echo"] == [s for s in code.splitlines() if s.startswith(("state ", "fringe ", "print "))]


@CAPTURES
def test_serial_batch_jobs_and_independently_calibrated_gui_overlay(observed_run):
    jobs = observed_run["trials"]
    assert [row["entry"] for row in jobs] == ["compact.run_recipe", "generated_pytest"]
    assert len({row["job"] for row in jobs} | {r["job"] for r in observed_run["conversions"].values()}) == 4
    last = None
    for row in jobs:
        start, finish = (datetime.fromisoformat(row[k]) for k in ("started_at", "finished_at"))
        assert start < finish and (last is None or last <= start)
        last = finish
        assert row["status"] == "succeeded" and row["exit"] == 0 and row["isolation"] == "windows_job"
        assert row["launch_mode"] == "c" and not row["graphics"] and row["counts"] == COUNTS
    assert observed_run["different_pixels"] > 0 and jobs[0]["image"]["image_sha256"] != jobs[1]["image"]["image_sha256"]
    gui = observed_run["capture"]["gui_image"]
    assert gui["gui_overlay_sha256"] == observed_run["failed_fit"]["gui_calibration"]["gui_overlay_sha256"]
    assert gui["expected"] == jobs[0]["image"]["expected"] and gui["labels"] == jobs[0]["image"]["labels"]
    assert gui["image"]["region_pixels"] > 1000 and not gui["errors"]
    assert all(jobs[0]["image"]["image"][k] == v for k, v in gui["image"].items() if k != "region_pixels")


@CAPTURES
@pytest.mark.parametrize("index,state,fringe,quantity,low,high", [
    (0, 52, 1, "stress_x", 100402, 200540),
    (1, 93, 2, "stress_y", 100534, 1200018),
])
def test_bolt_stress_uses_solid_and_shell_extrema_without_artificial_beam_values(
    observed_run, index, state, fringe, quantity, low, high,
):
    from ls_prepost_mcp.fringe_image import compare

    row = observed_run["trials"][index]
    assert row["parameters"] == dict(state=state, fringe=fringe)
    reference, observed = row["image"]["expected"], row["image"]["image"]
    assert row["image"]["labels"] == dict(status="named", source="Bolted Connection Type b", observed="Bolted Connection Type b")
    solid, shell = (reference["detail"][family] for family in ("solid", "shell"))
    assert (solid["count"], shell["count"], reference["unavailable_beams"]) == (784, 648, 70)
    assert reference["available"] == solid["count"] + shell["count"] == 1432
    assert reference["low"] == solid["minimum"] < shell["minimum"] < 0
    assert reference["high"] == shell["maximum"] > solid["maximum"] > 0
    assert reference["low_id"] == solid["low_id"] == observed["min_id"] == low
    assert reference["high_id"] == shell["high_id"] == observed["max_id"] == high
    assert reference["quantity"] == observed["quantity"] == quantity
    assert observed["region_pixels"] * 200 >= 1530 * 1980 and len(observed["ticks"]) == 11
    args = dict(time=reference["time"], values={low: reference["low"], high: reference["high"]}, quantity=quantity)
    assert compare(observed, **args) == row["image"]["errors"] == []
    assert compare(dict(observed, min_id=high), **args) == ["min_id"]
    assert compare(dict(observed, ticks=["0", *observed["ticks"][1:]]), **args) == ["tick[0]"]


def test_overwritten_views_are_reduced_but_final_fringe_camera_is_unchanged():
    assert sha(BOLT) == "95461f604f404bd35db65c7277867df3edc8e6030420abd294732793de07ae9a"
    verify_current_capture(CURRENT, NOISY)
    assert len(NOISY) == 179 and CURRENT["full_capture_files"] == 554
    assert CURRENT["removed_view_lines"] == [3, 4] and CURRENT["unverified_lines"] == [10]
    assert CURRENT["template"] == LATEST["template"] and CURRENT["source"] == LATEST["source"]
    assert CURRENT["capture"]["session"] not in {RUN["capture"]["session"], LATEST["capture"]["session"]}
    assert CURRENT["failed_start"] == LATEST["failed_start"]
    assert CURRENT["bindings"] == [dict(line=2, field="state", name="state"),
                                   dict(line=9, field="fringe", name="fringe")]
    for job, prior in zip(CURRENT["trials"], LATEST["trials"], strict=True):
        assert job["job"] != prior["job"] and job["program_sha256"] == prior["program_sha256"]
