"""D73 incorrectly attached records to the previous time. Verify the same inputs on D75."""
import hashlib
import json
import re
import subprocess

import pytest

from tests.energy_reader_evidence import (
    AFTER,
    CURRENT,
    MODULE,
    NUMERIC_MODULES,
    ROOT,
    TIME_SHA,
    verify_d75,
    verify_d77,
)

EVIDENCE = ROOT / "docs/decisions/evidence/q12-review-round5"
STAMPS = {
    "time": ("636b8838660eb715f7543ee21138a53a039dd5aea2c19b308b269927a134e6b0",
             "416d6bb2c8dfa7a4f4552e1da8fd7b3e32d37c5429c06c0660e91c87d0f10c51"),
    "boundary": ("18b9811d2860b2237cbbf995fed799fbb029756dbe12c30b1603f998231ab9e7",
                 "38475e55a2845525b5a167e3fc065b6891b83be3a2a7ed0438abaa8603e285d1"),
    "host": ("e6170eb91d06bda5c2df93cfbc75c385664d3a30f4703c92c0c190a08adba68c",
             "4b998285661495f16d633b7602bc12e10698a24a93e6759b89fc3febad115054"),
}


def load(group, index):
    label = ("d73", "d75")[index]
    raw = (EVIDENCE / f"{group}-{label}.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == STAMPS[group][index]
    proof = json.loads(raw)
    assert proof["native_executed"] is proof["solver_executed"] is False
    assert proof["source"]["changed"] == []
    return proof


def test_same_host_modules_except_for_ascii_reader_and_distinct_receipts():
    jobs, receipts, seen = set(), set(), set()
    for group, calls in (("time", 108), ("boundary", 114), ("host", 56)):
        old, new = load(group, 0), load(group, 1)
        assert old["cases"].keys() == new["cases"].keys()
        assert old["source"]["head"] == AFTER and old["source"]["modules"][MODULE] == CURRENT
        verify_d75(new["source"])
        assert new["source"]["modules"] == old["source"]["modules"] | {MODULE: TIME_SHA}
        for path, expected in new["source"]["modules"].items():
            if path not in seen:
                content = subprocess.check_output(["git", "show", new["source"]["head"] + ":" + path], cwd=ROOT)
                assert hashlib.sha256(content.replace(b"\r\n", b"\n")).hexdigest() == expected
                seen.add(path)
        for proof in (old, new):
            assert proof["calls"] == calls
            for case in proof["cases"].values():
                if group == "host":
                    profiles = [{p: case[p] for p in ("full", "compact")}]
                else:
                    assert set(case["modes"]) == {"auto", "explicit", "extract"}
                    profiles = [mode["profiles"] for mode in case["modes"].values()]
                for pair in profiles:
                    assert set(pair) == {"full", "compact"}
                    for item in pair.values():
                        assert re.fullmatch("[0-9a-f]{32}", item["job"])
                        assert re.fullmatch("[0-9a-f]{64}", item["receipt_sha256"])
                        jobs.add(item["job"])
                        receipts.add(item["receipt_sha256"])
    assert len(jobs) == len(receipts) == 556


def check_records(old, new):
    for name, earlier in old.items():
        recent = new[name]
        assert earlier.keys() == recent.keys()
        assert earlier["header"] == recent["header"] and earlier["inputs"] == recent["inputs"]
        broken = name.startswith("bad")
        if broken:
            assert earlier["values"] == [[10, 0, 3], [20, 0, 4]] and earlier["samples"] == 2
            assert recent["samples"] == 0 and recent["values"] is recent["values_sha256"] is None
        else:
            if name.startswith("ok"):
                assert sorted(recent["values"]) == [[10, 0, 3], [10, 1, 5], [20, 0, 4], [20, 1, 4]]
            else:
                assert recent["samples"] == {"bolt": 7007, "crimp": 2882, "plate": 3}[name]
            assert {k for k in earlier if earlier[k] != recent[k]} == {"modes"}
        for mode, a in earlier["modes"].items():
            b = recent["modes"][mode]
            assert a["status"] == "succeeded" and a["error"] is None
            if broken:
                assert "Malformed MATSUM time record: expected '='" in b["error"]
                assert b["status"] == ("partial" if mode == "auto" else "failed")
                expected = {"energy_balance.csv": a["tables"]["energy_balance.csv"]} if mode == "auto" else {}
                assert b["tables"] == expected
            else:
                assert a.keys() == b.keys() and {k for k in a if a[k] != b[k]} == {"profiles"}


def test_time_records_never_publish_obsolete_part_values():
    old, new = (load("time", i)["cases"] for i in range(2))
    assert len(old) == len(new) == 18 and sum(k.startswith("bad") for k in new) == 12
    check_records(old, new)


@pytest.mark.parametrize("change", ["sample", "part_table", "previous_time", "partial", "different_source"])
def test_unreliable_time_repairs_rejected(change):
    old, new = (load("time", i)["cases"] for i in range(2))
    row = new["bad00"]
    if change == "sample":
        row["samples"] = 1
    elif change == "part_table":
        row["modes"]["auto"]["tables"]["part_energy.csv"] = "stale"
    elif change == "previous_time":
        row["values"] = old["bad00"]["values"]
    elif change == "partial":
        row["modes"]["auto"]["status"] = "succeeded"
    else:
        row["inputs"]["matsum"] = new["bad01"]["inputs"]["matsum"]
    with pytest.raises(AssertionError):
        check_records(old, new)


def test_same_part_header_controls_and_round_five_host_observations():
    old, new = (load("boundary", i)["cases"] for i in range(2))
    assert len(old) == len(new) == 19
    for key, earlier in old.items():
        for mode in earlier["modes"]:
            for data in (old, new):
                del data[key]["modes"][mode]["profiles"]
    assert old == new
    old, new = (load("host", i)["cases"] for i in range(2))
    assert len(old) == len(new) == 28
    synthetic = {
        "alias", "backward", "bad-auto", "bolt-bad-auto", "bolt-shifted", "crimp-envelope",
        "disjoint", "duplicate", "eroded-components", "eroded-conflict", "eroded-missing",
        "independent", "mixed-checks", "plate-envelope", "reverse-global",
    }
    assert {k for k in old if old[k]["files"] != new[k]["files"]} == synthetic
    for data in (old, new):
        for key, case in data.items():
            del case["full"], case["compact"]
            # Job-local absolute paths and timestamps in the synthetic summaries differ.
            if key in synthetic:
                assert re.fullmatch("[0-9a-f]{64}", case["files"]["summary.json"])
                del case["files"]["summary.json"]
    assert old == new


def test_d77_replays_all_278_calls_without_changing_original_measurements():
    expected = {
        "host": "e791b4383934ecac7f7e6e2c29da6a89a9ea4b2ead1f3e6676a5bc1db8c553cf",
        "time": "bfe6a8f634739ec0c4583005e19eb37d74d9dbd8c56dfb6ba5d8d7393bffce43",
        "boundary": "bb4b63fd368c2ba97497f89f03d99632a1ea67a25e073304d9703554e7d2b21a",
    }
    updates = {"src/ls_prepost_mcp/" + path: stamp for path, stamp in NUMERIC_MODULES.items()}
    jobs, receipts = set(), set()
    for group, calls in (("host", 56), ("time", 108), ("boundary", 114)):
        old = load(group, 1)
        raw = (EVIDENCE / f"{group}-d77.json").read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == expected[group]
        fresh = json.loads(raw)
        verify_d77(fresh["source"])
        assert fresh["native_executed"] is fresh["solver_executed"] is False
        assert fresh["calls"] == calls and fresh["source"]["changed"] == []
        assert fresh["source"]["modules"] == old["source"]["modules"] | updates
        assert fresh["cases"].keys() == old["cases"].keys()
        for study in (old, fresh):
            for row in study["cases"].values():
                if group == "host":
                    pairs = [{key: row.pop(key) for key in ("full", "compact")}]
                else:
                    pairs = [mode.pop("profiles") for mode in row["modes"].values()]
                for pair in pairs:
                    assert set(pair) == {"full", "compact"}
                    for run in pair.values():
                        assert re.fullmatch("[0-9a-f]{32}", run["job"])
                        assert re.fullmatch("[0-9a-f]{64}", run["receipt_sha256"])
                        jobs.add(run["job"])
                        receipts.add(run["receipt_sha256"])
        if group == "host":
            earlier = load(group, 0)["cases"]
            synthetic = {k for k in earlier if earlier[k]["files"] != old["cases"][k]["files"]}
            assert len(synthetic) == 15
            for key in synthetic:
                a, b = (r["cases"][key]["files"].pop("summary.json") for r in (old, fresh))
                assert a != b and re.fullmatch("[0-9a-f]{64}", b)
        assert fresh["cases"] == old["cases"]
    assert len(jobs) == len(receipts) == 556
