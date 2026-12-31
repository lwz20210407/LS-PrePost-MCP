"""A09. Audit the archived serial recovery boundary without launching a native process."""

import csv
import hashlib
import json
import math
import re
import subprocess
from copy import deepcopy
from datetime import datetime
from pathlib import Path

import pytest

from ls_prepost_mcp.automation.sweeps import _plot
from ls_prepost_mcp.programs import render

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "docs/decisions/evidence"
EVIDENCE = ARCHIVE / "a09-serial-recovery"
RECIPE = ROOT / "src/ls_prepost_mcp/native/recipes/node_distance"
HEAD = "316b4d01a6f2c5885a64ab74412208c3d792b714"
CAPTURE = json.loads((EVIDENCE / "observations.json").read_bytes())
COLUMNS = ("dx", "dy", "dz", "distance")


def lf(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def test_source_scope_and_earlier_captures():
    raw = lf(EVIDENCE / "observations.json")
    assert sha(raw) == "28e324a7fd429559245cb3cf061f1b68d3ae6ad67b129deeadbcbdc27d7abec5"
    assert not re.search(rb'(?i)"[A-Z]:[\\/]|\\\\|native-config|APPDATA', raw)
    assert sha(lf(ARCHIVE / "a09-parallel/observations.json")) == (
        "79418de3ce35b9bd8f535eecb214b59503857668fc1c5b127b850b2acf10d3ad"
    )
    assert sha(lf(ARCHIVE / "a09-recipe-sweep/observations.json")) == (
        "4153dccd39a1fbb9134fe71b770d562ae32308379fbbb8323f040f5bcb1e1c4e"
    )
    assert CAPTURE["head"] == HEAD and CAPTURE["tree"] == "6a5b0018a0faf7801548c603400dfc959caa9fa4"
    assert CAPTURE["version"] == "4.13.0.1" and not CAPTURE["task_status_changed"]
    assert CAPTURE["exe"] == "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"
    cases = json.loads((ARCHIVE / "a08-measurements/models.json").read_bytes())["cases"]
    model, = [row for row in cases if row["case"] == "example-14"]
    assert model["sha256"] == CAPTURE["model"] and model["page"] == CAPTURE["source_page"]
    assert model["node_count"] == 324 and model["element_count"] == 192
    for item in (model["node"], model["node2"]):
        actual = CAPTURE["nodes"][str(item["id"])]
        assert (item["xyz"], item["line"]) == (actual["xyz"], actual["line"])


def test_original_runtime_files_have_real_git_identities():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=20)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Original source objects require full Git history")
    assert git("rev-parse", HEAD + "^{tree}").decode().strip() == CAPTURE["tree"]
    assert len({r["path"] for r in CAPTURE["product_sources"]}) == 9
    for entry in CAPTURE["product_sources"]:
        ref = HEAD + ":" + entry["path"]
        assert git("rev-parse", ref).decode().strip() == entry["blob"]
        assert sha(git("show", ref).replace(b"\r\n", b"\n")) == entry["sha256_lf"]


def verify_phases(record):
    stages = record["profiles"]
    assert [step["phase"] for step in stages] == ["pause", "stop", "resume", "repeat"]
    assert [step["profile"] for step in stages] == ["full", "compact"] * 2
    assert [step["tool"] for step in stages] == ["run_sweep", "lspp_run_operation"] * 2
    assert [step["exit"] for step in stages] == [0, 77, 0, 0]
    assert [step["resume"] for step in stages] == [None] + [record["parent"]] * 3
    assert [step["dispatch_limit"] for step in stages] == [1, 1, None, None]
    assert [step["count"] for step in stages] == [30, 59, 121, 121]
    assert len({s["files_sha256"] for s in stages}) == 3
    assert stages[2]["files_sha256"] == stages[3]["files_sha256"]
    first, interrupted, restored, repeated = [s["tracked"] for s in stages]
    assert [len(s) for s in (first, interrupted, restored, repeated)] == [6, 11, 25, 25]
    assert first == {p: values for p, values in interrupted.items() if p.startswith("c00/")}
    assert "c00/case.json" in first and "c01/case.json" not in interrupted
    assert {p[:3] for p in interrupted} == {"c00", "c01"}
    assert all(restored[p] == value for p, value in interrupted.items())
    assert restored["c01/case.json"][1] == record["recovered_receipt_sha256"]
    assert restored == repeated
    assert record["initial_counts"] == {"succeeded": 1, "pending": 4}
    assert record["status"] == "partial" and record["counts"] == {"succeeded": 4, "failed": 1}
    assert record["workers"] == 1 and record["native_jobs"] == 4
    assert len({p["job"] for p in record["processes"]}) == len(record["processes"]) == 4
    assert [r["index"] for r in record["processes"]] == [0, 1, 3, 4]
    last = None
    for process in record["processes"]:
        start, end = (datetime.fromisoformat(process[key]) for key in ("start", "end"))
        assert start < end and (last is None or last <= start)
        last = end
        assert process["launch"] == "c" and not process["graphics"] and process["exit_code"] == 0
        assert process["isolation"] == "windows_job" and not process["preferences_modified"]
        assert not process["diagnostics"] and not process["timed_out"]
        prefix = f'c{process["index"]:02}/'
        assert restored[prefix + "case.json"][1] == process["case_sha256"]
        folder = prefix + "jobs/" + process["job"] + "/"
        for name, key in (("program.scl", "program"), ("job.json", "native_job"),
                          ("recipe-result.json", "recipe"), ("distance.csv", "csv_sha256")):
            assert restored[folder + name][1] == process[key]
        assert restored[folder + "input_data"][1] == record["model"]


def test_verified_child_precedes_recovery_receipt_and_is_not_replayed():
    verify_phases(CAPTURE)


@pytest.mark.parametrize("change", ["overlap", "rewrite", "premature", "duplicate", "receipt"])
def test_reject_inconsistent_recovery_evidence(change):
    item = deepcopy(CAPTURE)
    stop = item["profiles"][1]["tracked"]
    if change == "overlap":
        item["processes"][1]["start"] = item["processes"][0]["start"]
    elif change == "rewrite":
        stop[next(k for k in stop if k.startswith("c01/") and k.endswith("/distance.csv"))][0] += 1
    elif change == "premature":
        stop["c01/case.json"] = item["profiles"][2]["tracked"]["c01/case.json"]
    elif change == "duplicate":
        item["processes"][2]["job"] = item["processes"][1]["job"]
    else:
        item["recovered_receipt_sha256"] = "f" * 64
    with pytest.raises(AssertionError):
        verify_phases(item)


def test_rebuild_programs_csv_and_curve_from_reference_coordinates():
    raw = lf(EVIDENCE / "summary.csv")
    assert sha(raw.replace(b"\n", b"\r\n")) == CAPTURE["summary_sha256"]
    table = list(csv.DictReader(raw.decode("ascii").splitlines(), strict=True))
    assert len(table) == len(CAPTURE["cases"]) == 5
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
        if i == 2:
            assert a == b == 1 and row["status"] == "failed" and i not in observed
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
    assert svg == _plot(plotted) and sha(svg) == CAPTURE["svg_sha256"] and svg.count(b"<circle") == 4
