"""P10 evidence invariants without external model files or native software."""

import json
from pathlib import Path

from examples.workflows import output_databases as db
from examples.workflows.surface_sets import digest


def test_all_34_options_reached_both_native_exports_with_explicit_diagnostics():
    root = Path(__file__).parents[1] / "docs/decisions/evidence/p10-ascii-native"
    record = json.loads((root / "observations.json").read_bytes())
    assert record["original_sha256"] == db.SOURCE and record["solver_run"] is False
    assert record["parameters"] == db.parameters("mm-t-s") and record["recipe_reference"].startswith(db.BUNDLE + "@")
    assert len(record["parameters"]["ascii"]["names"]) == 34
    assert set(record["original_fields"]) == db.EXISTING
    assert record["updated"] == 5 and record["inserted"] == 34 and record["controls_and_databases"] == 39
    host, out = record["host"], record["native_export"]
    assert host["checked_fields"] == out["checked_fields"] == 74
    assert host["field_sha256"] == out["field_sha256"] == digest(sorted(db.expected_fields().items()))
    assert host["changed_coordinates"] == 0 and out["changed_coordinates"] == 940
    assert 5.85e-5 < out["max_coordinate_error"] < 5.87e-5
    before, after = host["auxiliary"], out["auxiliary"]
    assert before["parts"] == after["parts"] == [[4, 1, 1], [5, 2, 2]]
    assert before["section_rows"] == after["section_rows"]
    assert before["implicit_fields_sha256"] == after["implicit_fields_sha256"]
    assert before["kssize"] is None and after["kssize"] == 10.
    assert not before["ast_reference_summary"]["unchecked_blocks"]
    assert after["ast_reference_summary"]["unchecked_blocks"] == {"*SECTION_SOLID": 1, "*CONTROL_IMPLICIT_SOLUTION": 1}
    assert after["independently_checked_section_links"] == [
        ["section", 1, "*PART", "secid", 4], ["section", 2, "*PART", "secid", 5],
    ]
    ids = []
    assert len(record["strict_runs"]) == len(record["runs"]) == 2
    for n, (failure, rerun) in enumerate(zip(record["strict_runs"], record["runs"], strict=True)):
        assert failure["status"] == "strict_comparison_rejected"
        assert rerun["profile"] == ("full", "compact")[n]
        assert rerun["status"] == "native_export_with_precision_change"
        for run in (failure, rerun):
            result = run["native"]
            assert result["file_version"] == ("4.13.0.1", "4.14.0.1")[n]
            assert run["fields"] == 74 and result["raw_reopen"]
            assert result["counts"] == dict(nodes=440, elements=252, states=1)
            assert result["part_ids"] == [4, 5] and result["saved_sha256"] == record["edited_sha256"]
            assert [p["phase"] for p in result["processes"]] == ["before_save", "after_reopen", "export"]
            ids.extend((run["recipe_job"], result["save_job"]))
            for p in result["processes"]:
                assert p["exit"] == 0 and not p["timed_out"] and not p["graphics"] and not p["diagnostics"]
                assert p["status"] == "succeeded" and p["engine_status"] == "unverified"
                assert p["input_sha256"] == result["saved_sha256"] and not p["input_config_modified"]
                ids.append(p["job_id"])
    assert len(ids) == len(set(ids)) == 20
