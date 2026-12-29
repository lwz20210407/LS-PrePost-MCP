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
        else:
            assert script == "check_metrics.py"
            assert hashlib.sha256(blob).hexdigest() == "344615b5a0893bc3a32dfa14cc02ea356c5f1e2af75fe830714e7dea474027bd"
            # Reconstruct the archived nine-digit comparison only for its historical script digest.
            marker = b'        require(all(meta.get(k) == data[k] for k in keys)'
            assert blob.count(marker) == blob.count(b"np.array_equal(values, original, equal_nan=True)") == 1
            legacy = (
                b'        # Scalar CSV uses nine significant digits. NPZ carries the full binary values.\n'
                b'        exported = np.array([float(format(x, ".9g")) for x in original]) '
                b'if path.suffix == ".csv" else original\n'
            )
            blob = blob.replace(marker, legacy + marker).replace(
                b"np.array_equal(values, original, equal_nan=True)", b"np.array_equal(values, exported, equal_nan=True)"
            )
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


def test_full_precision_scalars_match_each_native_spectrum_and_mask():
    path = DATA.with_name("precision.json")

    def digest(file):
        return hashlib.sha256(file.read_bytes().replace(b"\r\n", b"\n")).hexdigest()

    assert digest(path) == "940518c1a2fa0e765bc9a86323bee04856931760a5fd5d7678903ddc09b8ea11"
    current = json.loads(path.read_bytes())
    assert current["head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert current["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert current["snapshot"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    assert current["source_before_after_equal"] and current["native_executed"] is current["solver_executed"] is False
    assert current["baseline"] == digest(DATA)
    assert set(current["scripts"]) == {
        "examples/workflows/check_metrics.py", "examples/workflows/check_solid_metrics.py",
        "src/ls_prepost_mcp/domain/results/export.py",
    }
    for file, token in current["scripts"].items():
        assert digest(ROOT / file) == token
    previous = json.loads(DATA.read_bytes())["cases"]
    prior = {j for c in previous for j in c["scalar_jobs"] + c["tensor_jobs"] + [v["job_id"] for v in c["native"]]}
    jobs = set()
    rows = rounded = 0
    for case, old in zip(current["cases"], previous, strict=True):
        assert case["case"] == old["case"] and case["metrics"] == old["metrics"]
        counts = dict(alive=old["active"], deleted=old["deleted"], all=old["active"] + old["deleted"])
        expected = {(key, "alive") for key in old["metrics"]} | {("triaxiality", "all"), ("triaxiality", "deleted")}
        for check in case["checks"]:
            expected.remove((check["quantity"], check["mask"]))
            assert check["count"] == counts[check["mask"]]
            assert re.fullmatch("[0-9a-f]{32}", check["job"]) and check["job"] not in jobs | prior
            jobs.add(check["job"])
            stem = f'{old["family"]}_{check["quantity"]}_state_{old["state"]}'
            assert set(check["files"]) == {stem + ".csv", stem + ".npz"}
            assert all(re.fullmatch("[0-9a-f]{64}", v) for v in check["files"].values())
            rows += check["count"]
        assert not expected and 0 < case["rounding_differences"] <= sum(x["count"] for x in case["checks"])
        rounded += case["rounding_differences"]
    assert (len(jobs), rows, rounded) == (90, 192607, 186807)
