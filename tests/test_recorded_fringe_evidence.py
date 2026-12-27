"""Reproduce A07 conversion offline. Native measurements remain bound to their original source."""

import json
import subprocess
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest

from examples.workflows import recorded_fringe as demo
from ls_prepost_mcp.automation.recipes import load_recipe, validate_parameters
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.service import Service

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
RAW = (EVIDENCE / "a07-recorded-fringe/observations.json").read_bytes().replace(b"\r\n", b"\n")
CAPTURE = json.loads(RAW)


def test_serial_capture_and_archived_failures_remain_distinct():
    assert demo.digest(RAW) == "6d2ccd198bee38d6461d1bde9f612df2ef8008d5901b2650b86df7c3858d26cf"
    assert CAPTURE["head"] == "96193f8e751803798e18cda395880a4608af084b"
    assert CAPTURE["tree"] == "58ea13abfe8f2a3662adea94f87533da366a322d"
    assert CAPTURE["version"] == demo.VERSION == "4.13.0.1"
    assert CAPTURE["executable_sha256"] == "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"
    assert CAPTURE["native"] and not CAPTURE["manual_gui_capture"] and not CAPTURE["task_status_changed"]
    assert CAPTURE["source"] == json.loads((EVIDENCE / "q02-fringe-display/titles.json").read_bytes())["sources"]["projectile"]
    assert CAPTURE["source"]["family_sha256"] == demo.FAMILY and CAPTURE["source"]["files"] == 17
    assert CAPTURE["raw_receipts"]["verified"] == CAPTURE["raw_receipts"]["audit"]
    assert CAPTURE["pytest_code"] == 0 and CAPTURE["different_pixels"] == 1226422
    first, second = CAPTURE["trials"]
    assert first["pid"] != second["pid"]
    assert datetime.fromisoformat(first["end"]) <= datetime.fromisoformat(second["start"])
    assert len({t["image_sha256"] for t in CAPTURE["trials"]}) == 2
    rejected = [r for attempt in CAPTURE["failed_attempts"] for r in attempt["rejected"]]
    assert len(rejected) == 4 and len({t["job"] for t in [first, second, *rejected]}) == 6
    assert all("Unexpected field title" in r["error"] for r in rejected[:2])
    assert all("overlaps legend" in r["error"] for r in rejected[2:])
    assert all("overlaps legend" in r["strict_readback"] for r in rejected)
    assert CAPTURE["negative_controls"] == [
        dict(job=first["job"], mismatched_quantity="stress_y", rejected=True),
        dict(job=second["job"], mismatched_quantity="stress_x", rejected=True),
    ]


def test_original_product_sources_and_independent_reviewer():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=15)

    reviewer = Path(demo.__file__).read_bytes().replace(b"\r\n", b"\n")
    assert demo.digest(reviewer) == CAPTURE["offline_replay_example_sha256_lf"]
    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Original source objects require full Git history")
    assert git("rev-parse", CAPTURE["head"] + "^{tree}").decode().strip() == CAPTURE["tree"]
    for row in CAPTURE["product_sources"]:
        ref = CAPTURE["head"] + ":" + row["path"]
        assert git("rev-parse", ref).decode().strip() == row["git_blob_id"]
        assert demo.digest(git("show", ref).replace(b"\r\n", b"\n")) == row["sha256_lf"]


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_recreate_reviewed_candidate_from_its_recorded_id(tmp_path, profile, monkeypatch):
    original = CAPTURE["conversions"][profile]
    fixed = UUID(hex=original["job"])
    monkeypatch.setattr("ls_prepost_mcp.jobs.uuid", SimpleNamespace(uuid4=lambda: fixed))
    recording = render_cfile(demo.TEMPLATE, {"state": 8, "fringe": 1}).encode()
    (tmp_path / "view.cfile").write_bytes(recording)
    assert demo.digest(recording) == CAPTURE["recording"]
    assert demo.digest(demo.TEMPLATE.encode()) == CAPTURE["template"]
    result = Service(Settings(tmp_path)).record_to_recipe(
        "view.cfile", file_type="d3plot", expected_counts=demo.COUNTS
    )
    data = result["data"]
    assert data["executed"] is False and data["replay_status"] == "unverified"
    assert data["unverified_lines"] == [1, 4, 5, 7, 9] and data["removed_view_lines"] == []
    assert data["review_sha256"] == original["review"]
    assert len(result["artifacts"]) == 5
    assert {Path(a["path"]).name: a["sha256"] for a in result["artifacts"]} == original["files"]
    spec, text, _, _ = load_recipe(data["recipe"], review_sha256=original["review"])
    assert spec.input_kind == "d3plot" and spec.expected_counts == CAPTURE["counts"] == demo.COUNTS
    for row in CAPTURE["trials"]:
        code = render_cfile(text, validate_parameters(spec.parameters, row["parameters"]))
        assert demo.digest(code.encode()) == row["program"]
        assert row["echo"] == [line for line in code.splitlines() if line.startswith(("state ", "fringe ", "print "))]


@pytest.mark.parametrize("index,state,fringe,quantity,alive,low,high", [
    (0, 8, 1, "stress_x", 5405, 682, 1605),
    (1, 16, 2, "stress_y", 5050, 4025, 1557),
])
def test_projectile_measurements_match_display_precision(index, state, fringe, quantity, alive, low, high):
    from ls_prepost_mcp.fringe_image import compare

    row = CAPTURE["trials"][index]
    assert row["parameters"] == dict(state=state, fringe=fringe)
    ref, observed = row["expected"], row["image"]
    assert ref == CAPTURE["references"][index]
    assert ref["alive"] == alive and ref["quantity"] == observed["quantity"] == quantity
    assert ref["low_id"] == observed["min_id"] == low and ref["high_id"] == observed["max_id"] == high
    assert row["labels"]["observed"] == row["labels"]["source"] == "Projectile Penetrating Plate"
    assert row["returncode"] == 0 and observed["region_pixels"] > 750000
    args = dict(time=ref["time"], values={low: ref["low"], high: ref["high"]}, quantity=quantity)
    assert compare(observed, **args) == row["errors"] == []
    assert compare(dict(observed, min_id=high), **args) == ["min_id"]
    assert compare(dict(observed, ticks=["0", *observed["ticks"][1:]]), **args) == ["tick[0]"]
