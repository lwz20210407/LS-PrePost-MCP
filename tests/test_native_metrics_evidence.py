"""Audit the identity, counts, errors and active-extreme constraints in the portable capture."""
import hashlib
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs/decisions/evidence/q04-native-metrics/observations.json"


def test_portable_capture_and_case_counts():
    evidence = json.loads(DATA.read_bytes())
    assert set(evidence["scripts"]) == {"check_metrics.py", "check_solid_metrics.py"}
    for script, expected in evidence["scripts"].items():
        blob = (ROOT / "examples/workflows" / script).read_text("utf-8-sig").rstrip().encode() + b"\n"
        if script == "check_solid_metrics.py":
            assert hashlib.sha256(blob).hexdigest() == evidence["published_order_only"][script]
            first = b"from examples.workflows import tensor_sampling"
            second = b"from examples.workflows.check_metrics import QUANTITIES, check_masks, compare, read_scalar, spectrum"
            assert blob.count(first + b"\n" + second) == 1
            blob = blob.replace(b"\n" + first + b"\n" + second, second + b"\n\n" + first)
        assert hashlib.sha256(blob).hexdigest() == expected
    assert evidence["clean_head"] == "fa1db102439ef8667906deb3935702b009cbf62c"
    shots = set()
    fields = {"principal_1", "principal_2", "principal_3", "triaxiality",
              "von_mises", "lode_parameter", "lode_angle_rad", "lode_angle_parameter"}
    unique = set()
    expected = {"check02": ("shell", 3000, 22, 8, "outer", 5, 26),
                "solid02": ("solid", 1000, 22, 8, "1", 1, 12),
                "uq02": ("shell", None, 40, 75, "mid", 1, 58),
                "ord413": ("shell", 3000, 7, 8, "outer", 5, 17),
                "bolt413": ("shell", 20, 102, 556, "mid", 1, 200368)}
    active = native_count = 0
    cases = evidence["cases"]
    assert len(cases) == 9
    for case in cases:
        batches = case["native"]
        version, = {item["version"] for item in batches}
        triax = case["metrics"]["triaxiality"]["extrema"]["max"]
        active += case["active"]
        if case["case"].startswith("shot"):
            shots.add(version)
            assert [row["row_count"] for row in batches] == [1000]*5 + [50]
            assert case["part_id"] is None and case["state"] == 16 and case["family"] == "solid"
            assert case["deleted"] == 614 and triax["id"] == 1681
            assert math.isclose(triax["value"], 3.649946541553872)
        else:
            assert version == "4.13.0.1" and case["deleted"] == 0 and len(batches) == 1
            assert (*[case[k] for k in ("family", "part_id", "state", "active", "selector", "point")],
                    triax["id"]) == expected.pop(case["case"])
        assert sum(row["row_count"] for row in batches) == case["active"]
        assert set(case["metrics"]) == fields
        for metric in case["metrics"].values():
            assert metric["undefined"] == 0 and metric["extrema"]["count"] == case["active"]
            assert 0 <= metric["max_abs_error"] <= 2e-7
            for which in ("min", "max"):
                peak = metric["extrema"][which]
                assert peak["id"] > 0 and peak["state"] == case["state"] and math.isfinite(peak["value"])
        assert len(case["scalar_jobs"]) == 10
        native_count += len(batches)
        for item in batches:
            assert item["engine_status"] == "unverified" and item["pid"] > 0
            assert 0 <= item["max_component_error"] < 2e-9
            for k in ("raw_sha256", "command_sha256", "executable_sha256", "scl_sha256"):
                assert re.fullmatch("[0-9a-f]{64}", item[k])
        for jid in [row["job_id"] for row in batches] + case["scalar_jobs"] + case["tensor_jobs"]:
            assert re.fullmatch("[0-9a-f]{32}", jid) and jid not in unique
            unique.add(jid)
    assert not expected and shots == {f"4.{n}.0.1" for n in range(10, 14)}
    assert native_count == 29 and active == 20855 and len(unique) == 147
