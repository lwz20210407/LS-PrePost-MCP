"""A09 host-only interruption recovery with the same table as the serial native run."""

import csv
import hashlib
import io
import json
import math
import re
import subprocess
from pathlib import Path

import pytest

from ls_prepost_mcp.automation.sweeps import _plot

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "docs/decisions/evidence/a09-host-grid"
HISTORY = HERE.parent / "a09-serial-grid"
DATA = json.loads((HERE / "observations.json").read_bytes())
PRIOR = json.loads((HISTORY / "observations.json").read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def stable(data):
    return sha(json.dumps(data, sort_keys=True, allow_nan=False).encode())


def lf(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def test_host_measurements_preserve_the_serial_execution_and_its_input():
    raw = lf(HERE / "observations.json")
    assert sha(raw) == "6bbc65931e1119599bf5445c0dd0843aa67d3947bdc633c62cd6fe8898ae1fd4"
    public_url = b"https://lsdyna.synopsys.com/example-14/"
    assert raw.count(public_url) == 1
    assert not re.search(rb"(?i)pythonwoking|appdata|[a-z]:[\\/]", raw.replace(public_url, b""))
    assert sha(lf(HISTORY / "observations.json")) == DATA["history"]
    assert sha(lf(HISTORY / "summary.csv")) == DATA["history_csv"]
    assert DATA["backend"] == "keyword" and DATA["workers"] == 2
    assert not DATA["accepted"] and not DATA["native_executed"] and not DATA["solver_executed"]
    assert DATA["parent"] != PRIOR["parent"] and DATA["plan"] != PRIOR["plan"]
    assert DATA["raw_files"] == 142 and DATA["status"] == "partial"
    assert DATA["counts"] == {"succeeded": 49, "failed": 1}
    assert DATA["source"]["model"] == PRIOR["model"] == DATA["aggregates"]["model.k"][0]
    assert DATA["source"]["cases"] == stable(PRIOR["cases"])
    assert DATA["source"]["files"] == 1200
    assert DATA["source"]["head"] == "e4a759614b7c245a4ab585e2f3783d4b28644208"
    assert DATA["source"]["source"] == "5baf840f473bebdb2ce91532ac7acfca83bf6ab6316cd1e091457798d23cd2e8"
    previous = json.loads((HERE.parent / "a09-publication-guard/observations.json").read_bytes())["source_lf"]
    assert previous.keys() == DATA["bindings"].keys() and len(previous) == 24
    assert previous == DATA["bindings"]
    assert all(sha(lf(ROOT / key)) == value for key, value in DATA["bindings"].items())


def test_archived_grid_sources_match_the_recorded_tree():
    def git(*args, data=None):
        return subprocess.check_output(["git", *args], cwd=ROOT, input=data, timeout=35)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("The measured files require the original Git objects")
    head = DATA["source"]["head"]
    assert git("rev-parse", head + "^{tree}").decode().strip() == DATA["source"]["tree"]
    rows = "".join(f"{head}:{path}\n" for path in DATA["bindings"])
    stream = io.BytesIO(git("cat-file", "--batch", data=rows.encode()))
    for path, value in DATA["bindings"].items():
        _, kind, length = stream.readline().split()
        assert kind == b"blob" and sha(stream.read(int(length)).replace(b"\r\n", b"\n")) == value, path
        assert stream.read(1) == b"\n"
    assert not stream.read()


def test_interrupted_case_and_completed_files_are_never_rewritten():
    stamps = DATA["stamps"]
    assert len(stamps) == 99 and "c24/distance.csv" not in stamps
    assert DATA["prior_receipts"] == 25 and DATA["case24"] == PRIOR["invalid"]
    assert DATA["case25"]["id"] == "grid_4_4"
    assert DATA["case25"]["sha256"] == stamps["c25/distance.csv"][1]
    assert set(DATA["aggregates"]) == {"distance.svg", "job.json", "model.k", "summary.csv"}
    assert all(time > 0 and re.fullmatch("[a-f0-9]{64}", digest) for time, digest in stamps.values())
    assert all(time > 0 and re.fullmatch("[a-f0-9]{64}", digest) for digest, time in DATA["aggregates"].values())
    assert len(DATA["phases"]) == 4
    for record, phase, profile, code, count, end in zip(
        DATA["phases"], ("pause", "stop", "resume", "repeat"), ("full", "compact", "full", "compact"),
        (0, 77, 0, 0), (26, 50, 99, 99), (13, 25, 50, 50),
    ):
        assert (record["phase"], record["profile"], record["code"], record["files"]) == (phase, profile, code, count)
        assert record["samples"] > 0 and not record["orphaned"] and record["native_processes"] == 0
        assert (record["reply"] is None) is (phase == "stop")
        names = {f"c{i:02}/case.json" for i in range(end)}
        names |= {f"c{i:02}/distance.csv" for i in range(end) if i != 24}
        arguments = dict(model="plate.k", cases=PRIOR["cases"], backend="keyword", recipe="node_distance",
                         workers=2, launch_mode="c")
        if phase != "pause":
            arguments["resume_job_id"] = DATA["parent"]
        if phase in ("pause", "stop"):
            arguments["max_cases"] = 13
        if phase == "stop":
            names.add("c25/distance.csv")
            assert "c25/case.json" not in names
        if profile == "compact":
            arguments = dict(operation="run_sweep", execution="direct", arguments=arguments)
        assert record["tool"] == ("lspp_run_operation" if profile == "compact" else "run_sweep")
        assert stable(dict(name=record["tool"], arguments=arguments)) == record["request"]
        assert len(names) == count and stable({p: stamps[p] for p in names}) == record["manifest"]


def test_all_results_match_the_grid_and_the_separate_414_series():
    raw = lf(HERE / "summary.csv")
    assert sha(raw) == DATA["csv_lf"]
    assert sha(raw.replace(b"\n", b"\r\n")) == DATA["aggregates"]["summary.csv"][0]
    rows = list(csv.DictReader(raw.decode().splitlines(), strict=True))
    history = list(csv.DictReader(lf(HISTORY / "summary.csv").decode().splitlines(), strict=True))
    assert len(rows) == len(history) == 50
    errors, points = [], []
    for i, (row, prior) in enumerate(zip(rows, history)):
        assert all(row[k] == prior[k] for k in ("id", "start_id", "end_id", "model_sha256", "status"))
        assert row["model_sha256"] == PRIOR["model"] and row["plan_sha256"] == DATA["plan"]
        assert row["start_id"] == "161" and not row["job_id"]
        if i == 24:
            assert row["status"] == "failed" and row["end_id"] == "161" and not row["artifact"]
            assert not any(row[k] for k in ("dx", "dy", "dz", "distance", "sha256"))
            points.append({"status": "failed"})
            continue
        a, b = divmod(i - int(i > 24), 7)
        assert row["id"] == f"grid_{a + 1}_{b + 1}" and row["status"] == "succeeded"
        assert int(row["end_id"]) == 4 + 36 * (a + 1) + 4 * (b + 1)
        assert row["artifact"] == f"c{i:02}/distance.csv" and row["sha256"] == DATA["stamps"][row["artifact"]][1]
        expected = ((a - 3) * 1.25, (b - 3) * 1.25, 1.0)
        for key, value in zip(("dx", "dy", "dz", "distance"), (*expected, math.hypot(*expected))):
            assert float(row[key]) == value and math.isclose(value, float(prior[key]), rel_tol=1e-6)
            errors.append(abs(value - float(prior[key])))
        points.append(dict(id=row["id"], status="succeeded", values={"distance": float(row["distance"])}))
    assert len(errors) == 196 and max(errors) == DATA["max_error_vs_native"] < 4.328e-10
    svg = lf(HISTORY / "distance.svg")
    assert sha(svg) == DATA["svg_lf"] == DATA["aggregates"]["distance.svg"][0]
    assert svg == _plot(points) and svg.count(b"<circle ") == 49
