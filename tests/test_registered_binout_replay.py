"""Replay public NCFORC, DEFORC and SECFORC through the current compact result API."""

import hashlib
import json
import re
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
KEYS = {"ncforc": "ncmcp", "deforc": "rot", "secforc": "sec"}
REFERENCE = json.loads((EVIDENCE / "q06-profile-binout/observations.json").read_bytes())
CURRENT = EVIDENCE / "q06-registered-replay/observations.json"


def checksum(file):
    return hashlib.sha256(file.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def read():
    assert checksum(CURRENT) == "d5f6fa297443c9041fae8cdc64a7a195c7c077bd0ca20ae4ece2bea2d01f1d55"
    return json.loads(CURRENT.read_bytes())


def test_registered_binout_input_families_and_current_route_bindings():
    record = read()
    assert record["actual_git_revision"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert record["source_tree"] == "6b55cee8228233ee0e76b9e879975bb0a9be640d"
    assert record["source_count"] == 1180
    assert len(record["source_identity"]) == 19
    for path, sha256 in record["source_identity"].items():
        assert checksum(ROOT / path) == sha256, path
    assert checksum(ROOT / "src/ls_prepost_mcp/domain/results/lasso_backend.py") == (
        "5cf0ef245b3d65643b138ee8fe0a53e6553dfb0abd3bb65b608ab9fd4d6ef039"
    )
    for database, spec in REFERENCE["reference_cases"].items():
        assert record["sources"][KEYS[database]][spec["owner"]] == spec["staged_sha256"]
        assert spec["units"] == spec["time_units"] == "as_stored"
    assert len(REFERENCE["failed_attempts"]) == 8


def test_registered_channels_survive_all_five_builds_without_reusing_jobs():
    data = read()
    previous = {(r["version"], r["database"]): r for r in REFERENCE["clean_replays"]}
    assert set(previous) == set(product({f"4.{i}.0.1" for i in range(10, 15)}, KEYS))
    reports = data["replays"]
    assert len(reports) == 15
    assert {(r["version"], r["database"]) for r in reports} == set(previous)
    assert sum(row["samples"] for row in reports) == 129955
    assert len({row["engine_sha256"] for row in reports}) == 15
    ids = {i for row in previous.values() for i in [row["job_id"], *row["reader_jobs"].values()]}
    assert len(ids) == 35
    for row in reports:
        assert row["profile"] == "compact" and row["status"] == "succeeded"
        assert row["csv_directory"] == row["marker"] == "job"
        assert row["returncode"] == 0 and row["graphics"] is False and not row["diagnostics"]
        assert row["commit"] == data["actual_git_revision"] and row["source_tree"] == data["source_tree"]
        earlier = previous[row["version"], row["database"]]
        for key in ("reader_csv", "samples_sha256", "registry_sha256", "staged_sha256", "max_abs_error",
                    "max_time_error", "marker_sha256", "executable_sha256", "config_sha256", "samples", "series"):
            assert row[key] == earlier[key], key
        assert row["samples"] == REFERENCE["reference_cases"][row["database"]]["samples"]
        assert (row["max_abs_error"] > 0) == (row["max_time_error"] > 0) == (row["database"] == "secforc")
        for value in [row["prepared_job_id"], row["job_id"], *row["reader_jobs"].values()]:
            assert value not in ids and re.fullmatch("[0-9a-f]{32}", value)
            ids.add(value)
    assert len(ids) == 85
