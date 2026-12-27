"""Check A07 generated artifacts and two retained 4.13 measurement receipts, offline."""

import hashlib
import json
import math
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest

from ls_prepost_mcp.automation.recipes import load_recipe, validate_parameters
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.service import Service

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
RAW = (EVIDENCE / "a07-linked-measurement/observations.json").read_bytes().replace(b"\r\n", b"\n")
DATA = json.loads(RAW)
PRIOR = json.loads((EVIDENCE / "a07-panel-recording/observations.json").read_bytes())
BASE = (b"top\r\nshad\r\nmeasure axes set 0\r\nmeasure scalefactor 1\r\n"
        b"measure dist N11 N23\r\nmeasure dist N37 N11\r\n")
MODEL = (ROOT / "examples/native/part_sets/panels.k").read_bytes().replace(b"\r\n", b"\n")
POINTS = {int(line.split(",")[0]): tuple(map(float, line.split(",")[1:]))
          for line in MODEL.decode().split("*NODE\n")[1].split("*ELEMENT_SHELL")[0].splitlines()}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def test_actual_run_and_subsequent_source_anchor_are_distinct():
    assert sha(RAW) == "d2f0f7fc2d1b956aba54f7bd23c791ec9974d6be1b6f50db6401053ec85fec62"
    assert DATA["head"] == "82a17e5e5614b0d562a32cee0574d9772ae04c2a"
    assert DATA["tree"] == "c1409ea97fd61a72924a03546502d91712b63200"
    assert DATA["source_anchor"] == "d97ecec014dec7ff0099101ec4720c8cda239fcf"
    assert DATA["native"] and DATA["version"] == PRIOR["version"] == "4.13.0.1"
    assert DATA["executable_sha256"] == PRIOR["executable_sha256"]
    assert sha(MODEL.replace(b"\n", b"\r\n")) == DATA["model"] == PRIOR["model_sha256"]
    assert sha(BASE) == DATA["base_recording_sha256"] == PRIOR["recording"]["source_sha256"]
    assert len(DATA["source_sha256_lf"]) == 6 and not re.search(rb"[a-zA-Z]:[\\/]", RAW)


def test_source_files_correspond_to_the_captured_tree():
    shallow = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT,
                             capture_output=True, text=True, timeout=15)
    if shallow.returncode or shallow.stdout.strip() == "true":
        pytest.skip("Historical source identity needs complete Git history")
    anchor = DATA["source_anchor"]
    tree = subprocess.check_output(["git", "rev-parse", anchor + "^{tree}"], cwd=ROOT, text=True, timeout=15)
    assert tree.strip() == DATA["tree"]
    for path, digest in DATA["source_sha256_lf"].items():
        raw = subprocess.check_output(["git", "show", anchor + ":" + path], cwd=ROOT, timeout=15)
        assert sha(raw.replace(b"\r\n", b"\n")) == digest


def test_rebuild_same_conversion_and_replay_both_rendered_commands(tmp_path, monkeypatch):
    source = tmp_path / "native.cfile"
    source.write_bytes(BASE + b"genselect clear\r\n")
    previous, = [v for v in PRIOR["recording"]["conversions"] if v["label"] == "unknown"]
    assert sha(source.read_bytes()) == DATA["source"] == previous["artifact_sha256"]["source.cfile"]
    fixed = UUID(hex=DATA["convert"])
    monkeypatch.setattr("ls_prepost_mcp.jobs.uuid", SimpleNamespace(uuid4=lambda: fixed))
    service = Service(Settings(tmp_path))
    result = service.record_to_recipe("native.cfile", bindings=DATA["bindings"],
                                      expected_counts={"nodes": 6, "elements": 2})
    data = result["data"]
    assert data["executed"] is False and data["review_sha256"] == DATA["review_sha256"]
    assert data["removed_view_lines"] == [1, 2] and data["unverified_lines"] == [7]
    files = {Path(row["path"]).name: sha(Path(row["path"]).read_bytes()) for row in result["artifacts"]}
    assert len(files) == 5 and files == DATA["artifacts"]
    spec, template, _, _ = load_recipe(data["recipe"], review_sha256=DATA["review_sha256"])
    assert template.count("{{reference}}") == 2 and template.count("{{target}}") == 1
    for trial in DATA["trials"]:
        rendered = render_cfile(template, validate_parameters(spec.parameters, trial["parameters"]))
        assert sha(rendered.encode()) == trial["program_sha256"]
        assert rendered.splitlines() == [line for line in trial["measured_echo"]
                                         if line.startswith(("measure ", "genselect "))]


def test_each_native_measurement_matches_independent_model_coordinates():
    trials = DATA["trials"]
    assert [t["entry"] for t in trials] == ["compact.run_recipe", "generated_pytest"]
    for key in ("job", "pid", "program_sha256", "receipt", "echo", "contract"):
        assert len({trial[key] for trial in trials}) == 2
    for trial, (a, b) in zip(trials, [(11, 23), (41, 53)], strict=True):
        assert trial["status"] == "succeeded" and trial["returncode"] == 0
        assert trial["graphics"] is False and trial["launch_mode"] == "c"
        assert trial["counts"] == {"nodes": 6, "elements": 2, "states": 1}
        assert trial["parameters"] == {"reference": a, "target": b}
        lines = trial["measured_echo"]
        assert len(lines) == 11 and lines[-1] == "genselect clear"
        for n, ((x, y), row) in enumerate(zip([(a, b), (37, a)], trial["measurements"], strict=True)):
            assert (row["start"], row["end"]) == (x, y)
            command, start, end, values = lines[2 + 4*n:6 + 4*n]
            assert command == f"measure dist N{x} N{y}"
            for line, node in ((start, x), (end, y)):
                label, xyz = line.split(", xyz=")
                assert label.split() == ["Nid#", str(node)]
                assert tuple(map(float, xyz.split(","))) == POINTS[node]
            observed = dict(field.split("=") for field in values.split())
            assert set(observed) == {"dx", "dy", "dz", "dist"}
            for axis, c0, c1 in zip(("dx", "dy", "dz"), POINTS[x], POINTS[y], strict=True):
                assert float(observed[axis]) == row[axis] == c1 - c0
            assert float(observed["dist"]) == row["distance"]
            assert math.isclose(row["distance"], math.dist(POINTS[x], POINTS[y]), rel_tol=1e-5)
