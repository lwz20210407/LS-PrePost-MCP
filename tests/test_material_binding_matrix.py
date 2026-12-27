"""Reconcile native Part bindings with the prior GUI readback on the same owned input."""

import json
import re
from datetime import datetime
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"


def test_material_binding_reopen_and_export_matrix():
    raw = (EVIDENCE / "p03-five-builds/evidence.json").read_text(encoding="utf8")
    assert not re.search(r"(?<!\w)[a-zA-Z]:[\\/]|/Users/|/home/|\\\\", raw)
    proof = json.loads(raw)
    old = json.loads((EVIDENCE / "p03-native-bindings/observations.json").read_bytes())
    assert proof["commit"] == "5dc6dfc0af9c0a57d125990c25d2ab9b83e2082b"
    assert proof["snapshot"] == "eed759cc13b0261e2d522091858df55c576ecc39222fec73ebcad1bde849e381"
    assert proof["working_tree_dirty"] is proof["solver_validated"] is False
    assert proof["units"] == old["units"] == "mm-t-s"
    assert len({r["reference"] for r in proof["recipes"]}) == 9
    assert proof["checked_records"] == old["checked_records"]
    cases = proof["runs"]
    assert [(r["version"], r["profile"], r["section_headers"], r["node_first"]) for r in cases] == [
        ("4.13.0.1", "full", 1, True), ("4.10.0.1", "full", 2, False), ("4.11.0.1", "compact", 2, True),
        ("4.12.0.1", "full", 2, True), ("4.14.0.1", "compact", 1, True)]
    assert len({r["tree"] for r in cases}) == 1
    assert len({r["export"] for r in cases}) == len({r["exe_sha256"] for r in cases}) == 5
    assert cases[0]["after_preamble"] == cases[-1]["after_preamble"]
    assert len({r["after_preamble"] for r in cases}) == 4
    jobs, times = [], []
    for case in cases:
        assert case["parts"] == old["checked_records"]["parts"] == [[1, 1, 1, 0], [2, 41, 31, 51]]
        assert case["sections"] == old["section_records"] == [[1, 1], [41, 1]]
        assert case["counts"] == dict(nodes=77, elements=24, states=1)
        assert len(case["edits"]) == 9 and len(case["native"]) == 3
        jobs.extend([*case["edits"], case["save"]])
        for item in case["native"]:
            assert re.fullmatch("[0-9a-f]{64}", item["manifest"]) and item["engine"] == "unverified"
            jobs.append(item["id"])
            times.append((datetime.fromisoformat(item["started"]), datetime.fromisoformat(item["ended"])))
    assert len(jobs) == len(set(jobs)) == 65
    assert len(times) == 15 and all(a < b for a, b in times)
    assert all(a[1] <= b[0] for a, b in zip(times, times[1:]))
