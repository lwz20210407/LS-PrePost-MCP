"""Link the frozen D21 checks to D14, the independent constraint ranks and the omitted-owner counterexample."""

import hashlib
import json
import re
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"
HERE = EVIDENCE / "g03-p12-ncac-d21"
PRIOR = EVIDENCE / "g03-p12-ncac"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


REPLAY = read(HERE / "observations.json")
HISTORY = read(PRIOR / "observations.json")
COVERAGE = read(HERE / "coverage.json")
RANK = read(HERE / "rank.json")


def test_d21_capture_has_a_fixed_source_snapshot_and_bound_inputs():
    assert digest(HERE / "report.md") == "e533159bc4d72f04ba7ce4fb8dcbfcd84239b4943702aa746ac7174ee70b571e"
    assert digest(HERE / "observations.json") == "27d337d1cb3f1fcf08fb9ca1ece7a66a79b5ed9a0c94f40984e1fa48e451bba8"
    assert digest(HERE / "coverage.json") == "4bf5dbb78d5498c3c70bb3beb2c72c092be0d1fc7dbfcf13afccc20505fa6637"
    assert digest(HERE / "rank.json") == "21dffe723ba1ad48678c9183589081619bf5746e83d94b3cb0e289b8be8fafa5"
    assert REPLAY["baseline_sha256_lf"] == digest(PRIOR / "observations.json")
    assert RANK["baseline_rank_sha256_lf"] == digest(PRIOR / "rank.json")
    assert REPLAY["original_head"] == HISTORY["actual_git_head"] == "96193f8e751803798e18cda395880a4608af084b"
    assert REPLAY["head"] == RANK["head"] == COVERAGE["source"] == "a4f39922f9941ded1c950ecef9f7f10bb503c3af"
    assert REPLAY["tree"] == "0af9ed8c95a50739616dd7764bd89f04b687660f"
    assert REPLAY["snapshot"] == RANK["snapshot"] == COVERAGE["snapshot"]
    assert REPLAY["source_files"] == 1077 and REPLAY["dirty"] is False
    assert REPLAY["native_executed"] is REPLAY["solver_executed"] is REPLAY["include_mesh"] is False
    assert REPLAY["mode"] == "combined"
    for name in ("vehicle_read.py", "vehicle_rank.py", "vehicle_query.py"):
        assert REPLAY["drivers"][name] == HISTORY["local_audit_scripts_sha256_lf"][name]
    for data in (REPLAY, COVERAGE, RANK):
        assert set(data["cases"]) == {"econoline", "silverado", "yaris"}
        assert not re.search(r"(?<!\w)[A-Za-z]:[\\/]|\\\\|/Users/|/home/|/tmp/|@", json.dumps(data))


def test_d21_joint_ownership_and_selection_jobs_preserve_historical_scope():
    jobs = set()
    for name, record in REPLAY["cases"].items():
        prior = HISTORY["cases"][name]
        assert record["source_match"] and record["checked_sha256"] == prior["source"]["member_sha256"]
        for task in ("p12", "g03"):
            actual, original = record[task], prior[task]
            assert set(actual["runs"]) == set(original["runs"]) == {"full", "compact"}
            assert {k: v for k, v in actual.items() if k != "runs"} == {
                k: v for k, v in original.items() if k != "runs"
            }
            for profile, run in actual["runs"].items():
                old = original["runs"][profile]
                assert run["schema_sha256"] == old["schema_sha256"] and run["elapsed_seconds"] > 0
                if task == "p12":
                    assert run["response_sha256"] == old["response_sha256"]
                    assert run["request_sha256"] != old["request_sha256"]
                else:
                    assert run["status"] == old["status"] == "partial"
                    assert run["observed_rows_sha256"] == old["observed_rows_sha256"] == actual["expected_rows_sha256"]
                    assert re.fullmatch("[a-f0-9]{32}", run["job_id"])
                    assert run["job_id"] != old["job_id"] and run["manifest_sha256"] != old["manifest_sha256"]
                    jobs.add(run["job_id"])
        assert len({run["response_sha256"] for run in record["p12"]["runs"].values()}) == 1
        assert record["g03"]["warnings"] == ["Ownership/bounds omit unsupported element connectivity"]
    assert len(jobs) == 6


def test_independent_rank_reports_and_checked_owners_match_all_three_models():
    old = read(PRIOR / "rank.json")
    for name, (checked, distinct, split, dangling, unwarned) in {
        "econoline": (58, 0, 2, 0, 22),
        "silverado": (40, 0, 0, 2, 0),
        "yaris": (44, 44, 0, 0, 1),
    }.items():
        item = REPLAY["cases"][name]
        analysis, data = item["analysis"], item["p12"]
        assert analysis["positive_distinct_joint_ids"] == distinct
        assert not analysis["new_repeated_id_or_cross_side_warning"]
        assert analysis["checked_rows"] == sum(data["joints"].values()) == checked + split
        assert data["validated_owners"] == checked and data["summary_length"] == min(50, checked)
        assert bool(data["supplemental_record_sha256"]) == (checked > 50)
        assert analysis["split_disjoint_owners_both_sides"] == data["primary_side_errors"] == split
        assert data["dangling_part_references"] == dangling and data["topology_ok"] == (name == "yaris")
        assert analysis["same_body"] + analysis["axes_above_tolerance"] + data["overconstraint_warnings"] == data["all_warnings"]
        ref, current = old["cases"][name], RANK["cases"][name]
        assert ref["profile"] == current["profile"] and current["all_ranks_match"]
        assert current["capture_sha256"] == ref["local_rank_result_sha256"]
        assert ref["evaluated_groups"] == current["groups"] == analysis["kinematic_pairs"]
        assert sum(c["groups"] for c in data["constraints"] if c["rank"] < c["rows"]) == analysis["rank_deficient_pairs"]
        assert analysis["rank_deficient_pairs_without_warning"] == unwarned
        assert sum(c["groups"] for c in data["constraints"] if c["warned"]) == data["overconstraint_warnings"]


def test_yaris_discrete_counterexample_is_kept_separate_from_historical_solid_shell_match():
    for name, (selected, hits, mass_hits) in {
        "econoline": (12, 0, 2), "silverado": (15, 0, 4), "yaris": (14, 1, 6)
    }.items():
        prior = REPLAY["cases"][name]
        coverage = COVERAGE["cases"][name]
        assert coverage["selection_hash"] == prior["g03"]["selection_sha256"]
        assert coverage["selection_count"] == prior["g03"]["selected"] == selected
        assert coverage["orientation_rows_referencing_selection"] == 0
        omitted = coverage["omitted"]
        assert all(not value["exceptional_rows"] for value in omitted.values())
        for kind in ("*ELEMENT_BEAM", "*ELEMENT_DISCRETE"):
            row = omitted[kind]
            assert row["rows"] == prior["p12"]["counts"][kind]
            assert row["dangling_part_refs"] == 0 and row["endpoint_nodes"] > 0
            count = hits if kind == "*ELEMENT_DISCRETE" else 0
            assert row["selected_node_hits"] == count
            assert row["additional_node_part_links"] == row["additional_node_material_links"] == 3 * count
        assert omitted["*ELEMENT_MASS"]["selected_node_hits"] == mass_hits
    assert COVERAGE["cases"]["econoline"]["omitted"]["*ELEMENT_SEATBELT_ACCELEROMETER"]["selected_node_hits"] == 5
    assert COVERAGE["cases"]["silverado"]["omitted"]["*ELEMENT_MASS_PART"]["rows"] == 79
