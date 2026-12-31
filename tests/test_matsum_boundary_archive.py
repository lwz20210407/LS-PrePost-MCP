"""Historical Q06 and Q12 damage at a MATSUM part boundary. No current result is inferred."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence/q12-review-round5"
PATH = EVIDENCE / "boundary-d72.json"
DATA = json.loads(PATH.read_bytes())
CASES = DATA["cases"]
ARCHIVE = EVIDENCE / "host-d72.json"
PRIOR = json.loads(ARCHIVE.read_bytes())


def digest(raw):
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


def test_boundary_jobs_are_frozen_at_the_fifth_review_replay():
    assert digest(PATH.read_bytes()) == "f29cc3e8403271aa72aa57e66e6743a3928cfb0c9e30dbacd898e6e78e62da73"
    assert digest(ARCHIVE.read_bytes()) == "d53d53d249baca6df408978587b36b4a78dbf134049e803a4d63240dfd6b1fdc"
    assert DATA["native_executed"] is DATA["solver_executed"] is False
    source = DATA["source"]
    assert {k: v for k, v in source.items() if k != "modules"} == {
        k: v for k, v in PRIOR["source"].items() if k != "modules"
    }
    assert source["head"] == "2d5d432e0bab94fb94d7b771a25aef5d08738874"
    assert source["modules"].items() >= PRIOR["source"]["modules"].items()
    assert source["modules"].keys() - PRIOR["source"]["modules"].keys() == {
        "src/ls_prepost_mcp/domain/results/ascii_matsum.py", "src/ls_prepost_mcp/results_target_tools.py",
    }
    for name, expected in source["modules"].items():
        assert digest(subprocess.check_output(["git", "show", source["head"] + ":" + name], cwd=ROOT)) == expected
    assert len(CASES) == 19
    jobs = []
    for case in CASES.values():
        assert set(case["modes"]) == {"explicit", "auto", "extract"}
        for mode in case["modes"].values():
            assert set(mode["profiles"]) == {"full", "compact"}
            jobs.extend(mode["profiles"].values())
    assert len(jobs) == DATA["calls"] == len({r["job"] for r in jobs}) == 114
    assert len({r["receipt_sha256"] for r in jobs}) == len(jobs)
    assert all(re.fullmatch("[a-f0-9]{32}", v["job"]) and re.fullmatch("[a-f0-9]{64}", v["receipt_sha256"])
               for v in jobs)
    previous = {r[p]["job"] for r in PRIOR["cases"].values() for p in ("full", "compact")}
    assert not previous.intersection(r["job"] for r in jobs)


def test_reconstruct_inputs_and_keep_the_original_eight_wrong_assignments():
    for i in range(16):
        invalid = i < 12
        key = f"bad{i:02}" if invalid else f"ok{i - 12:02}"
        case = CASES[key]
        header = case["header"]
        glstat = "time.... 0\ntotal energy.... 100\nexternal work.... 0\n"
        first = "" if invalid else "hgeng=2\n"
        matsum = ("mat.#BAD is a title before the first time block\n{BEGIN LEGEND}\nmat.#= BAD\n{END LEGEND}\n"
                  "time=0\nmat.#=10 inten=40 kinen=2\nMaterial #20 in the model\nmat. properties\n"
                  f"Time spent by the output writer\n{first}{header}\nhgeng=99\nmat.#=30 inten=7 kinen=3\nhgeng=4\n")
        assert case["inputs"] == {"glstat": digest(glstat.encode()), "matsum": digest(matsum.encode())}
        modes = case["modes"]
        if 8 <= i < 12:
            assert case["values"] is None and case["samples"] == 0
            assert modes["auto"]["status"] == "partial" and set(modes["auto"]["tables"]) == {"energy_balance.csv"}
            for name in ("explicit", "extract"):
                assert modes[name]["status"] == "failed" and not modes[name]["tables"]
            assert all("identifier" in run["error"] for run in modes.values())
            continue
        assert all(r["status"] == "succeeded" and r["error"] is None for r in modes.values())
        assert modes["explicit"]["tables"] == modes["auto"]["tables"]
        assert set(modes["explicit"]["tables"]) == {"energy_balance.csv", "part_energy.csv"}
        assert set(modes["extract"]["tables"]) == {"database.csv"}
        expected = [[10, 0, 99], [30, 0, 4]] if invalid else [[10, 0, 2], [20, 0, 99], [30, 0, 4]]
        assert case["values"] == expected and case["samples"] == len(expected)
        raw = json.dumps(case["values"], indent=2, sort_keys=True) + "\n"
        assert digest(raw.encode()) == case["values_sha256"]


def test_public_part_tables_agree_with_prior_host_files():
    for key, old in (("bolt", "bolt-auto"), ("plate", "plate-envelope"), ("crimp", "crimp-envelope")):
        record, previous = CASES[key], PRIOR["cases"][old]
        assert record["inputs"] == previous["inputs"] and record["samples"] == previous["part_rows"]
        assert len(record["values_sha256"]) == 64 and record["header"] is None
        for name, mode in record["modes"].items():
            assert mode["status"] == "succeeded" and mode["error"] is None
            if name == "extract":
                assert set(mode["tables"]) == {"database.csv"}
            else:
                assert mode["tables"] == {k: v for k, v in previous["files"].items() if k.endswith(".csv")}
    assert sum(CASES[k]["samples"] for k in ("bolt", "plate", "crimp")) == 9892
