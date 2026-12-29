"""Verify both MCP profiles on the same 19 inputs used for the D72 MATSUM boundary failures."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence/q12-review-round5"


def read(name, checksum):
    raw = (EVIDENCE / name).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == checksum
    return json.loads(raw)


EARLIER = read("boundary-d72.json", "f29cc3e8403271aa72aa57e66e6743a3928cfb0c9e30dbacd898e6e78e62da73")
CURRENT = read("boundary-d73.json", "18b9811d2860b2237cbbf995fed799fbb029756dbe12c30b1603f998231ab9e7")


def test_repeat_both_interfaces_after_only_the_reader_changed():
    old, new = EARLIER["source"], CURRENT["source"]
    assert CURRENT["native_executed"] is CURRENT["solver_executed"] is False
    assert new["head"] == "ba182e30b012c56ef535c30b470acdff5d34b6f4" and not new["changed"]
    assert new["tree"] == "8de3022db51e3a2f284f25aa7a69631fb86cc5f7"
    assert new["snapshot"] == "ca2a1cb4751a29c6a445f87741d628ccd6113d9221e9f440872cb59fdddec40a"
    assert new["modules"].keys() == old["modules"].keys()
    changed = [k for k in new["modules"] if old["modules"][k] != new["modules"][k]]
    assert changed == ["src/ls_prepost_mcp/domain/results/energy_readers.py"]
    diff = subprocess.check_output(
        ["git", "diff", "--name-only", old["head"], new["head"], "--", "src"], cwd=ROOT
    )
    assert diff.decode().splitlines() == changed
    for name, expected in new["modules"].items():
        data = subprocess.check_output(["git", "show", new["head"] + ":" + name], cwd=ROOT)
        assert hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest() == expected
    ids, receipts = set(), set()
    for proof in (EARLIER, CURRENT):
        assert proof["calls"] == 114 and len(proof["cases"]) == 19
        for case in proof["cases"].values():
            assert set(case["modes"]) == {"auto", "explicit", "extract"}
            for mode in case["modes"].values():
                assert set(mode["profiles"]) == {"full", "compact"}
                for profile in mode["profiles"].values():
                    assert re.fullmatch("[0-9a-f]{32}", profile["job"])
                    assert re.fullmatch("[0-9a-f]{64}", profile["receipt_sha256"])
                    ids.add(profile["job"])
                    receipts.add(profile["receipt_sha256"])
    assert len(ids) == len(receipts) == 228


def test_damaged_headers_fail_without_corrupt_rows_and_all_legal_tables_match():
    assert CURRENT["cases"].keys() == EARLIER["cases"].keys()
    damaged = {key for key in CURRENT["cases"] if key.startswith("bad")}
    assert len(damaged) == 12
    prior_errors = 0
    for key, new in CURRENT["cases"].items():
        old = EARLIER["cases"][key]
        assert new["inputs"] == old["inputs"] and new["header"] == old["header"]
        if key in damaged:
            prior_errors += old["values"] == [[10, 0., 99.], [30, 0., 4.]]
            assert new["samples"] == 0 and new["values"] is new["values_sha256"] is None
            for name, mode in new["modes"].items():
                assert "Malformed MATSUM part identifier" in mode["error"]
                if name == "auto":
                    assert mode["status"] == "partial" and set(mode["tables"]) == {"energy_balance.csv"}
                    assert mode["tables"]["energy_balance.csv"] == old["modes"]["auto"]["tables"]["energy_balance.csv"]
                else:
                    assert mode["status"] == "failed" and mode["tables"] == {}
        else:
            assert all(new[k] == old[k] for k in new.keys() - {"modes"})
            for name, mode in new["modes"].items():
                assert mode["status"] == "succeeded"
                prior = old["modes"][name]
                assert mode.keys() == prior.keys() and all(mode[k] == prior[k] for k in mode if k != "profiles")
    assert prior_errors == 8
    assert sum(CURRENT["cases"][key]["samples"] for key in ("bolt", "plate", "crimp")) == 9892
