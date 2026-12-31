"""Reconcile the 16 previously archived successes and four new 4.14 jobs without reusing timed-out receipts."""

import json

from tests.energy_reader_evidence import NUMERIC_MODULES, verify_d77
from tests.native_numeric_evidence import PINS, assert_energy_comparison_source
from tests.test_native_energy_baseline import ROOT, digest

FOLDER = ROOT / "docs/decisions/evidence/q12-sliding-ratio"
TYPED = {
    "bolt": "d647e9a4d0efe4a4efdbbfaa1475d13098566ebc68417b8294aca6470cc4a83f",
    "heart": "799652273540cadd007c5738455d49fd5a53d2f8eba752b1f955e3605059c52c",
}


def _read(name, checksum):
    path = FOLDER / name
    assert digest(path) == checksum
    return json.loads(path.read_bytes())


def _same_except(before, after, ignored):
    assert before.keys() == after.keys()
    assert {k for k in before if before[k] != after[k]} == set(ignored)


def _pairs(rows):
    return {(r["job"], r["native"]["jobs"][0]["job_id"]) for r in rows}


def test_twenty_current_comparisons_match_their_own_captures_and_strict_offline_readback():
    initial = _read("binary-d77-attempts.json", "3fdf5d50f7f907562e70d599841223bf460ccfeb5f99a71c55bd42450797a0f6")
    old = _read("binary-d72.json", "d32921f6c4c82c066065c4bb54e4f6ad22593d772b6efb2b23c3c9302178b5cc")
    expected = "192ca08c30709c704ddf176715c4f2dca3a96fd5d58f533791848659963dfb0e"
    new = _read("binary-d77.json", expected)
    verify_d77(new)
    assert new["plan_sha256"] == initial["plan_sha256"]
    _same_except(old, new, {"head", "tree", "snapshot", "plan_sha256", "modules_sha256_lf", "runs"})
    assert old["modules_sha256_lf"] | NUMERIC_MODULES == new["modules_sha256_lf"]
    assert len(new["runs"]) == 20 and len(initial["runs"]) == 16 and len(initial["failures"]) == 2
    prefix = {(r["job"], r["child"]): r for r in initial["runs"]}
    failed = {(r["job"], r["child"]) for r in initial["failures"]}
    measured = _pairs(new["runs"])
    assert len({uid for pair in measured | _pairs(old["runs"]) | failed for uid in pair}) == 84
    assert measured - prefix.keys() == {
        ("04aa9e7c83cc4b3fb5fc39fb09cd98fd", "53f26b46863c481084a50cf71b024b50"),
        ("20fd183e572943c890e744f54071eb04", "68afc5724fcb4bfe90817dd9099d2d33"),
        ("c9052ebf02214263b07d9e6ea7b5a90f", "a5c37adf55ad4ed59f98bd6a7c8f1eba"),
        ("596ce594d6a64eb1ab46528da9bd83a1", "b597b1f78db24f2ebfb4f3b4251fe853"),
    }
    assert sum(row["native"]["sample_count"] for row in new["runs"]) == 527620
    assert sum(row["series"]["part_rows"] for row in new["runs"]) == 82880
    check = _read("binary-d77-readback-d81.json", "a92fbd40ed2a3d25162167eb6449fbb09ef4c8246d67121ac0e26a4d610eedd6")
    assert check["original"] == expected and check["native_executed"] is False
    prior = json.loads((FOLDER.parent / "q12-review-round5/binout-offline-d81.json").read_bytes())
    assert check["capture"] == prior["source"] and check["reader"] == PINS
    assert check["auditor"] == "91c22847813156974a71bac5dd6f5f78b9f4e206863ece67b12e5ca885041d25"
    path = ROOT / "src/ls_prepost_mcp/native_energy.py"
    assert_energy_comparison_source(path, new["modules_sha256_lf"][path.name])
    strict = check["runs"].copy()
    assert len(strict) == 20
    for a, b in zip(old["runs"], new["runs"], strict=True):
        _same_except(a, b, {"job", "artifacts", "native", "audit"})
        _same_except(a["artifacts"], b["artifacts"], {"summary.json"})
        _same_except(a["audit"], b["audit"], {"pid", "echo_sha256"})
        _same_except(a["native"], b["native"], {"jobs"})
        prev, = a["native"]["jobs"]
        child, = b["native"]["jobs"]
        _same_except(prev, child, {"job_id", "script_sha256"})
        _same_except(prev["script_sha256"], child["script_sha256"], {"energy.scl"})
        assert b["status"] == "succeeded" and b["verdict"] == "metrics_only_no_thresholds"
        assert b["audit"]["returncode"] == 0 and b["audit"]["only_staged_paths_differ"] is True
        assert child["max_time_error"] == 0 and b["exact_f32_after_conversion"] is True
        version = b["native"]["file_version"]
        pair = (b["job"], child["job_id"])
        assert (pair in prefix) == (version != "4.14.0.1")
        if pair in prefix:
            proof = prefix[pair]
            assert proof["summary"] == b["artifacts"]["summary.json"]
            assert proof["hashes"]["energy.scl"] == child["script_sha256"]["energy.scl"]
            assert proof["hashes"]["lspost.msg"] == b["audit"]["echo_sha256"]
        worker = "b" + version[:4].replace(".", "") + b["profile"][0]
        row = strict.pop(worker + "-" + b["case"])
        assert (row["job"], row["child"]) == pair and row["sha256"] == child["csv_sha256"]
        assert row["typed_sha256"] == TYPED[b["case"]]
        assert all(row[k] == child[k] for k in ("samples", "series", "max_abs_error", "max_time_error"))
    assert not strict
