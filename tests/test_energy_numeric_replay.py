"""Replay the D76 false zero verdicts against D77 for both MCP profiles."""

import hashlib
import json
import re
import subprocess

import pytest

from tests.energy_reader_evidence import ROOT

FOLDER = ROOT / "docs/decisions/evidence/q12-review-round5"


def read(name, sha):
    raw = (FOLDER / name).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == sha
    return json.loads(raw)


OLD = read("numeric-d76.json", "40dd2a3b0d3a8a18bbb4f5d5f503fcc8b6bb052bcba6a89be4309ec9fa6e9b92")
NEW = read("numeric-d77.json", "f58179c513cdf2649ba6789720a8aa5d6147a7a490f932c55ea8967e8821b02c")


def test_both_profiles_replay_identical_input_bytes_with_only_two_source_changes():
    assert OLD["source"] == {
        "head": "1eaed4d067d96b1bd1e193b4f7d521990288713e",
        "tree": "51f8c56cac6be8cbe7407841b4ee5c80a1d28a68",
        "snapshot": "2acd5571d228cffa8b8bce3c259ede891498a4d8141f9e54e7be4fdfc5b5c61e",
        "count": 1388,
    }
    assert NEW["source"] == {
        "head": "9b0884447e32078a2b9ca6ec9fec9773be445b4c",
        "tree": "2c72f8fce4ffe1ffd3d09eeeb0846fe4b4f62fc1",
        "snapshot": "425934716f2424db0031de24dab1e3cb6ba0719822e832cf8f3baf611fa3a3bc",
        "count": 1390,
    }
    changed = subprocess.check_output(
        ["git", "diff", "--name-only", OLD["source"]["head"], NEW["source"]["head"], "--", "src"], cwd=ROOT
    )
    assert changed.decode().splitlines() == [
        "src/ls_prepost_mcp/domain/results/energy.py", "src/ls_prepost_mcp/domain/results/energy_readers.py",
    ]
    jobs, receipts = set(), set()
    for study in (OLD, NEW):
        assert study["native_executed"] is study["solver_executed"] is False
        assert study["calls"] == 104 and len(study["cases"]) == 28
        assert study["driver_sha256"] == "b57e310b51e9935b78601c2cb9cdee63563d82fd1bab36f86867d94f53b4c97b"
        for key, row in study["cases"].items():
            assert row["inputs"] == OLD["cases"][key]["inputs"] and row["token"] == OLD["cases"][key]["token"]
            assert set(row["modes"]) == ({"auto", "explicit", "extract"} if key[0] == "m" else {"check"})
            for result in row["modes"].values():
                assert set(result["profiles"]) == {"full", "compact"}
                for profile in result["profiles"].values():
                    assert re.fullmatch("[0-9a-f]{32}", profile["job"])
                    assert re.fullmatch("[0-9a-f]{64}", profile["receipt_sha256"])
                    jobs.add(profile["job"])
                    receipts.add(profile["receipt_sha256"])
    assert len(jobs) == len(receipts) == 208


def refused(row, message):
    assert row["status"] == "failed" and message in row["error"]
    assert row["tables"] == {} and row["passed"] is row["verdict"] is None


@pytest.mark.parametrize("key", ["g00", "g02", "g03", "g04", "ratio-kinetic", "ratio-hourglass",
                                 "ratio-sliding", "ratio-residual"])
def test_nonzero_loss_previously_passed_zero_limit_now_refused(key):
    old, new = (data["cases"][key]["modes"]["check"] for data in (OLD, NEW))
    assert old["status"] == "succeeded" and old["passed"] is True and old["verdict"] == "passed"
    check, = [item for item in old["checks"].values() if item["limit"] is not None]
    assert check == {"status": "passed", "passed": True, "limit": 0., "maximum": 0.}
    if key.startswith("g"):
        assert float(old["tables"]["energy_balance.csv"]["hourglass"]) == 0.
    refused(new, "numeric token" if key.startswith("g") else "ratio underflows")


@pytest.mark.parametrize("index", range(6))
def test_reject_nonstandard_numbers_and_never_publish_a_broken_part_column(index):
    if index in (1, 5):
        before = OLD["cases"][f"g{index:02}"]["modes"]["check"]
        value = float(before["tables"]["energy_balance.csv"]["hourglass"])
        assert before["status"] == "succeeded" and value == (10 if index == 1 else 1e-9)
        refused(NEW["cases"][f"g{index:02}"]["modes"]["check"], "numeric token")
    key = f"m{index:02}"
    old, new = (data["cases"][key]["modes"] for data in (OLD, NEW))
    if index in (4, 5):
        assert all(item["status"] == "succeeded" for item in old.values())
    for name in ("explicit", "extract"):
        refused(new[name], "numeric token")
    auto = new["auto"]
    assert auto["status"] == "partial" and "numeric token" in auto["error"]
    assert auto["passed"] is None and set(auto["tables"]) == {"energy_balance.csv"}
    assert auto["tables"]["energy_balance.csv"] == old["auto"]["tables"]["energy_balance.csv"]


@pytest.mark.parametrize("index,value", [(6, 0.), (7, 0.), (8, 0.), (9, 5e-324), (10, .005), (11, 1.)])
def test_actual_zero_and_finite_subnormal_values_still_reported(index, value):
    for prefix in ("g", "m"):
        key = f"{prefix}{index:02}"
        old, new = (data["cases"][key]["modes"] for data in (OLD, NEW))
        for mode, row in new.items():
            assert row["status"] == "succeeded" and row["error"] is None
            assert {k for k in row if row[k] != old[mode][k]} == {"profiles"}
            table = {"check": "energy_balance.csv", "extract": "database.csv"}.get(mode, "part_energy.csv")
            assert float(row["tables"][table]["hourglass"]) == value
            if prefix == "g":
                assert row["passed"] is (value == 0.)
                assert row["checks"]["hourglass_energy"]["maximum"] == value
