"""A05 real macro controls are bounded observations, including the failed unsorted case."""
import hashlib
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/a05-public-replay"


def test_public_macros_with_observable_effects():
    raw = (DATA / "observations.json").read_bytes().replace(b"\r\n", b"\n")
    sources = json.loads(raw)
    evidence = json.loads((DATA / "replays.json").read_bytes())
    assert hashlib.sha256(raw).hexdigest() == evidence["source_record_sha256"]
    assert len(sources["original_records"]) == 3 and len(sources["secondary_records"]) == 2
    assert not sources["confirmed_tutorial_executions"]
    assert not evidence["native_macro_exec_verified"] and not evidence["registration_verified"]
    assert not evidence["solver_run"] and evidence["process_status"] == "unverified"
    assert evidence["changed_source_lines"]["assignment"] == []
    assert evidence["changed_source_lines"]["view"] == [3]
    assert len(evidence["changed_source_lines"]["postnodeid"]) == 21
    groups = {(r["group"], r["file_version"]): r for r in evidence["records"]}
    versions = {f"4.{i}.0.1" for i in range(10, 14)}
    assert len(groups) == 9 and ("history", "4.13.0.1") in groups
    all_jobs = [c for r in groups.values() for c in r["cases"]]
    assert len(all_jobs) == evidence["unique_nonces"] == evidence["nonoverlapping_jobs"] == 43
    assert sum(c["driver_passed"] for c in all_jobs) == 39
    assert sum(c["passed"] for c in all_jobs) == 41
    for version in versions:
        observed = {r["job_id"]: r for r in groups["probe", version]["cases"]}
        assert len(observed) == 7 and all(c["passed"] for c in observed.values())
        for name in ("baseline", "load-assignment", "load-view"):
            assert observed[name]["active"] == [1, 5, 10]
            assert observed[name]["part_mid"] == [1, 5, 5]
        for prefix in ("replay", "compiled"):
            assert observed[prefix + "-assignment"]["part_mid"] == [10, 5, 5]
            assert observed[prefix + "-assignment"]["active"] == [1]
            assert observed[prefix + "-view"]["part_mid"] == [1, 5, 5]
            assert observed[prefix + "-view"]["active"] == [5]


def test_history_exports_require_all_nodes_and_coordinates():
    groups = json.loads((DATA / "replays.json").read_bytes())["records"]
    samples = 0
    for record in groups:
        if record["group"] == "probe":
            continue
        jobs = {j["job_id"]: j for j in record["cases"]}
        assert jobs["load"]["passed"] and jobs["load"]["csv"] == 0
        assert jobs["replay"]["csv_manifest_sha256"] == jobs["compiled"]["csv_manifest_sha256"]
        for j in (jobs["replay"], jobs["compiled"]):
            assert j["expected"] == 21 and j["max_abs_error"] == 0
            if record["group"] == "history":
                assert not j["passed"] and j["csv"] == 6
                assert len(set(j["missing_ids"])) == 5
            else:
                assert j["passed"] and j["csv"] == 21 and not j["missing_ids"]
                assert j["samples"] == 84
                assert j["driver_passed"] == (record["file_version"] != "4.10.0.1")
                samples += j["samples"]
    assert samples == 672
