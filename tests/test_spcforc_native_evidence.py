"""Named SPCFORC evidence binds real Native receipts and preserves finite scope."""
import hashlib
from pathlib import Path

from ls_prepost_mcp.domain.results.ascii_spcforc import read
from tools.current_ascii_evidence import read_current_ascii_evidence

ROOT = Path(__file__).resolve().parents[1]


def record():
    return read_current_ascii_evidence(ROOT, "spcforc_native")


def test_current_named_native_evidence_binds_recorded_product_and_test_lf():
    evidence = record()
    assert evidence["task_status"] == "partial" and evidence["verification_level"] == "limited L2"
    assert evidence["capture_working_tree_dirty"] is False
    assert evidence["current_source_snapshot"]["before_after_equal"] is True
    assert evidence["historical_counts_added_to_current"] is False
    for group in ("product_source_identity", "test_source_identity", "supporting_source_identity"):
        for source in evidence[group]:
            path = Path(source["path"])
            assert not path.is_absolute() and ".." not in path.parts
            raw = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
            assert hashlib.sha256(raw).hexdigest() == source["sha256_lf"], source["path"]
            assert len(source["git_blob_id"]) == 40


def test_current_native_positives_and_real_rejections_are_not_combined_with_history():
    evidence = record()
    cases = evidence["current_cases"]
    assert len(cases) == evidence["current_host_request_count"] == 26
    assert len({case["host_job_id"] for case in cases}) == 26
    natives = [job["job_id"] for case in cases for job in case["native_jobs"]]
    assert len(natives) == len(set(natives)) == evidence["current_native_cpp_count"] == 34
    assert sum(case["cpp_count"] for case in cases) == 34
    assert sum(case["host_status"] == "succeeded" for case in cases) == 18
    assert sum(case["host_status"] == "failed" for case in cases) == 8
    faults = [case for case in cases if case["kind"] in ("wrong_code", "wrong_uid")]
    assert len(faults) == 4 and all(case["cpp_count"] == 1 and case["host_status"] == "failed" for case in faults)
    missing = [case for case in cases if case["kind"] == "missing_moments"]
    assert len(missing) == 4 and all(case["cpp_count"] == 0 and case["host_status"] == "failed" for case in missing)
    assert {case["profile"] for case in cases} == {"4.13", "4.10"}
    own = [case for case in cases if case["batch"] == "owned_named" and case["kind"] == "positive"]
    assert len(own) == 12 and all(case["exact_native_points"] is True for case in own)
    public = evidence["public_numeric_counts"]
    assert public["compared_time_value_pairs"] == 4004
    assert public["native_pairs_all_exact"] is False
    assert public["reader_matches_independent_literal_reference_exactly"] is True
    assert public["written_zero_moment_values"] == 2000 and public["nonzero_moment_values"] == 0


def test_committed_owned_native_fixture_matches_the_measured_independent_hand_oracle():
    import json

    evidence = record()
    for asset in evidence["owned_reproduction_assets"]:
        path = ROOT / asset["repository_path"]
        assert hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == asset["sha256"]
    fixture = ROOT / "tests/data/spcforc-native/spcforc"
    oracle = json.loads((fixture.parent / "hand-oracle.json").read_text(encoding="utf8"))
    for component in evidence["named_component_mapping"]:
        parsed = read(fixture, component)
        assert parsed["time"] == oracle["time"] and parsed["ids"] == [13, 29]
        for index, node in enumerate(parsed["ids"]):
            assert [row[index] for row in parsed["values"]] == oracle["candidates"][f"{node}/{component}"]
    assert evidence["admission"]["native_source_max_bytes"] == 64 * 1024**2
    assert evidence["admission"]["host_source_max_bytes"] == 256 * 1024**2
