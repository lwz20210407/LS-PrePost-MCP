"""Retain both the successful and the refused D56 tables after the D84 lexical checks."""

import hashlib
import json
from collections import Counter

from tests.nonfield_reader_evidence import BINOUT, ROOT, assert_binout_source, checked_d84_binout

ROOT_EVIDENCE = ROOT / "docs/decisions/evidence"
FOLDER = ROOT_EVIDENCE / "q06-native-binout-refresh"


def _read(path, checksum):
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == checksum
    return json.loads(raw)


def _replay():
    proof = _read(FOLDER / "numbers-d84.json", "4ff2edf9ae31a4520f5dc1bfadfd37d87b1a3483a973991b3ab3141f38b478b9")
    assert proof["native_executed"] is proof["solver_executed"] is False
    assert proof["source"] == {
        "head": "61da645d725ec064b114a1e21e1fbd2e13ef5b8d",
        "tree": "e109b6fa330478420a512653a6ae54750b0f9310",
        "snapshot": "c9aeb9f859325dc820c29874ae8065116507662388f4bcf08f4477e8049a0b3b",
        "count": 1441,
    }
    assert proof["auditor"] == "02315cb3c462747955f6317ae5550b933b272d2d63918cdf8bbb7c5c4a071d04"
    for file, expected in proof["modules"].items():
        path = ROOT / "src/ls_prepost_mcp" / file
        raw = checked_d84_binout(path) if path == ROOT / BINOUT else path.read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == expected
    return proof


def test_q06_original_ids_results_and_typed_rejections_are_preserved():
    proof = _replay()
    old = _read(FOLDER / "binary-56.json", proof["archive"]["Q06"])
    assert_binout_source(ROOT / BINOUT, old["modules_sha256_lf"]["native_binout_database.py"])
    prior = [(v["file_version"], r) for v in old["runs"] for r in v["observations"]]
    assert len(prior) == 75
    verified, refused = [], []
    for row, (version, ref) in zip(proof["Q06"], prior, strict=True):
        assert row["host"] == ref["call_id"] and row["child"] == ref["native_id"]
        assert row["version"] == version and row["column_name"] == ref["component"]
        assert row["units"] == row["time_units"] == "as_stored"
        assert all(row[k] == ref[k] for k in ("owner", "case", "database", "states", "status", "reader_samples"))
        assert row["reader_csv"] == ref["reader_sha256"] and row["native_csv"] == ref["native_sha256"]
        assert row["nonzero"] == ref["nonzero_values"] and len(row["columns"]) == ref["curves"]
        if row["status"] == "refused":
            assert version != "4.14.0.1" and row["reason"] == ref["reason"] == "idtype_not_reset"
            assert "max_abs_error" not in row and "max_time_error" not in row
            refused.append(row)
        else:
            assert row["status"] == "verified" and "reason" not in row
            assert all(ref[k] == row[k] for k in ("max_abs_error", "max_time_error"))
            verified.append(row)
    assert len(verified) == 51 and sum(r["reader_samples"] for r in verified) == 155245
    assert len(refused) == 24 and sum(r["reader_samples"] for r in refused) == 212000
    assert Counter(r["database"] for r in refused) == {"spcforc": 8, "elout": 8, "rcforc": 8}


def test_spc_registry_contact_sides_and_per_state_beam_identity_match_the_measured_branches():
    report = _replay()["Q06"]
    branches = {
        ("rcforc", "y_force"): ("ids", 1928),
        ("rcforc", "x_moment"): ("ids", 1928),
        ("spcforc", "x_force"): ("force_ids", 43470),
        ("spcforc", "x_moment"): ("moment_ids", 0),
        ("elout", "axial"): ("ids", 999),
        ("elout", "moment_s"): ("ids", 999),
    }
    for (database, component), (axis, nonzero) in branches.items():
        rows = [r for r in report if (r["database"], r["column_name"]) == (database, component)]
        assert {r["version"] for r in rows} == {f"4.{n}.0.1" for n in range(10, 15)}
        ok, = [r for r in rows if r["status"] == "verified"]
        assert ok["version"] == "4.14.0.1" and ok["max_abs_error"] == ok["max_time_error"] == 0
        assert ok["states"] == 1000 and ok["axis"] == axis and ok["nonzero"] == nonzero
        for key in ("axis", "branch", "owner", "columns", "times_sha256", "values_sha256"):
            assert all(r[key] == ok[key] for r in rows)
        assert ok["owner"] == ("binout0004" if database == "elout" else "binout0000")
        if database == "rcforc":
            assert ok["columns"] == [[2, 0], [2, 1]]
        elif database == "elout":
            assert ok["branch"] == "beam" and ok["columns"] == [[1000000, -1]]
        elif component == "x_force":
            assert len({uid for uid, side in ok["columns"] if side == -1}) == 45
        else:
            assert ok["columns"] == [[100062, -1], [100093, -1]]


def test_q05_calls_reusing_the_database_comparator_keep_both_file_identities_and_original_errors():
    proof = _replay()
    old = _read(ROOT_EVIDENCE / "q05-native-mpp/observations-d56.json", proof["archive"]["Q05"])
    prior = [(v["file_version"], r) for v in old["runs"] for r in v["requests"]]
    assert len(prior) == 28 and sum(r["reader_samples"] for r in proof["Q05"]) == 41656
    ids = {r[k] for r in proof["Q06"] for k in ("host", "child")}
    for row, (version, ref) in zip(proof["Q05"], prior, strict=True):
        assert row["history_job"] == ref["history_job"] and row["host"] == ref["database_job"]
        assert row["version"] == version and row["status"] == "verified" and row["column_name"] == ref["quantity"]
        assert row["units"] == row["time_units"] == "as_stored"
        assert row["reader_samples"] == ref["samples"] and row["reader_csv"] == ref["database_csv_sha256"]
        assert [row["child"]] == ref["native_jobs"] and [row["native_csv"]] == ref["native_csv_sha256"]
        assert all(ref[k] == row[k] for k in ("owner", "states", "max_abs_error", "max_time_error"))
        ids.update((row["history_job"], row["host"], row["child"]))
    assert len(ids) == 234
