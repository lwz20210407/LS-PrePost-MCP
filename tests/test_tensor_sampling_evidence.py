"""Recompute the scope of native selector matches from the recorded per-point counts."""
import hashlib
import json
from itertools import product
from pathlib import Path

import pytest

from examples.workflows.tensor_sampling import resolve

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs/decisions/evidence/q03-tensor-sampling/observations.json"


def test_native_selector_observations_and_rejections():
    capture = json.loads(DATA.read_bytes())
    script = ROOT / "examples/workflows/tensor_sampling.py"
    raw = script.read_bytes().replace(b"\r\n", b"\n").rstrip() + b"\n"
    assert hashlib.sha256(raw).hexdigest() == capture["external_workflow_sha256_normalized"]
    matrix = {(p["case"], p["profile"]): p for p in capture["probes"]}
    versions = ("4.10", "4.11", "4.12", "4.13")
    assert len(capture["probes"]) == len(matrix) == 15
    assert set(matrix) == set(product(("s3", "s5", "so8"), versions)) | {
        ("s5-numbers", "4.13"), ("h20", "4.13"), ("zero", "4.13")}
    expected = {"s3": {"mid": 1, "inner": 2, "outer": 3},
                "s5": {"mid": 1, "inner": 2, "outer": 5},
                "so8": {"1": 1}, "s5-numbers": {str(i): i for i in range(1, 6)}}
    jobs = set()
    native = exported = entity_rows = 0
    for (case, _), request in matrix.items():
        points = list(range(1, request["stored_points"] + 1))
        ids = request["selected_user_ids"]
        assert 0 < len(ids) == len(set(ids)) <= request["active"]
        assert [r["point"] for r in request["reader"]] == points
        for item in request["reader"]:
            assert item["job_id"] not in jobs
            jobs.add(item["job_id"])
            assert item["sha256"].keys() == {"stress.csv", "stress.npz"}
            exported += 1
        for item in request["native"]:
            assert item["job_id"] not in jobs
            jobs.add(item["job_id"])
            native += 1
            assert item["sha256"]["native.csv"] == item["sha256"]["results.csv"]
            counts = item["mismatched_entities"]
            assert item["matches"] == [i for i, n in zip(points, counts, strict=True) if n == 0]
            assert all(0 <= n <= len(ids) for n in counts)
            if case in expected:
                point, = item["matches"]
                assert item["max_absolute_error"][point-1] == 0
                entity_rows += len(ids)
        if case in expected:
            assert request["status"] == "matched"
            assert resolve(request["native"]) == request["mapping"] == expected[case]
        else:
            assert request["status"] == "rejected" and request["mapping"] is None
            assert request["native"][0]["matches"] == (points if case == "zero" else [])
            with pytest.raises(ValueError, match="expected exactly one"):
                resolve(request["native"])
    assert (native, exported, entity_rows) == (35, 94, 1068)
    assert capture["summary"]["compared_components_on_matching_rows"] == entity_rows * 6
    pair = capture["counterexample"]
    assert pair["syz"][0] < 0 < pair["syz"][1]
    assert pair["von_mises"][0] == pytest.approx(pair["von_mises"][1], rel=2e-5)
