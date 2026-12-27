"""Keep the initial validation failure separate from successful replays and 4.13 GUI readback."""

import json
import re
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"


def test_two_native_exports_and_part_data_agree():
    raw = (EVIDENCE / "p03-native-bindings/observations.json").read_text(encoding="utf8")
    assert not re.search(r"(?<!\w)[a-zA-Z]:[\\/]|/Users/|/home/|\\\\", raw)
    data = json.loads(raw)
    assert data["task"] == "P03" and data["units"] == "mm-t-s" and data["solver_validated"] is False
    before, after = [data["sources"][k] for k in ("initial", "rerun")]
    assert before["working_tree_dirty"] is after["working_tree_dirty"] is True
    assert before["git_tree"] != after["git_tree"]
    assert [name for name in before["lf_sha256"] if before["lf_sha256"][name] != after["lf_sha256"][name]] == [
        "examples/workflows/material_bindings.py"]
    records = data["checked_records"]
    assert records["parts"] == [[1, 1, 1, 0], [2, 41, 31, 51]]
    rows = records["cards"]
    assert len(rows) == data["material_eos_section_headings"] + 1 == 14
    assert sum(len(r["fields"]) for r in rows) == data["verified_fields"] == 63
    assert [[r["id"], r["fields"]["elform"]] for r in rows if r["key"] == "secid"] == data["section_records"]
    assert data["section_records"] == [[1, 1], [41, 1]]
    assert len({(r["key"], r["id"]) for r in rows}) == len(rows)
    jobs = set()
    runs = data["runs"]
    assert [(r["profile"], r["rerun"]["file_version"]) for r in runs] == [
        ("full", "4.13.0.1"), ("compact", "4.14.0.1")]
    for run in runs:
        old, new, recipes = run["initial"], run["rerun"], run["host_recipes"]
        assert old["file_version"] == new["file_version"]
        assert old["executable_sha256_post_run"] == new["executable_sha256_post_run"]
        assert old["report_created"] is False and old["checked_again_offline"] is True
        assert "Unexpected number" in old["error"] and "error" not in new
        assert len({r["reference"] for r in recipes}) == 9
        assert all(re.fullmatch(r"model:[a-z0-9-]+@[0-9a-f]{64}", r["reference"]) for r in recipes)
        assert old["saved_sha256"] == new["saved_sha256"] == recipes[-1]["sha256"]
        for stage in (old, new):
            assert stage["counts"] == dict(nodes=77, elements=24, states=1)
            assert stage["part_ids"] == [1, 2] and stage["raw_reopen"] is True
            assert [p["phase"] for p in stage["processes"]] == ["before_save", "after_reopen", "export"]
            for p in stage["processes"]:
                assert p["exit"] == 0 and p["status"] == "succeeded" and p["engine_status"] == "unverified"
                assert p["input_sha256"] == stage["saved_sha256"]
                assert not p["diagnostics"] and p["timed_out"] is p["graphics"] is p["input_config_modified"] is False
                jobs.add(p["job_id"])
    assert len(jobs) == 12
    panel = data["part_data"]
    assert panel["build"] == "4.13.4" and [r[1:5] for r in panel["rows"]] == records["parts"]
    assert [r[6:8] for r in panel["rows"]] == [[16, 50], [8, 27]]
    pilot, shown, cleared = panel["runs"]
    assert pilot["cwd_error"] == 267 and "selection" not in pilot
    assert shown["dialog_sha256"] == cleared["dialog_sha256"]
    assert shown["cleared_before_close"] is False and cleared["cleared_before_close"] is True
    for case in (shown, cleared):
        assert case["menu"] == ["FEM", "Model and Part", "Part Data"] and case["uia_field_values"] is False
        assert case["source_save_job"] == runs[0]["rerun"]["save_job"]
        assert case["input_files"] == {"impact.k": runs[0]["rerun"]["saved_sha256"]}
        assert case["selection"] == dict(show=1, total=2, selected=2, mode="Show", button="All")
        assert case["observed"]["part_ids"] == [1, 2] and case["unregistered_pointer_messages"] == 1
        assert case["owner_matched"] is case["source_unchanged"] is case["preferences_unchanged"] is True
        assert case["exit_code"] == 0 and case["cwd_error"] is None
