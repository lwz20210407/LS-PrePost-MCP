"""The D65 MCP reader reproduced D56 database files, including both NCFORC sides."""

import hashlib
import json
import re
from pathlib import Path

from tests.compact_policy_evidence import assert_compact_direct_extension
from tests.history_columns_evidence import check_history_source
from tests.native_numeric_evidence import assert_energy_comparison_source
from tests.nonfield_reader_evidence import (
    AFTER,
    BINOUT,
    CURRENT,
    READER,
    assert_binout_source,
    assert_nonfield_reader,
)
from tests.results_help_evidence import check_entry_source

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_database_host_calls_cover_the_verified_samples_and_preserve_native_refusals():
    path = EVIDENCE / "q06-native-binout-refresh/host-d65.json"
    assert digest(path) == "7566979da93fb361f0cd1ca2b460294febaef18635785bad624b2faa00e25b24"
    data = json.loads(path.read_bytes())
    assert data["task"] == "Q06" and data["native_executed"] is data["solver_executed"] is False
    binary = path.with_name("binary-56.json")
    registered = EVIDENCE / "q06-registered-replay/observations-d56.json"
    assert data["binary_sha256_lf"] == digest(binary)
    assert data["registered_sha256_lf"] == digest(registered)
    old, reg = (json.loads(f.read_bytes()) for f in (binary, registered))
    source = data["source"]
    assert source["head"] == AFTER and source["tree"] == "831c8de3da4a678325062935efb799940c51b032"
    assert source["snapshot"] == "aa815b9b3e6ef36ed2d0fc44779fd6686488d71b2b8cace1011f255a2a97de48"
    assert source["candidate"] is False
    before, after = old["source_identity"] | reg["source_identity"], source["pins"]
    assert before.keys() == after.keys()
    assert {k for k in before if before[k] != after[k]} == {READER, "src/ls_prepost_mcp/server.py"}
    assert_nonfield_reader(ROOT / READER, before[READER])
    assert after[READER] == CURRENT
    for file, token in after.items():
        if file == "src/ls_prepost_mcp/compact_server.py":
            # The host client called extract_database directly.
            assert_compact_direct_extension(ROOT / file, token)
        elif file == "src/ls_prepost_mcp/native_energy.py":
            assert_energy_comparison_source(ROOT / file, token)
        elif file == "src/ls_prepost_mcp/native_results.py":
            check_history_source(ROOT / file, token)
        elif file == BINOUT:
            assert_binout_source(ROOT / file, token)
        else:
            check_entry_source(ROOT / file, token)

    expected, archived, native = {}, set(), {}
    for i, group in enumerate(old["runs"]):
        for j, row in enumerate(group["observations"]):
            key = (group["profile"], f"g{i % 2 + 1}{j}")
            expected.setdefault(key, []).append((row["native_id"], None))
            native[row["native_id"]] = row
            archived.update([row["call_id"], row["native_id"]])
    for row in reg["replays"]:
        native[row["job_id"]] = row
        for name, job in row["reader_jobs"].items():
            side = {"master": 1, "slave": 0}.get(name, -1)
            expected.setdefault((row["profile"], name), []).append((row["job_id"], side))
            archived.update([job, row["job_id"]])

    ids, compared, refused, total = set(), 0, 0, 0
    for case in data["host"]:
        uid, profile, ref = case["host"], case["profile"], case["ref"]
        assert re.fullmatch("[0-9a-f]{32}", uid) and uid not in ids | archived
        assert re.fullmatch("[0-9a-f]{64}", case["manifest_sha256"])
        ids.add(uid)
        total += case["expected"]
        assert case["params"]["native_check"] is False
        seen = [(p["job"], p["side"]) for p in case["prior"]]
        assert seen == expected.pop((profile, ref))
        for proof in case["prior"]:
            row = native[proof["job"]]
            assert case["params"]["database"] == row["database"]
            for key in ("max_abs_error", "max_time_error"):
                assert proof[key] == row.get(key)
            if proof["side"] is None:
                assert case["params"]["component"] == row["component"]
                assert case["case"] == row["case"] and case["token"] == row["reader_sha256"]
                assert case["expected"] == row["reader_samples"] and proof["status"] == row["status"]
            else:
                assert proof["status"] == "verified" and case["token"] == row["reader_csv"][ref]
                assert case["expected"] * len(row["reader_jobs"]) == row["samples"]
            if proof["status"] == "refused":
                assert row["reason"] and not any(proof[k] is not None for k in ("max_abs_error", "max_time_error"))
                refused += 1
            else:
                assert proof["status"] == "verified"
                compared += case["expected"]
    assert not expected and len(ids) == 34 and len(native) == 90
    assert (total, compared, refused) == (172889, 285200, 24)
