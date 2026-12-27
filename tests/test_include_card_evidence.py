"""Reconcile the two raw-reopen series without installing the application or downloading a model."""

import json
import re
from pathlib import Path

PROOFS = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"


def test_public_include_edit_native_observations():
    raw = (PROOFS / "p02-include-cards/observations.json").read_text(encoding="utf8")
    assert not re.search(r"(?<!\w)[a-zA-Z]:[\\/]|/Users/|/home/|\\\\", raw)
    proof = json.loads(raw)
    assert proof["task"] == "P02" and proof["corpus"] == "include_contact"
    prior = json.loads((PROOFS / "p01-contact/geometry.json").read_bytes())
    assert proof["input_files"] == {item["file"]: item["sha256"] for item in prior["inputs"]}
    assert proof["source"]["working_tree_dirty"] is True
    assert proof["sigy_gpa"] == [.18, .19] and proof["columns"] == [41, 50]
    assert proof["inserted"] == dict(mid=901, ro=7.85e-6, e=210., pr=.3)
    assert [(p["token"], p["source"], p["value"]) for p in proof["parameters"]] == [
        ("&tEnd", "5.0", 5.), ("&dtPlot", "TEnd/100.0", 5./100.)]
    assert proof["native_material_fields_verified"] is proof["solver_validated"] is False
    runs = proof["runs"]
    assert [(r["profile"], r["version"]) for r in runs] == [("full", "4.13.0.1"), ("compact", "4.14.0.1")]
    jobs, trees = [], []
    for run in runs:
        edits = run["edits"]
        assert [(r["operation"], r["line"]) for r in edits] == [("set", 159), ("insert", 157), ("delete", 157)]
        assert all(r["unchanged_files"] == 3 for r in edits)
        initial, inserted, restored = [r["target_sha256"] for r in edits]
        assert initial == restored and len({initial, inserted, proof["input_files"][proof["target"]]}) == 3
        bad = run["rejected"]
        assert bad["dangling"] == dict(kind="material", id=10, keyword="*PART", field="mid", row=10,
                                        file="bolted_connection_a.k", line=153)
        assert bad["status"] == "failed" and bad["artifacts"] == 0 and bad["published_deck"] is False
        jobs.extend([*edits, bad, *run["saves"]])
        for edit, save in zip(edits[1:], run["saves"], strict=True):
            assert save["target_sha256"] == edit["target_sha256"] and save["operation"] == edit["operation"]
            assert save["raw_reopen"] is True and save["counts"] == dict(nodes=1946, elements=1341, states=1)
            assert save["part_ids"] == [10, 20, 100]
            rows = save["processes"]
            assert [p["phase"] for p in rows] == ["before_save", "after_reopen"]
            for p in rows:
                assert p["status"] == "succeeded" and p["engine_status"] == "unverified" and p["exit"] == 0
                assert p["graphics"] is p["timed_out"] is p["input_config_modified"] is False
                assert p["diagnostics"] == [] and p["input_sha256"] == proof["input_files"]["mainboltaexpl.k"]
            jobs.extend(rows)
        trees.append([s["tree_sha256"] for s in run["saves"]])
    assert trees[0] == trees[1] and len(set(trees[0])) == 2
    assert len({j["job_id"] for j in jobs}) == len({j["manifest_sha256"] for j in jobs}) == 20
    assert all(re.fullmatch(r"[0-9a-f]{64}", j["manifest_sha256"]) for j in jobs)
