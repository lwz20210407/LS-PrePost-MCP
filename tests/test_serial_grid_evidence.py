"""Verify the fifty-row D22 sweep, including partial results that preceded a host exit."""

import csv
import hashlib
import json
import math
import re
import subprocess
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree

import pytest

from ls_prepost_mcp.automation.sweeps import _plot
from ls_prepost_mcp.programs import render

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "docs/decisions/evidence"
EVIDENCE = ARCHIVE / "a09-serial-grid"
RECIPE = ROOT / "src/ls_prepost_mcp/native/recipes/node_distance"
HEAD = "4cedff287f911db6ce696099990128992cbd60a0"
CAPTURE = json.loads((EVIDENCE / "observations.json").read_bytes())
COLUMNS = ("dx", "dy", "dz", "distance")
SUCCESS = [i for i in range(50) if i != 24]


def lf(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def stable(value):
    return sha(json.dumps(value, sort_keys=True, allow_nan=False).encode())


def test_source_and_older_serial_capture():
    raw = lf(EVIDENCE / "observations.json")
    assert sha(raw) == "dc5c0ec687c72c6c1a3e7b506abc5f9dbc4493faa77b71fc15ac0ef2818c9e10"
    assert not re.search(rb'(?i)"[A-Z]:[\\/]|\\\\|native-config|APPDATA', raw)
    assert sha(lf(ARCHIVE / "a09-serial-recovery/observations.json")) == (
        "28e324a7fd429559245cb3cf061f1b68d3ae6ad67b129deeadbcbdc27d7abec5"
    )
    assert CAPTURE["head"] == HEAD and CAPTURE["tree"] == "336bc0eee2a3a6170e46165e8f42eee83cdb1465"
    assert CAPTURE["version"] == "4.14.0.1" and not CAPTURE["task_status_changed"]
    assert CAPTURE["exe"] == "7d3e6c93b531e439df1514922acadfc4d410831f83faa2c5a4bef1aecc427cd2"
    assert CAPTURE["source_snapshot"] == "f48ecdb3693eeccfb402459fb9ae93c02079e527f99117993677e71748eb30ae"
    assert CAPTURE["source_files"] == 1078 and not CAPTURE["source_modified"]
    registry = json.loads((ARCHIVE / "a08-measurements/models.json").read_bytes())["cases"]
    model, = [row for row in registry if row["case"] == "example-14"]
    assert model["sha256"] == CAPTURE["model"] and model["page"] == CAPTURE["source_page"]
    assert model["node_count"] == 324 and model["element_count"] == 192


def test_source_git_objects_and_recipe():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=20)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Original source objects require full Git history")
    assert git("rev-parse", HEAD + "^{tree}").decode().strip() == CAPTURE["tree"]
    assert len({r["path"] for r in CAPTURE["product_sources"]}) == len(CAPTURE["product_sources"]) == 12
    for entry in CAPTURE["product_sources"]:
        ref = HEAD + ":" + entry["path"]
        assert git("rev-parse", ref).decode().strip() == entry["blob"]
        assert sha(git("show", ref).replace(b"\r\n", b"\n")) == entry["sha256_lf"]


def test_full_input_grid_and_original_fixed_columns():
    expected = []
    coordinates = {161: (5.0, 5.0, 0.0)}
    for x in range(1, 8):
        for y in range(1, 8):
            end = 4 + 36 * x + 4 * y
            coordinates[end] = (1.25 * x, 1.25 * y, 1.0)
            expected.append(dict(id=f"grid_{x}_{y}", parameters=dict(start_id=161, end_id=end)))
    expected.insert(24, dict(id="invalid", parameters=dict(start_id=161, end_id=161)))
    assert len(expected) == 50 and expected == CAPTURE["cases"]
    assert sha((json.dumps(expected, indent=2) + "\n").encode()) == CAPTURE["table_sha256"]
    assert len(CAPTURE["nodes"]) == len(coordinates) == 50
    for key, xyz in coordinates.items():
        point = CAPTURE["nodes"][str(key)]
        assert xyz == tuple(point["xyz"]) and point["line"] == 265 + key
        original = f"{key:8d}" + "".join(f"{v:16.8f}" if v else "             0.0" for v in xyz)
        assert point["digest"] == sha(original.encode("ascii"))


def verify_recovery(record):
    steps = record["profiles"]
    assert [r["phase"] for r in steps] == ["pause", "stop", "resume", "repeat"]
    assert [r["profile"] for r in steps] == ["full", "compact"] * 2
    assert [r["tool"] for r in steps] == ["run_sweep", "lspp_run_operation"] * 2
    assert [r["exit"] for r in steps] == [0, 77, 0, 0]
    assert [r["resume"] for r in steps] == [None] + [record["parent"]] * 3
    assert [r["dispatch_limit"] for r in steps] == [13, 13, None, None]
    assert [r["count"] for r in steps] == [390, 750, 1471, 1471]
    assert [r["tracked_count"] for r in steps] == [78, 150, 295, 295]
    assert len({r["desktop"] for r in steps}) == 4 and all(r["samples"] > 0 for r in steps)
    assert all(not (r["timeout"] or r["monitor_errors"] or r["orphan_count"]) for r in steps)
    assert [r["simultaneous"] for r in steps] == [1, 1, 1, 0]
    assert len({r["files_sha256"] for r in steps}) == 3 and steps[2]["files_sha256"] == steps[3]["files_sha256"]
    files = record["tracked"]
    assert len(files) == 295 and all(mtime > 0 and len(digest) == 64 for mtime, digest in files.values())
    before = {k: v for k, v in files.items() if int(k[1:3]) < 13}
    stop = {k: v for k, v in files.items() if int(k[1:3]) < 26 and k != "c25/case.json"}
    assert [stable(stage) for stage in (before, stop, files, files)] == [step["tracked_sha256"] for step in steps]
    assert files["c25/case.json"][1] == record["recovered_receipt_sha256"]
    assert record["initial_counts"] == {"succeeded": 13, "pending": 37}
    assert record["status"] == "partial" and record["counts"] == {"succeeded": 49, "failed": 1}
    assert record["workers"] == 1 and record["native_jobs"] == 49
    assert [len(r["observed"]) for r in steps] == [13, 12, 24, 0]
    events = [event for step in steps for event in step["observed"]]
    processes = record["processes"]
    assert len({row["occurrence"] for row in events}) == len({r["job"] for r in processes}) == len(processes) == 49
    assert [r["job"] for r in events] == [r["job"] for r in processes]
    assert [r["index"] for r in processes] == SUCCESS
    latest = None
    for proc in processes:
        start, end = (datetime.fromisoformat(proc[key]) for key in ("start", "end"))
        assert start < end and (latest is None or latest <= start)
        latest = end
        assert proc["launch"] == "c" and not proc["graphics"] and proc["exit_code"] == 0
        assert proc["isolation"] == "windows_job" and not proc["preferences_modified"]
        assert not proc["diagnostics"] and not proc["timed_out"]
        prefix = f'c{proc["index"]:02}/'
        assert files[prefix + "case.json"][1] == proc["case_sha256"]
        folder = prefix + "jobs/" + proc["job"] + "/"
        assert files[folder + "input_data"][1] == record["model"]
        for name, key in (("program.scl", "program"), ("job.json", "native_job"),
                          ("recipe-result.json", "recipe"), ("distance.csv", "csv_sha256")):
            assert files[folder + name][1] == proc[key]


def test_all_finished_records_survive_the_host_exit():
    verify_recovery(CAPTURE)


@pytest.mark.parametrize("fault", ["overlap", "rewrite", "duplicate", "rerun", "receipt", "orphan", "reorder"])
def test_inconsistent_or_repeated_dispatch_is_detected(fault):
    item = deepcopy(CAPTURE)
    steps = item["profiles"]
    if fault == "overlap":
        item["processes"][1]["start"] = item["processes"][0]["start"]
    elif fault == "rewrite":
        item["tracked"]["c13/case.json"][0] += 1
    elif fault == "duplicate":
        steps[2]["observed"][0]["occurrence"] = steps[1]["observed"][-1]["occurrence"]
    elif fault == "rerun":
        steps[3]["observed"].append(steps[0]["observed"][4])
    elif fault == "receipt":
        item["recovered_receipt_sha256"] = "f" * 64
    elif fault == "orphan":
        steps[1]["orphan_count"] = 1
    elif fault == "reorder":
        steps[1]["observed"].reverse()
    with pytest.raises(AssertionError):
        verify_recovery(item)


def test_rebuild_programs_csv_and_curve_from_reference_coordinates():
    raw = lf(EVIDENCE / "summary.csv")
    assert sha(raw.replace(b"\n", b"\r\n")) == CAPTURE["summary_sha256"]
    table = list(csv.DictReader(raw.decode("ascii").splitlines(), strict=True))
    assert len(table) == len(CAPTURE["cases"]) == 50
    observed = {r["index"]: r for r in CAPTURE["processes"]}
    points = {int(k): v["xyz"] for k, v in CAPTURE["nodes"].items()}
    template = lf(RECIPE / "template.scl").decode("utf8")
    plotted = []
    for i, (row, source) in enumerate(zip(table, CAPTURE["cases"], strict=True)):
        assert row["id"] == source["id"] and row["plan_sha256"] == CAPTURE["plan"]
        assert row["model_sha256"] == CAPTURE["model"]
        params = {k: int(row[k]) for k in ("start_id", "end_id")}
        assert params == source["parameters"]
        plotted.append(dict(id=row["id"], status=row["status"]))
        a, b = params["start_id"], params["end_id"]
        if i == 24:
            assert a == b == 161 and row["status"] == "failed" and i not in observed
            assert "distinct" in CAPTURE["invalid"]["error"]
            assert not any(row[k] for k in (*COLUMNS, "sha256", "job_id", "artifact"))
            continue
        proc = observed[i]
        assert row["status"] == "succeeded" and row["job_id"] == proc["job"]
        assert row["artifact"] == f'c{i:02}/jobs/{proc["job"]}/distance.csv'
        assert sha(render(template, params).encode()) == proc["program"]
        line = ",".join([str(a), str(b), *proc["csv_values"]])
        assert sha(("start_id,end_id,dx,dy,dz,distance\r\n" + line + "\r\n").encode()) == (
            proc["csv_sha256"]
        ) == row["sha256"]
        delta = [y - x for x, y in zip(points[a], points[b], strict=True)]
        expected = delta + [math.hypot(*delta)]
        actual = [float(row[k]) for k in COLUMNS]
        assert expected == proc["expected"] and actual == proc["values"] == list(map(float, proc["csv_values"]))
        assert all(math.isclose(x, y, rel_tol=1e-6) for x, y in zip(actual, expected, strict=True))
        plotted[-1]["values"] = dict(zip(COLUMNS, actual, strict=True))
    svg = lf(EVIDENCE / "distance.svg")
    assert svg == _plot(plotted) and sha(svg) == CAPTURE["svg_sha256"] and svg.count(b"<circle") == 49
    chart = ElementTree.fromstring(svg)
    dots = [f"{el.attrib['cx']} {el.attrib['cy']}" for el in chart.findall(".//{*}circle")]
    assert len(dots) == 49
    points = dict(zip(SUCCESS, dots, strict=True))
    lines = [p.attrib["d"] for p in chart.findall(".//{*}path") if "L" in p.attrib["d"]]
    assert len(lines) == 47 and lines == [f"M{points[i-1]}L{points[i]}" for i in SUCCESS if i - 1 in points]
