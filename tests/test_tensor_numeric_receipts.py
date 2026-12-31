"""Replay identity for the D80 numeric guard, without reclassifying older native jobs."""

import hashlib
import json
import math
import struct
import subprocess
from pathlib import Path

from tests.fringe_archive_evidence import assert_current_sampling

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
SERIES = EVIDENCE / "q03-serial-tensors"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def encoded_digest(value):
    text = json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False)
    return hashlib.sha256((text + "\n").encode()).hexdigest()


def report():
    path = SERIES / "numeric-d80.json"
    assert digest(path) == "dbcdc1239a48bf93f9d07f5901649b6e1226f6cb45a7fa73ff770e65f1fbf106"
    data = json.loads(path.read_bytes())
    assert data["native_executed"] is False
    assert data["audit"] == "70d53d0dfed6e658faf1863ea5741beb828427d88e32d7084d9e826f173ab5c9"
    return data


def test_frozen_numeric_reader_matches_the_source_and_the_replay():
    data = report()
    source = data["capture"]
    assert source["head"] == "3b497c6068c2c70b976ac9592892546dedab384b"
    assert source["tree"] == "b24aa2a8a5b1b4373bc6ec1ecfc644e084ff6417"
    assert source["snapshot"] == "3e04c8da4e7e6fe5f10268387ee2007a600004e847fa8d65664a8868dc4dacf1" and source["count"] == 1407
    module = "src/ls_prepost_mcp/fringe_sampling.py"
    assert_current_sampling(ROOT / module, data["before"])
    blob = subprocess.check_output(["git", "show", source["head"] + ":" + module], cwd=ROOT)
    assert hashlib.sha256(blob).hexdigest() == data["after"] == digest(ROOT / module)


def test_every_native_child_preserves_time_identity_and_tensor_bytes():
    data = report()
    prior = SERIES / "observations-d65.json"
    assert data["observations"] == digest(prior)
    original = json.loads(prior.read_bytes())["measurements"]
    assert original.keys() == data["rows"].keys() and len(original) == 25
    jobs = set()
    for name, observation in original.items():
        row = data["rows"][name]
        assert row["status"] == observation["status"]
        native_time, = struct.unpack("<f", struct.pack("<f", observation["time"]))
        delta = abs(native_time - observation["time"])
        assert math.isclose(native_time, observation["time"], rel_tol=2e-7, abs_tol=0)
        assert delta == row["max_time_difference"]
        batches = []
        for item in observation.get("batches", [observation]):
            child = item["job"] if "batches" in observation else observation["native_job"]
            assert child not in jobs
            jobs.add(child)
            raw = item["native_csv_sha256"]
            batches.append(dict(
                job=child, rows=item.get("rows", observation["active"]), ids=item["ordered_ids_i64le_sha256"],
                values=item["ordered_tensor_f64le_sha256"], max_time_difference=delta, raw_sha256=raw,
                normalized_sha256=item.get("normalized_csv_sha256", raw),
            ))
        assert row["rows"] == sum(r["rows"] for r in batches) and row["children"] == len(batches)
        assert encoded_digest(batches) == row["sha256"]
    assert len(jobs) == 115
    for status, count, total in (("succeeded", 108, 91950), ("failed", 7, 6008)):
        selected = [r for r in data["rows"].values() if r["status"] == status]
        assert sum(r["children"] for r in selected) == count
        assert sum(r["rows"] for r in selected) == total


def test_replayed_shell_layer_tables_keep_the_ambiguous_cases():
    layers = report()["layers"]
    assert layers["audit"] == "0ccd1d141214a98802a419c0dd74a0df2998904c86b3ebb6ef652ba50b219505"
    path = EVIDENCE / "q02-auto-point/host-d68.json"
    assert digest(path) == layers["d68"]
    actual = [r for r in json.loads(path.read_bytes())["records"] if r["tensor"] is not None]
    checked = sorted([r["tensor"], r["host"], r["rows"], r["sha256"], r["point"] is None] for r in actual)
    assert encoded_digest(checked) == layers["digest"]
    assert layers["jobs"] == len(actual) == 42
    assert layers["rows"] == sum(r["rows"] for r in actual) == 2346
    assert layers["ambiguous"] == sum(r["point"] is None for r in actual) == 6
