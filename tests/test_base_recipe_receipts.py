"""Check the portable A08 base receipts without a native installation."""

import hashlib
import json
from collections import Counter
from pathlib import Path

from ls_prepost_mcp.automation.recipes import ROOT, load_recipe

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/a08-base-recheck"
RECEIPT = EVIDENCE / "observations.json"
NAMES = {"box_mesh", "translate_nodes", "node_coordinates", "snapshot", "model_inventory"}
VERSIONS = {f"4.{n}.0.1" for n in range(10, 14)}
CONFLICT = {"4.10.0.1", "4.11.0.1"}
CSV = "node_coordinates"


def lf_digest(path):
    return hashlib.sha256(path.read_text(encoding="utf8").encode()).hexdigest()


def test_old_and_revised_native_runs_remain_separate():
    assert lf_digest(RECEIPT) == "033d38c769de060dcfb5b925e8261d011b317e5737f5bea00000ec336d685dc8"
    receipt = json.loads(RECEIPT.read_bytes())
    original, updated = receipt["original"], receipt["coordinates"]
    assert original["definitions"][CSV]["template_lf_sha256"] != updated["definitions"][CSV]["template_lf_sha256"]
    assert set(original["definitions"]) == NAMES and set(updated["definitions"]) == {CSV}
    jobs = []
    for batch, revised in [(original, False), (updated, True)]:
        assert len(batch["runs"]) == 4
        assert {run["file_version"] for run in batch["runs"]} == VERSIONS
        for run in batch["runs"]:
            version = run["file_version"]
            assert run["product_version"] == version
            assert run["resource_conflict"] is (version in CONFLICT)
            assert run["fixed_file_version"] == ("4.9.0.1" if version in CONFLICT else version)
            assert run["actual_git_head"] == (None if revised else "6101b1989e563b864760452e253db94e09db0b39")
            assert run["working_tree_dirty"] is (None if revised else False)
            bad_csv = not revised and version in {"4.11.0.1", "4.12.0.1"}
            assert run["exit_status"] == int(bad_csv)
            expected = Counter((name, mode) for name in batch["definitions"] for mode in ("c", "runc"))
            if not revised:
                expected["box_mesh", "c"] += 1
            assert Counter((r["recipe"], r["mode"]) for r in run["rows"]) == expected
            for row in run["rows"]:
                jobs.append(row["job_id"])
                name, mode = row["recipe"], row["mode"]
                assert row["input_sha256"] == (None if name == "box_mesh" else receipt["fixture"]["input.k"])
                if name == "snapshot" and mode == "runc" or name == CSV and bad_csv:
                    assert row["status"] == "failed" and not row["completion_file"] and not row["output_file"]
                    assert row["pytest_status"] == ("evidence_only" if mode == "runc" else "failed")
                    assert row["returncode"] == (3221225725 if name == "snapshot" else 3221226356)
                    assert "artifact" not in row
                    continue
                assert row["status"] == "succeeded" and row["pytest_status"] == "passed"
                assert row["returncode"] == 0 and not row["timed_out"] and not row["diagnostic_count"]
                assert row["artifact"]["size"] > 0
                if name == CSV:
                    assert row["checks"] == {"rows": 8, "fields": ["id", "x", "y", "z", "sum"]}
                if "reopen" in row:
                    other = row["reopen"]
                    jobs.append(other["job_id"])
                    assert name in {"box_mesh", "translate_nodes"} and other["mode"] == "c"
                    assert other["input_sha256"] == row["artifact"]["sha256"]
                    assert other["returncode"] == 0 and other["counts"] == row["counts"]
    assert len(jobs) == len(set(jobs)) == 68


def test_base_mode_claims_follow_current_templates_and_exact_versions():
    receipt = json.loads(RECEIPT.read_bytes())
    extra = json.loads((EVIDENCE.parent / "a08-414/observations.json").read_bytes())
    for name in NAMES:
        batch = receipt["coordinates" if name == CSV else "original"]
        spec, _, path, _ = load_recipe(ROOT / name / "recipe.yaml")
        assert lf_digest(path.parent / spec.template) == batch["definitions"][name]["template_lf_sha256"]
        for key, mode in (("c_nographics", "c"), ("runc", "runc")):
            entry = spec.execution_modes[key]
            assert entry["evidence"] == "docs/decisions/evidence/a08-base-recheck/report.md"
            expected = {}
            for run in batch["runs"]:
                (row,) = [r for r in run["rows"] if r["recipe"] == name and r["mode"] == mode
                          and r["case"] != "test_box_recipe_uses_supplied_dimensions"]
                expected[run["file_version"]] = "verified" if row["status"] == "succeeded" else "failed"
            if name != CSV:
                expected["4.13.4"] = "failed" if mode == "runc" and name == "snapshot" else "verified"
                expected["4.10.1"] = "failed" if mode == "runc" and name != "box_mesh" else "verified"
            if mode == "c":
                observed = extra["recipes"][name]
                assert observed["l2_status"] == "passed" and observed["positive"]["mode"] == mode
                assert observed["positive"]["returncode"] == 0 and "runc" not in observed
                expected[extra["version"]] = "verified"
            assert entry["by_version"] == expected
            states = set(expected.values())
            assert entry["status"] == (states.pop() if len(states) == 1 else "unverified")
            if mode == "c":
                assert set(spec.versions_verified) == {v for v, state in expected.items() if state == "verified"}
