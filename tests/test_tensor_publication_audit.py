"""Check the independent CSV/NPZ and THOR mask audit against the original receipts."""

import hashlib
import json
from pathlib import Path

import pytest

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"
SERIES = EVIDENCE / "q03-serial-tensors"
THOR = EVIDENCE / "q03-vtti-d3plot"
AUDIT = SERIES / "publication-audit.json"
D65 = SERIES / "observations-d65.json"
D68 = THOR / "measurements-d68.json"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load():
    assert digest(AUDIT) == "57831d01acfc3a421656b86bc8623bc3b2fb0a2dc0259f5cb422b85fecd7e4d0"
    report = json.loads(AUDIT.read_bytes())
    assert report["script"] == "caea386682d1b96381b2f769ae5905c44892c1eea1400661fa5d57f308fa8965"
    assert report["d65"] == digest(D65)
    assert report["d68"] == digest(D68)
    assert report["native_executed"] is False
    return report


def check_metadata(row, args):
    meta = row["meta"]
    assert meta["quantity"] == args["quantity"] == "stress"
    assert meta["components"] == ["sxx", "syy", "szz", "sxy", "syz", "szx"]
    assert meta["units"] == args["units"] == "as_stored"
    assert meta["coordinate_system"] == "as stored"
    assert meta["backend"] == "lasso-python 2.0.4"
    assert meta["family"] == args["family"]
    assert meta["state"] == args["state"] and meta["state_index_base"] == 1
    assert meta["sampling"]["kind"] == "stored_point"
    assert row["components_compared"] == 6 * row["rows"]
    policy = meta["mask_policy"]
    assert policy["mode"] == args["mask"] and policy["deletion_status"] == "stored"
    assert policy["rows"] == row["rows"] == policy["elements"] - policy["excluded"]


def check_publications(jobs):
    original = json.loads(D65.read_bytes())["measurements"]
    assert jobs.keys() == original.keys() and len(jobs) == 25
    errors = {
        "a": (0, 0.0, 0.0),
        "h": (61200, 7.961053565144539, 0.005517767941629029),
        "p": (30300, 1.7748099517822524e-09, 0.005522670930102271),
    }
    for key, row in jobs.items():
        prior = original[key]
        case = key.removeprefix("c")[0]
        assert row["job"] == prior["job"] and row["status"] == prior["status"]
        if case in {"z", "t"}:
            assert row.keys() == {"status", "message", "job"}
            assert row["status"] == "failed" and row["message"] == prior["error"]
            continue
        args = prior["parameters"]
        assert row["status"] == "succeeded" and args["output_format"] == "both"
        assert args["native_check"] is True
        check_metadata(row, args)
        meta = row["meta"]
        for name in ("time", "sampling", "mask_policy"):
            assert meta[name] == prior[name]
        if args["family"] == "shell":
            layer = meta["sampling"]["native_layer"]
            assert layer == args["native_sampling"]
            assert meta["sampling"]["index"] == {"inner": 2, "mid": 1, "outer": 3}[layer]
        assert row["id_digest"] == prior["ordered_ids_i64le_sha256"]
        tensor = "ordered_tensor_f64le_sha256" if case == "a" else "reader_tensor_f64le_sha256"
        assert row["values_digest"] == prior[tensor]
        assert row["rows"] == prior["active"]
        assert row["batches"] == (1 if case == "a" else len(prior["batches"]))
        assert (row["different"], row["max_abs"], row["max_fraction"]) == errors[case]
        assert 0 <= row["max_fraction"] <= 1
    published = [row for row in jobs.values() if row["status"] == "succeeded"]
    assert len(published) == 18
    assert sum(row["batches"] for row in published) == 108
    assert sum(row["components_compared"] for row in published) == 551700


def check_partitions(thor):
    jobs = json.loads(D68.read_bytes())["jobs"]
    raw = json.loads((THOR / "measurements.json").read_bytes())
    assert thor["events"] == raw["erosion"]["events"]
    assert thor["deleted_ids"] == [item["id"] for item in raw["erosion"]["deleted_values"]]
    for key in ("solidS", "shellS", "aliveS", "deadS"):
        row, prior = thor[key], jobs[key]
        assert row["job"] == prior["job"] and row["rows"] == prior["matches"]["rows"]
        assert row["components_compared"] == prior["scalars"]
        check_metadata(row, prior["arguments"])
        meta = row["meta"]
        state = 31 if key in {"solidS", "shellS"} else 60
        assert meta["state"] == state and meta["time"] == raw["times"][state - 1]
        assert meta["sampling"]["index"] == prior["arguments"]["stored_point"] == 1
        if state == 60:
            assert meta["mask_policy"] == prior["mask_policy"]
        else:
            assert meta["mask_policy"]["excluded"] == 0
    assert thor["solidS"]["raw_member"] == thor["shellS"]["raw_member"]
    assert thor["aliveS"]["raw_member"] == thor["deadS"]["raw_member"] != thor["solidS"]["raw_member"]
    assert thor["union"]["rows"] == thor["aliveS"]["rows"] + thor["deadS"]["rows"] == 453094
    assert thor["union"]["ids"] == jobs["solidS"]["matches"]["ids"]
    assert thor["union"]["values"] == "818038e38a41d3f96f14c06b272e951f86a359e3ef53a334e218b448abce2ef5"


def test_tensors_and_same_state_deletion_partition():
    report = load()
    check_publications(report["jobs"])
    check_partitions(report["thor"])


@pytest.mark.parametrize("mutation", ["component_order", "layer", "tolerance", "state", "mask", "missing"])
def test_audit_rejects_changes(mutation):
    report = load()
    jobs, thor = report["jobs"], report["thor"]
    if mutation == "component_order":
        jobs["h410"]["meta"]["components"].reverse()
    elif mutation == "layer":
        jobs["a411"]["meta"]["sampling"]["index"] = 2
    elif mutation == "tolerance":
        jobs["p412"]["max_fraction"] = 1.01
    elif mutation == "state":
        thor["deadS"]["meta"]["state"] = 31
    elif mutation == "mask":
        thor["deadS"]["meta"]["mask_policy"]["mode"] = "alive"
    elif mutation == "missing":
        thor["deleted_ids"].pop()
    with pytest.raises(AssertionError):
        check_publications(jobs)
        check_partitions(thor)
