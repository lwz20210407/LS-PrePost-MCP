"""Q05 D65 host calls against the exact native files previously measured in D56."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

from tests.history_columns_evidence import PRIOR, check_history_source
from tests.nonfield_reader_evidence import BINOUT, assert_binout_source
from tests.results_help_evidence import check_entry_source

ROOT = Path(__file__).resolve().parents[1]
READER = "src/ls_prepost_mcp/domain/results/lasso_backend.py"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def check_host(folder, checksum):
    report = folder / "host-d65.json"
    assert digest(report) == checksum
    data = json.loads(report.read_bytes())
    prior = folder / "observations-d56.json"
    assert data["previous_sha256_lf"] == digest(prior)
    old = json.loads(prior.read_bytes())
    assert data["task"] == "Q05" and data["native_executed"] is data["solver_executed"] is False
    source = data["source"]
    assert source["head"] == "bbd99685d45173795822b1aff599f5c12858c045" and source["candidate"] is False
    assert source["tree"] == "831c8de3da4a678325062935efb799940c51b032"
    assert source["snapshot"] == "aa815b9b3e6ef36ed2d0fc44779fd6686488d71b2b8cace1011f255a2a97de48"
    for key in ("plan_sha256", "reviewer_sha256"):
        assert re.fullmatch("[0-9a-f]{64}", data[key])
    pins = source["pins"]
    assert pins.keys() == old["source_identity"].keys()
    assert {k for k in pins if pins[k] != old["source_identity"][k]} == {READER, "src/ls_prepost_mcp/server.py"}
    for path, expected in pins.items():
        if path in PRIOR:
            check_history_source(path, expected)
        elif path == BINOUT:
            assert_binout_source(ROOT / path, expected)
        else:
            check_entry_source(ROOT / path, expected)
    # Preserve the native reader identity. Only the field section may differ in this revision.
    historical = subprocess.check_output(["git", "show", "9d77ff8f0070e80a7162c399969cc46dbb07ad93:" + READER], cwd=ROOT)
    assert hashlib.sha256(historical).hexdigest() == old["source_identity"][READER]
    current = (ROOT / READER).read_bytes().replace(b"\r\n", b"\n")
    assert current.split(b"def field_mask(")[0] == historical.split(b"def field(")[0]
    assert current.split(b"def binout_curves(")[1] == historical.split(b"def binout_curves(")[1]
    d3 = folder.name == "q05-d3plot-histories"
    host_ids, archived, negative = set(), set(), set()
    total = 0
    assert len(data["groups"]) == len(old["runs"]) == 5
    for number, run in enumerate(old["runs"], 10):
        key = ("d4" if d3 else "m4") + str(number)
        group = data["groups"][key]
        assert group["profile"] == run["profile"]
        for row, reference in zip(group["cases"], run["requests"], strict=True):
            assert re.fullmatch("[0-9a-f]{32}", row["host"]) and row["host"] not in host_ids
            host_ids.add(row["host"])
            archived.update([reference["history_job"], row["reference"]])
            assert row["reference"] == (reference["native_job"] if d3 else reference["native_jobs"][0])
            assert row["native_csv"] == (reference["scl_csv_sha256"] if d3 else reference["native_csv_sha256"][0])
            assert row["samples"] == (reference["compared"] if d3 else reference["samples"])
            total += row["samples"]
            for name in ("max_time_error", "max_abs_error"):
                assert row[name] == reference[name]
            if d3 and reference["case"] == "shell3":
                assert row["mismatches"] == reference["mismatches"] == 12
                assert reference["status"] == "failed" and reference["history_csv_sha256"] == []
                assert len(row["curve_csv"]) == 2
                negative.add(tuple(row["curve_csv"]))
            else:
                assert row["mismatches"] == 0 and row["curve_csv"] == reference["history_csv_sha256"]
    assert host_ids.isdisjoint(archived)
    assert len(negative) == (1 if d3 else 0)
    assert len(host_ids) == (30 if d3 else 28)
    assert total == (600 if d3 else 41656)
    return pins[READER]
