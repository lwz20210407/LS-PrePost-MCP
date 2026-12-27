"""Inspect the five-build RCFORC control and filtered XY exports without starting LS-PrePost."""

import hashlib
import json
import re
from itertools import product
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/q07-public-force"
VERSIONS = {f"4.{i}.0.1" for i in range(10, 15)}
CASES = {"Baseline_5mm", "D12_Position30_3mm"}
UNITS = {"s": "sec", "ms": "msec"}


def receipt(path, expected):
    raw = (FOLDER / path).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == expected
    return json.loads(raw)


NEW = receipt("matrix-d14.json", "39eee03802214a4009ece6289277743aaf3bb7a0b02d8ee0df9de5b78b6c4937")
OLD = receipt("observations.json", NEW["prior_sha256_lf"])


def test_real_time_grids_use_original_full_and_compact_inputs():
    assert NEW["actual_git_revision"] == "96193f8e751803798e18cda395880a4608af084b"
    assert NEW["source_tree"] == "58ea13abfe8f2a3662adea94f87533da366a322d"
    assert NEW["host_execution_tree"] == OLD["tree"] == "8c6b798b54bf8fca27fa1f3afd51896621b24fc9"
    assert NEW["source_snapshot_sha256"] == "ed08ff321a57eb7c93a89650eaaa1a4977bca536499a5934aacf1e2fb02b2327"
    assert NEW["modules_sha256_lf"] == OLD["modules_sha256_lf"]
    host = {row["case"]: row for row in OLD["host"]}
    assert len(host) == 5 and OLD["time_step_s"] == 0.00002
    groups = {(run["file_version"], run["unit"]) for run in NEW["native"]}
    assert len(NEW["native"]) == len(groups) == 8
    assert groups == set(product(VERSIONS, UNITS)) - {("4.13.0.1", "s"), ("4.14.0.1", "s")}
    hashes = set()
    configurations = {}
    for run in NEW["native"]:
        v = run["file_version"]
        assert run["profile"] == ("full" if v in {"4.11.0.1", "4.13.0.1"} else "compact")
        assert len(run["comparisons"]) == 8
        for row in run["comparisons"]:
            assert row["case"] in CASES and row["unit"] == run["unit"]
            assert row["curve_job"] == host[row["case"]]["jobs"][run["profile"]][1]
            assert row["returncode"] == 0 and row["pid"] > 0 and row["graphics"] is False
            assert 1 <= row["worst_sample"] <= row["samples"] == 1500
            assert configurations.setdefault(v, row["config_sha256"]) == row["config_sha256"]
            for key in ("engine_receipt_sha256", "command_echo_sha256"):
                assert re.fullmatch("[0-9a-f]{64}", row[key]) and row[key] not in hashes
                hashes.add(row[key])
    assert len(hashes) == 128 and configurations.keys() == VERSIONS


def test_each_physical_input_and_unit_matches_all_five_builds_including_both_endpoints():
    measurements = {}
    builds = {}
    ratios = {"s": [], "ms": []}
    for run in OLD["native"] + NEW["native"]:
        version = run["file_version"]
        assert builds.setdefault(version, run["executable_sha256"]) == run["executable_sha256"]
        for row in run["comparisons"]:
            case, kind, rate, unit = (row[key] for key in ("case", "kind", "frequency", "unit"))
            assert row["command"] == f"xyplot 1 filter {kind} {rate} {UNITS[unit]} 0"
            control = row["control"]
            assert row["samples"] == control["sample_count"] == 1500
            assert control["native_storage_dtype"] == "float32" and control["row_order_preserved"] is True
            assert control["relative_tolerance_to_native_storage"] == 5e-11 and control["absolute_tolerance"] == 0
            assert row["rtol"] == 2e-5 and row["atol"] > 0
            assert len(row["endpoint_errors"]) == 2 and max(row["endpoint_errors"]) <= row["max_absolute_error"]
            assert 0 <= row["maximum_error_ratio"] <= 1
            assert row["mismatched"] == 0 and row["first_mismatch"] is None
            ratios[unit].append(row["maximum_error_ratio"])
            group = measurements.setdefault((case, kind, rate, unit), {})
            assert version not in group
            group[version] = tuple(row[k] for k in (
                "script_sha256", "input_xy_sha256", "control_sha256", "filtered_sha256", "endpoint_errors",
                "max_absolute_error", "maximum_error_ratio", "atol",
            ))
    assert builds.keys() == VERSIONS and len(set(builds.values())) == 5
    assert measurements.keys() == set(product(CASES, {"bw", "sae"}, {60, 600}, UNITS))
    for group in measurements.values():
        assert group.keys() == VERSIONS
        assert all(record == group["4.10.0.1"] for record in group.values())
    assert len(ratios["s"]) == len(ratios["ms"]) == 40
    assert max(ratios["s"]) < 0.294 and max(ratios["ms"]) < 0.783
