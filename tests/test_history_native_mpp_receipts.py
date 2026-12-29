"""Q05 retained unmerged owner verification and historical single-file controls."""

import hashlib
import json
import subprocess
from pathlib import Path

from tests.history_columns_evidence import check_history_source
from tests.nonfield_reader_evidence import BINOUT, assert_binout_source

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
FILE = EVIDENCE / "q05-native-mpp/observations.json"
DATA = json.loads(FILE.read_bytes())
RUNS = DATA["runs"]


def digest(p):
    return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_q05_evidence_is_bound_to_mpp_scope_and_five_executables():
    assert digest(FILE) == "8fa63a02c8e9efcb80cf6b90e27c3f542a33fa4e974345bd6bc36a72530561f1"
    assert DATA["tree"] == "8c6b798b54bf8fca27fa1f3afd51896621b24fc9"
    for name in (
        "history_tools.py",
        "native_history_mpp.py",
        "native_binout_database.py",
        "native_binout_scl.py",
    ):
        path = "src/ls_prepost_mcp/" + name
        if name == "history_tools.py":
            current = FILE.with_name("observations-d35b.json")
            assert digest(current) == "510e05d3ae940fe150e65cd4f74c8635706f14bc6bedeb5b804421ab8ad232d0"
            record = json.loads(current.read_bytes())
            assert record["prior"]["sha256_lf"] == digest(FILE)
            older = subprocess.check_output(["git", "show", record["head"] + ":" + path], cwd=ROOT)
            assert hashlib.sha256(older.replace(b"\r\n", b"\n")).hexdigest() == record["source_identity"][path]
            latest = FILE.with_name("observations-d56.json")
            assert digest(latest) == "4051317c7bfecdb9d2941702e077afb01faf6cb9a01d5cc6a3e62d0b080a2ae0"
            verified = json.loads(latest.read_bytes())
            assert verified["prior"]["sha256_lf"] == digest(current)
            check_history_source(path, verified["source_identity"][path])
            assert DATA["modules_sha256_lf"][name] != record["source_identity"][path]
        elif path == BINOUT:
            assert_binout_source(ROOT / path, DATA["modules_sha256_lf"][name])
        else:
            assert digest(ROOT / path) == DATA["modules_sha256_lf"][name]
    db = json.loads((EVIDENCE / "q06-native-binout/observations.json").read_bytes())
    assert db["sources"]["bolt"] == DATA["sources"]["bolt"]
    assert (
        DATA["sources"]["plane"]["binout"]
        == "bc0ab3a6e7eb088b150e111333611be13a5fca3cf7b433401de5c4fd508ad9d5"
    )
    assert [r["version"] for r in RUNS] == ["4.10", "4.11", "4.12", "4.13", "4.14"]
    for run in RUNS:
        assert run["profile"] == ("compact" if run["version"] in ("4.11", "4.14") else "full")
        assert run["file_version"] == run["version"] + ".0.1"
        assert {r["exe_sha256"] for r in db["runs"] if r["version"] == run["version"]} == {run["exe_sha256"]}


def test_per_curve_identity_and_per_call_sample_agreement():
    jobs = []
    requests = [row for run in RUNS for row in run["requests"]]
    assert len(requests) == 24 and sum(r["samples"] for r in requests) == 40828
    assert sum(len(r["history_csv_sha256"]) for r in requests) == 46
    for row in requests:
        jobs += [row["history_job"], *row["native_jobs"]]
        width = len(row["entity_ids"] or [None])
        assert row["states"] * width == row["samples"]
        assert row["max_abs_error"] == row["max_time_error"] == 0
        assert len(row["history_csv_sha256"]) == len(row["nonzero_by_curve"]) == width
        assert len(row["native_jobs"]) == len(row["native_csv_sha256"])
        if row["source"] == "bolt":
            assert row["owner"] == "binout0000" and row["states"] == 1000
            assert len(row["native_jobs"]) == 1 and row["database_job"]
            jobs.append(row["database_job"])
        else:
            assert row["source"] == "plane" and row["states"] == 138 and row["owner"] == "binout"
            assert row["database_job"] is None and len(row["native_jobs"]) == width
    assert len(jobs) == len(set(jobs)) == 70


def test_bolt_selectors_preserve_real_part_order_and_zero_curve_across_builds():
    for run in RUNS:
        parts, globe, momentum, sliding, *extras = run["requests"]
        assert parts["requested"] == "binout0007" and parts["entity_ids"] == [120, 20, 310, 10]
        assert parts["nonzero_by_curve"] == [999, 966, 0, 967]
        assert globe["requested"] == "binout0004" and globe["quantity"] == "total_energy"
        assert momentum["requested"] == "binout0005" and momentum["entity_ids"] == [20, 100]
        assert sliding["requested"] == "binout0000" and sliding["quantity"] == "sliding_interface_energy"
        assert globe["entity_ids"] is sliding["entity_ids"] is None
        if run["version"] in ("4.13", "4.14"):
            assert [r["entity_ids"] for r in extras] == [[4, 3], None]
        else:
            assert not extras
    for i in range(6):
        group = [r["requests"][i] for r in RUNS if len(r["requests"]) > i]
        for key in ("history_csv_sha256", "native_csv_sha256"):
            assert len({tuple(r[key]) for r in group}) == 1
