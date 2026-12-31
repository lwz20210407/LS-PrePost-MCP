"""Replay-free checks of the five Q06 executable bindings, including native refusals."""

import hashlib
import json
import subprocess
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from tests.compact_policy_evidence import assert_compact_direct_extension
from tests.nonfield_reader_evidence import assert_nonfield_module
from tests.server_policy_evidence import assert_server_extension
from tests.version_policy_evidence import assert_version_extension

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
ORIGINAL = EVIDENCE / "q06-native-binout/observations.json"
HISTORY = json.loads(ORIGINAL.read_bytes())
FILE = EVIDENCE / "q06-native-binout-refresh/observations.json"
DATA = json.loads(FILE.read_bytes())
RUNS = DATA["runs"]
PRIOR = json.loads(FILE.with_name("binary-35b.json").read_bytes())
ACTIVE = json.loads(FILE.with_name("binary-56.json").read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_profiles_inputs_and_scoped_product_match_the_captures():
    assert digest(ORIGINAL) == "abd542596ad26ec7d392f092fdb3ce429ce6ec8afc670e9a6e8db59f86c6885b"
    assert HISTORY["tree"] == "cd4ab932769eafbf6674f4cc09abb89bc15f295d"
    assert digest(FILE) == "08b3348f195b9c77681f01b3cb990208600b400d926d3e4a17c1b545f671e522"
    assert DATA["tree"] == "1ef73e38d2ba8f022492ed380d505181f08f9c09"
    assert DATA["head"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0"
    assert DATA["source_snapshot_sha256"] == "1669a0fcb2cbe0920f6168fcc19581925b271e0d70bd0d6f9d7e634be4d6423a"
    assert DATA["source_count"] == 1143 and DATA["prior"]["sha256_lf"] == digest(ORIGINAL)
    assert DATA["sources"] == HISTORY["sources"] and DATA["captured_controls"] is False
    for name in ("native_binout_scl.py", "native_binout_database.py", "results_target_tools.py",
                 "domain/results/mpp_shards.py", "domain/results/lasso_backend.py"):
        assert_nonfield_module(ROOT / "src/ls_prepost_mcp" / name, ACTIVE["modules_sha256_lf"][name])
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
    earlier = HISTORY["unguarded_refusals"]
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
    controls = HISTORY["unfilled_controls"]
    assert [c["version"] for c in controls] == ["4.13", "4.14"]
    for row in controls:
        assert row["reason"] == "unwritten_or_unstable_array"
        assert row["inspected_states"] == [38, 46]
        assert row["preserved_buffers"] == [-987.125, 654.25]
        assert row["exe_sha256"] == next(r["exe_sha256"] for r in RUNS if r["version"] == row["version"])


def test_force_motion_and_shard_update_preserves_all_prior_csv_hashes_and_issues_new_jobs():
    assert digest(FILE.with_name("report.md")) == "c7fa501ac1710531ad164ef7daed90abd21506d88f56bff1823dc459e9e5242a"
    ids, current, engines = set(), set(), set()
    for old, run in zip(HISTORY["runs"], RUNS, strict=True):
        for field in ("file_version", "exe_sha256", "profile", "version"):
            assert old[field] == run[field]
        for a, b in zip(old["observations"], run["observations"], strict=True):
            ids.update((a["native_id"], a["call_id"]))
            current.update((b["native_id"], b["call_id"]))
            engines.add(b["engine_sha256"])
            assert b["process_isolation"] == "windows_job" and len(b["configuration_sha256"]) == 64
            for field in a.keys() - {"script_sha256", "call_id", "native_id"}:
                assert a[field] == b[field]
    assert len(engines) == 75 and len(ids) == len(current) == 150 and not ids.intersection(current)


def test_binary_34b_retains_every_verified_column_and_every_typed_refusal():
    path = FILE.with_name("binary-34b.json")
    assert digest(path) == "306b861559e893417da9ad41e4040f06463d56539067de99084dc685081bbd45"
    assert digest(FILE.with_name("recheck-34b.md")) == "03ed812b73ef3aefea9ba98537bcd8d4d90a4ec8e83938e25d57cb69731e07cf"
    fresh = json.loads(path.read_bytes())
    previous = FILE.with_name("observations.json")
    assert digest(previous) == fresh["predecessor_sha256_lf"] == "08b3348f195b9c77681f01b3cb990208600b400d926d3e4a17c1b545f671e522"
    old = json.loads(previous.read_bytes())
    assert fresh["head"] == "b946e7b515ffe656b47f4b25f36d8f148b241640" and fresh["tree"] == "f3fdeb79e4812d94d75025cc13fa8c25a0e22401"
    assert fresh["source_snapshot_sha256"] == "56e84cec7e53f2d1d6753b0d173b2165d2ae8b1bf536475063dc1daefbe1212b" and fresh["source_count"] == 1181
    assert fresh["captured_controls"] is False and fresh["sources"] == old["sources"]
    prior_modules, current_modules = old["modules_sha256_lf"], fresh["modules_sha256_lf"]
    assert prior_modules.keys() == current_modules.keys()
    assert {f for f, v in prior_modules.items() if current_modules[f] != v} == {"domain/results/lasso_backend.py", "domain/results/mpp_shards.py"}
    ids, engines = [], []
    for prior, current in zip(old["runs"], fresh["runs"], strict=True):
        for key in ("version", "exe_sha256", "file_version", "profile"):
            assert prior[key] == current[key]
        for a, b in zip(prior["observations"], current["observations"], strict=True):
            assert a.keys() == b.keys()
            for field in a.keys() - {"engine_sha256", "call_id", "native_id", "script_sha256"}:
                assert a[field] == b[field]
            for row in (a, b):
                ids.extend((row["call_id"], row["native_id"]))
                engines.append(row["engine_sha256"])
    assert len(ids) == len(set(ids)) == 300 and len(engines) == len(set(engines)) == 150


def test_binary_current_host_routing_and_native_owners_are_bound():
    # The archived run used the exact pre-G01 policy. Validate both the old bytes and the current addition.
    policy = "src/ls_prepost_mcp/native/versions.py"
    assert_version_extension(ROOT / policy, PRIOR["source_identity"][policy])
    for path, expected in PRIOR["source_identity"].items():
        archived = subprocess.check_output(["git", "show", PRIOR["head"] + ":" + path], cwd=ROOT)
        assert hashlib.sha256(archived.replace(b"\r\n", b"\n")).hexdigest() == expected
    for path, expected in ACTIVE["source_identity"].items():
        if path == "src/ls_prepost_mcp/server.py":
            # Canonical extract_database avoids the legacy parser.
            assert_server_extension(ROOT / path, expected)
        elif path == "src/ls_prepost_mcp/compact_server.py":
            # The database clients requested direct execution.
            assert_compact_direct_extension(ROOT / path, expected)
        else:
            assert_nonfield_module(ROOT / path, expected)
    for path, expected in ACTIVE["modules_sha256_lf"].items():
        assert_nonfield_module(ROOT / "src/ls_prepost_mcp" / path, expected)
    assert ACTIVE["sources"] == DATA["sources"]
    assert ACTIVE["prior"] == DATA["prior"]


def test_binary_35b_retains_every_verified_column_and_every_typed_refusal():
    path = FILE.with_name("binary-35b.json")
    assert digest(path) == "7e665e4a4edb394689add185982b02f49a9f33a794d396933de12d5f8ac1ac2d"
    assert digest(FILE.with_name("recheck-35b.md")) == "2e1f4bc35950862c68e19168198f98b1b89d7bbb5767f6f81babae4832ccf556"
    fresh = json.loads(path.read_bytes())
    previous = FILE.with_name("binary-34b.json")
    assert digest(previous) == fresh["predecessor_sha256_lf"] == "306b861559e893417da9ad41e4040f06463d56539067de99084dc685081bbd45"
    old = json.loads(previous.read_bytes())
    assert fresh["head"] == "65c6664aa31bd18ea0d82a476e1b49158b7da6cd" and fresh["tree"] == "6361b011f11d0a5d4bbb301c132638fed6a5238c"
    assert fresh["source_snapshot_sha256"] == "4fe13d201ff17c7627394d750de59fbe4b58796e8fdab86a9abd84b515731937" and fresh["source_count"] == 1188
    assert fresh["captured_controls"] is False and fresh["sources"] == old["sources"]
    prior_modules, current_modules = old["modules_sha256_lf"], fresh["modules_sha256_lf"]
    assert prior_modules.keys() == current_modules.keys()
    assert {f for f, v in prior_modules.items() if current_modules[f] != v} == {"domain/results/mpp_shards.py"}
    ids, engines = [], []
    for prior, current in zip(old["runs"], fresh["runs"], strict=True):
        for key in ("version", "exe_sha256", "file_version", "profile"):
            assert prior[key] == current[key]
        for a, b in zip(prior["observations"], current["observations"], strict=True):
            assert a.keys() == b.keys()
            for field in a.keys() - {"engine_sha256", "call_id", "native_id", "script_sha256"}:
                assert a[field] == b[field]
            for row in (a, b):
                ids.extend((row["call_id"], row["native_id"]))
                engines.append(row["engine_sha256"])
    assert len(ids) == len(set(ids)) == 300 and len(engines) == len(set(engines)) == 150



def test_replayed_owner_and_typed_refusals_share_no_identifiers_with_the_four_prior_runs():
    assert digest(FILE.with_name("binary-56.json")) == "6eb2d52afbed0432aca11510d9597ba775794d83c917b4701de1a3e031c11140"
    assert ACTIVE["predecessor_sha256_lf"] == digest(FILE.with_name("binary-35b.json"))
    assert ACTIVE["head"] == "9d77ff8f0070e80a7162c399969cc46dbb07ad93"
    assert ACTIVE["tree"] == "b039eef489d9815e59a6841618defa14799c9f98"
    assert ACTIVE["source_snapshot_sha256"] == "f1c33484e536f3b282cd8ce597a5df192b0c26d804e8509b6f742794a20d9509"
    assert ACTIVE["source_count"] == 1276 and ACTIVE["captured_controls"] is False
    assert ACTIVE["plan_sha256"] == "b8164974e4b78c8b6196847e24555253e295b648eb16f05560e85d9ea3f00c34"
    assert ACTIVE["audit_sha256"] == PRIOR["audit_sha256"]
    pins = ACTIVE["source_identity"]
    assert len(pins) == 14
    assert pins.keys() - PRIOR["source_identity"].keys() == {"src/ls_prepost_mcp/domain/results/physical.py"}
    assert {name for name, value in PRIOR["source_identity"].items() if pins[name] != value} == {
        "src/ls_prepost_mcp/domain/results/lasso_backend.py", "src/ls_prepost_mcp/server.py",
        "src/ls_prepost_mcp/native/versions.py",
    }
    modules = ACTIVE["modules_sha256_lf"]
    assert modules.keys() == PRIOR["modules_sha256_lf"].keys()
    assert {p for p, h in modules.items() if PRIOR["modules_sha256_lf"][p] != h} == {
        "domain/results/lasso_backend.py",
    }
    earlier = json.loads(FILE.with_name("binary-34b.json").read_bytes())
    ids = [row[k] for doc in (HISTORY, DATA, earlier, PRIOR, ACTIVE) for group in doc["runs"]
           for row in group["observations"] for k in ("call_id", "native_id")]
    assert len(ids) == len(set(ids)) == 750
    rows, engines, windows = [], set(), ACTIVE["native_job_windows"]
    for prior, fresh in zip(PRIOR["runs"], ACTIVE["runs"], strict=True):
        assert fresh.keys() == prior.keys()
        assert all(prior[k] == fresh[k] for k in prior if k != "observations")
        for old, new in zip(prior["observations"], fresh["observations"], strict=True):
            assert old.keys() == new.keys()
            changed = {k for k in old if old[k] != new[k]}
            assert {"native_id", "call_id", "engine_sha256"} <= changed
            assert changed <= {"native_id", "call_id", "engine_sha256", "script_sha256"}
            assert new["process_isolation"] == "windows_job"
            engines.add(new["engine_sha256"])
            rows.append(new)
    assert len(rows) == len(engines) == len(windows) == 75
    assert set(windows) == {row["native_id"] for row in rows}
    times = sorted((datetime.fromisoformat(a), datetime.fromisoformat(b)) for a, b in windows.values())
    assert all(a < b <= c < d for (a, b), (c, d) in zip(times, times[1:]))
    accepted = [row for row in rows if row["status"] == "verified"]
    assert len(accepted) == 51 and sum(row["status"] == "refused" for row in rows) == 24
    assert sum(row["reader_samples"] for row in accepted) == 155_245
    assert sum(row["curves"] for row in accepted) == 193
