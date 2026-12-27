"""Retained real RCFORC evidence for Q07. No XYPlot launch."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/decisions/evidence/q07-public-force/observations.json"
DATA = json.loads(FILE.read_bytes())


def digest(p):
    return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_force_source_and_plot_profiles_remain_scoped_to_the_captured_versions():
    assert digest(FILE) == "f4805cb5b2c7f2274d8bb364b83ed8721a6b60a2c5e4765a5480f3a303751587"
    assert DATA["tree"] == "8c6b798b54bf8fca27fa1f3afd51896621b24fc9"
    assert DATA["commit"] == "fa433c12960ccd1f02b6daac2c9918ab97673022"
    for name in (
        "curve_target_tools.py",
        "domain/results/curves.py",
        "domain/results/ascii_forces.py",
        "gui_curves.py",
    ):
        assert digest(ROOT / "src/ls_prepost_mcp" / name) == DATA["modules_sha256_lf"][name]
    assert len({r["source_sha256"] for r in DATA["host"]}) == 5
    assert len({job for r in DATA["host"] for jobs in r["jobs"].values() for job in jobs}) == 20
    for row in DATA["host"]:
        assert row["samples"] == 1500 and row["rows"] == 1001 and row["peak_absolute_N"] > 0
        assert row["min_step_s"] > DATA["time_step_s"] == 0.00002
        assert 0 < row["source_end_s"] - row["grid_end_s"] < DATA["time_step_s"]
        assert row["grid_end_s"] == (row["samples"] - 1) * DATA["time_step_s"]
        assert set(row["xy_pair_sha256"]) == {"s", "ms"}
        assert set(row["filters"]) == {
            f"{kind}_{hz}_{unit}" for kind in ("sae", "bw") for hz in (60, 600) for unit in ("s", "ms")
        }


def test_xyplot_keeps_control_samples_and_all_endpoints_in_tolerance():
    left, right = DATA["native"]
    assert (left["file_version"], left["profile"]) == ("4.13.0.1", "full")
    assert (right["file_version"], right["profile"]) == ("4.14.0.1", "compact")
    assert left["executable_sha256"] != right["executable_sha256"]
    cases = {r["case"]: r for r in DATA["host"]}
    for run in (left, right):
        assert len(run["comparisons"]) == 8
        assert {(r["case"], r["kind"], r["frequency"]) for r in run["comparisons"]} == {
            (c, kind, hz)
            for c in ("Baseline_5mm", "D12_Position30_3mm")
            for kind in ("sae", "bw")
            for hz in (60, 600)
        }
        for row in run["comparisons"]:
            assert (
                row["unit"] == "s"
                and row["command"] == f"xyplot 1 filter {row['kind']} {row['frequency']} sec 0"
            )
            assert row["curve_job"] == cases[row["case"]]["jobs"][run["profile"]][1]
            assert (
                row["samples"] == row["control"]["sample_count"] == 1500
                and row["control"]["row_order_preserved"]
            )
            assert row["control"]["native_storage_dtype"] == "float32"
            assert (
                row["control"]["relative_tolerance_to_native_storage"] == 5e-11
                and row["control"]["absolute_tolerance"] == 0
            )
            assert row["rtol"] == 2e-5 and row["atol"] > 0
            assert (
                row["mismatched"] == 0 and row["first_mismatch"] is None and row["maximum_error_ratio"] <= 1
            )
            assert (
                len(row["endpoint_errors"]) == 2 and max(row["endpoint_errors"]) <= row["max_absolute_error"]
            )
    assert [r["filtered_sha256"] for r in left["comparisons"]] == [
        r["filtered_sha256"] for r in right["comparisons"]
    ]
