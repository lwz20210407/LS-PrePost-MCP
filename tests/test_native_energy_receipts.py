"""Check the retained 4.13 and 4.14 receipts against both the Q12 baseline and scoped implementation."""

import json

from tests.test_native_energy_baseline import EVIDENCE, EXTRA, ROOT, digest

CURRENT = EVIDENCE / "observations.json"
DATA = json.loads(CURRENT.read_bytes())
BASE = json.loads((EVIDENCE / "baseline.json").read_bytes())
RUNS = DATA["runs"]


def test_q12_jobs_bind_current_code_and_all_known_owners():
    assert digest(CURRENT) == "953b8f11223234bd3adb0652f30ce3194f3b040d0664ef2b53361d1a7004bbdc"
    assert DATA["tree"] == "07faa3e25291c56a391a4841edf33cb3a8babb7b"
    assert DATA["sources"] == BASE["sources"]
    changed = {k for k, v in DATA["modules_sha256_lf"].items() if BASE["modules_sha256_lf"][k] != v}
    assert changed == {"energy_tools.py", "native_energy_scl.py"}
    for name in ("energy_tools.py", "native_energy.py", "native_energy_scl.py"):
        assert digest(ROOT / "src/ls_prepost_mcp" / name) == DATA["modules_sha256_lf"][name]
    bolt = DATA["sources"]["bolt"]
    assert set(bolt["sha256"]) == {"binout0000", "binout0004", "binout0005", "binout0007"}
    assert bolt["requested_file"] == "binout0004" and set(bolt["shard_owners"].values()) == {"binout0000"}
    assert set(DATA["sources"]["heart"]["sha256"]) == {"binout"}


def test_both_new_profiles_now_cover_the_old_omissions():
    assert len(RUNS) == 4
    jobs = [
        r[k] if k == "job" else r["native"]["jobs"][0]["job_id"]
        for r in RUNS + BASE["runs"]
        for k in ("job", "native")
    ]
    assert len(set(jobs)) == 16
    assert sum(r["native"]["sample_count"] for r in RUNS) == 105524
    assert sum(r["native"]["series_count"] for r in RUNS) == 176
    for row, prev in zip(RUNS, BASE["runs"], strict=True):
        assert row["status"] == "succeeded" and row["verdict"] == "metrics_only_no_thresholds"
        assert row["case"] == prev["case"] and row["parameters"] == prev["parameters"]
        source = DATA["sources"][row["case"]]
        proof = row["native"]
        assert (
            proof["status"] == "verified_subset"
            and proof["executable_sha256"] == prev["native"]["executable_sha256"]
        )
        assert proof["shard_owners"] == source["shard_owners"]
        (native,) = proof["jobs"]
        assert native["max_time_error"] == 0 and row["exact_f32_after_conversion"]
        assert native["input_sha256"] == source["sha256"][native["shard"]]
        assert proof["branches"]["matsum"]["entity_ids"] == source["entity_ids"]
        for branch in ("glstat", "matsum"):
            actual = proof["branches"][branch]
            stored = source["nonzero_stored_samples"][branch]
            assert set(actual["components"]) == set(row["max_abs_error"][branch]) == set(stored)
            assert all(v == 0 for key, v in stored.items() if key.startswith("eroded_"))
            assert actual["stored_components_not_compared"] == []
            previous = set(prev["native"]["branches"][branch]["components"])
            assert set(actual["components"]) == previous.union(EXTRA if branch == "glstat" else set())
        if row["case"] == "heart":
            assert (native["series"], native["samples"]) == (42, 6762)
            assert native["max_abs_error"] == 3.0495733085444954e-05
            assert "hourglass_energy" not in proof["branches"]["glstat"]["components"]
        else:
            assert (native["series"], native["samples"]) == (46, 46000)
            assert native["max_abs_error"] == 0
        for name in ("energy_balance.csv", "part_energy.csv"):
            assert row["artifacts"][name] == prev["artifacts"][name]


def test_two_public_sources_keep_distinct_ids_and_consistent_native_and_host_artifacts():
    for first, last in (RUNS[:2], RUNS[2:]):
        assert first["profile"] == "full" and first["native"]["file_version"] == "4.13.0.1"
        assert last["profile"] == "compact" and last["native"]["file_version"] == "4.14.0.1"
        assert first["native"]["executable_sha256"] != last["native"]["executable_sha256"]
        assert first["native"]["jobs"][0]["csv_sha256"] == last["native"]["jobs"][0]["csv_sha256"]
        for key in ("energy_balance.csv", "part_energy.csv"):
            assert first["artifacts"][key] == last["artifacts"][key]


def test_public_call_examples_are_the_recorded_requests():
    blocks = (EVIDENCE / "report.md").read_text(encoding="utf8").split("~~~json")[1:]
    full, compact = (json.loads(block.split("~~~")[0]) for block in blocks)
    assert compact["operation"] == "check_energy" and compact["execution"] == "direct"
    for params, row in [(full, RUNS[0]), (compact["arguments"], RUNS[-1])]:
        case = row["case"]
        assert params.pop("path") == case + "/" + DATA["sources"][case]["requested_file"]
        assert dict(ratio_floor=1e-3, relative_floor=1e-12, **params) == {
            k: v for k, v in row["parameters"].items() if v is not None
        }
