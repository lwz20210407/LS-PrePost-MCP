"""Replay-free checks of the five Q06 executable bindings, including native refusals."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
FILE = EVIDENCE / "q06-native-binout/observations.json"
DATA = json.loads(FILE.read_bytes())
RUNS = DATA["runs"]


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_profiles_inputs_and_scoped_product_match_the_captures():
    assert digest(FILE) == "abd542596ad26ec7d392f092fdb3ce429ce6ec8afc670e9a6e8db59f86c6885b"
    assert DATA["tree"] == "cd4ab932769eafbf6674f4cc09abb89bc15f295d"
    for name in ("native_binout_scl.py", "native_binout_database.py", "results_target_tools.py"):
        assert digest(ROOT / "src/ls_prepost_mcp" / name) == DATA["modules_sha256_lf"][name]
    energy = json.loads((EVIDENCE / "q12-native-binout/observations.json").read_bytes())
    assert DATA["sources"] == {key: value["sha256"] for key, value in energy["sources"].items()}
    assert set(DATA["sources"]["bolt"]) == {"binout0000", "binout0004", "binout0005", "binout0007"}
    assert len(RUNS) == 10
    fingerprints = {}
    for run in RUNS:
        version = run["version"]
        assert run["file_version"] == version + ".0.1"
        assert run["profile"] == ("compact" if version in ("4.11", "4.14") else "full")
        assert fingerprints.setdefault(version, run["exe_sha256"]) == run["exe_sha256"]
    assert set(fingerprints) == {"4.10", "4.11", "4.12", "4.13", "4.14"}
    assert len(set(fingerprints.values())) == 5


def test_same_fifteen_requests_preserve_reader_results_and_distinguish_typed_failures():
    calls = []
    verified = []
    by_input = defaultdict(list)
    by_version = defaultdict(list)
    for run in RUNS:
        version = run["version"]
        for row in run["observations"]:
            db = row["database"]
            calls.extend([row["call_id"], row["native_id"]])
            by_input[row["case"], db, row["component"]].append(row)
            by_version[version].append(row)
            assert row["reader_samples"] == row["curves"] * row["states"]
            if row["case"] == "heart":
                assert row["owner"] == "binout" and row["states"] == 161
            else:
                suffix = {"elout": "0004", "nodout": "0005"}.get(db, "0000")
                assert row["owner"] == "binout" + suffix and row["states"] == 1000
            if version != "4.14" and db in {"elout", "rcforc", "spcforc"}:
                assert row["status"] == "refused" and row["reason"] == "idtype_not_reset"
                assert "max_abs_error" not in row
                continue
            assert row["status"] == "verified" and "reason" not in row
            verified.append(row)
    assert len(set(calls)) == len(calls) == 150
    assert len(by_input) == 15 and len(verified) == 51
    assert all(len(rows) == 15 for rows in by_version.values())
    for key, rows in by_input.items():
        assert len(rows) == 5 and len({r["reader_sha256"] for r in rows}) == 1
        assert len({r["native_sha256"] for r in rows if r["status"] == "verified"}) == 1
        if key == ("bolt", "spcforc", "x_moment"):
            assert all(r["nonzero_values"] == 0 for r in rows)
        else:
            assert all(r["nonzero_values"] > 0 for r in rows)
    assert sum(r["curves"] for r in verified) == 193
    assert sum(r["reader_samples"] for r in verified) == 155245
    assert max(r["max_time_error"] for r in verified) == 2.3827305994927883e-07
    assert max(r["max_abs_error"] for r in verified) == 3.0210447221179493e-05
    assert max(r["max_abs_error"] for r in verified if r["case"] == "bolt") == 0


def test_earlier_bad_values_and_two_independent_unwritten_buffer_controls_are_retained():
    earlier = DATA["unguarded_refusals"]
    assert earlier["tree"] == "afb00c6ffffda8abf8b3954a28b8b9cbfb24f39c"
    assert earlier["version"] == "4.13"
    contact, spc, beam = earlier["observations"]
    assert all(r["status"] == "refused" for r in (contact, spc, beam))
    assert contact["reason"] == "repeated_slave" and (contact["first_column"], contact["first_state"]) == (
        2,
        37,
    )
    assert spc["reason"] == "repeated_near_zero" and (spc["first_column"], spc["first_state"]) == (1, 35)
    assert beam["reason"] == "no_native_rows"
    controls = DATA["unfilled_controls"]
    assert [c["version"] for c in controls] == ["4.13", "4.14"]
    for row in controls:
        assert row["reason"] == "unwritten_or_unstable_array"
        assert row["inspected_states"] == [38, 46]
        assert row["preserved_buffers"] == [-987.125, 654.25]
        assert row["exe_sha256"] == next(r["exe_sha256"] for r in RUNS if r["version"] == row["version"])
