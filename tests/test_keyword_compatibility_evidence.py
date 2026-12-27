"""Immutable pre-registration observations, including the failed transformed saves."""

import hashlib
import json
import re
from pathlib import Path

from examples.workflows import keyword_compatibility as client
from examples.workflows.engineering_request import ROOT

CLIENT = Path(client.__file__)
SUMMARY = CLIENT.parents[2] / "docs/decisions/evidence/i03-414-baseline/observations.json"
CASES = ROOT / "docs/decisions/evidence/a08-part-sets/models.json"


def normalized_hash(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_flat_receipts_bind_the_source_client_model_and_both_transports():
    assert normalized_hash(SUMMARY) == "bb04e9c80f4b77a42d12ffbfd03259cc9fac3b3ca14aa4725b7db860ac04f0b1"
    d = json.loads(SUMMARY.read_bytes())
    src = d["source"]
    assert src["actual_git_head"] == "c2c26ff3e1dbb299c0ad536a7e4790727daa1249"
    assert src["working_tree_dirty"] is False
    assert src["client_sha256"] == normalized_hash(CLIENT)
    (model,) = [r for r in json.loads(CASES.read_bytes())["cases"] if r["case"] == "spotweld-iii"]
    measured = d["installation"]
    assert measured["model_sha256"] == model["sha256"]
    assert measured["transport"] == "stdio" and measured["session_requested"] is False
    assert measured["batch_allowed"] and measured["file_resource_verified"]
    caps = measured["runtime"]
    assert caps["version_source"] == "file_version_resource"
    assert caps["version"] == "4.14"
    assert caps["fixed_file_version"] == caps["file_version"] == caps["product_version"] == "4.14.0.1"
    assert caps["policy"] == "best_effort" and caps["runtime_verified"] is False
    ref = measured["reference"]
    assert ref["counts"] == {"nodes": 70, "elements": 48, "states": 1} and ref["part_ids"] == [1, 2]
    assert set(d["flat"]) == {"full", "compact"}
    for entry in d["flat"].values():
        jobs = entry["jobs"]
        assert [r["operation"] for r in jobs] == [
            "list_nodes",
            "export_keyword",
            "inspect_model",
            "list_nodes",
        ]
        assert all(r["launch"] == "c= -nographics" and r["build"] == "4.14" for r in jobs)
        assert [r["input_sha256"] for r in jobs] == [model["sha256"]] * 2 + [entry["exported_sha256"]] * 2
        assert jobs[0]["max_abs_coordinate_delta"] == jobs[-1]["max_abs_coordinate_delta"] == 0
        for job in jobs[1:3]:
            assert job["embedded_python"] == "3.10.9"
            assert job["counts"] == ref["counts"] and job["part_ids"] == ref["part_ids"]


def test_tree_receipts_preserve_failed_checkpoints_and_the_duplicate_control():
    d = json.loads(SUMMARY.read_bytes())
    tests = d["tree"]["cases"]
    assert d["tree"]["pytest_exit"] == 1 and len(tests) == 9
    assert {k for k, v in tests.items() if v["status"] == "passed"} == {"owned-ordinary", "duplicate-section"}
    assert {k for k, v in tests.items() if v["status"] == "failed"} == {
        "coordinates",
        "connectivity",
        "free",
        "fixed",
        "owned-transform",
        "stdio-full",
        "stdio-compact",
    }
    jobs = [job for row in d["flat"].values() for job in row["jobs"]]
    for name, test in tests.items():
        jobs.extend([test["save_model"], *test["native"]])
        if name == "owned-ordinary":
            assert test["save_model"]["status"] == "succeeded"
            assert all(row["status"] == "succeeded" for row in test["native"])
            assert [
                row["max_abs_coordinate_delta"] for row in test["native"] if row["action"] == "list_nodes"
            ] == [0, 0]
            continue
        assert test["save_model"]["status"] == "failed"
        (failed,) = [row for row in test["native"] if row["status"] == "failed"]
        assert failed["phase"] == "before_save" and failed["action"] == "inspect_model"
        assert failed["error"] == "SystemError"
        if name == "duplicate-section":
            assert "Duplicate keyword: SECTION" in test["save_model"]["error"]
        else:
            assert "get_data> returned NULL" in test["save_model"]["error"]
    scl, inspected, coords, rejected = tests["owned-transform"]["native"]
    assert scl["action"] == "public_include_reference"
    assert scl["nodes"] == inspected["counts"]["nodes"] == coords["nodes"] == 8
    assert inspected["part_ids"] == [301, 601] and inspected["counts"]["elements"] == 2
    assert 0 < coords["max_abs_coordinate_delta"] <= 1e-6
    assert rejected["status"] == "failed"
    # 8 flat + 16 tree native jobs. Nine save wrappers did not launch additional processes.
    assert len(jobs) == len({job["job_id"] for job in jobs}) == 33
    assert all(re.fullmatch("[0-9a-f]{32}", job["job_id"]) for job in jobs)
    assert all(re.fullmatch("[0-9a-f]{64}", job["manifest_sha256"]) for job in jobs)
