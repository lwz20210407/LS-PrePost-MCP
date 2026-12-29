"""Reproduce the two P09 review objections independently of native job counts."""
import hashlib
import json
import re
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/p09-coverage-audit"
TAGS = ("clean", "same", "split", "signed", "tiny", "tolerance", "mixed")


def test_duplicate_definitions_and_coverage_on_both_stdio_profiles():
    raw = (FOLDER / "duplicates-d59.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "7c9a5caca4f7e7580df5c30c1bd41b88f34564bdf9f0ca9100c50fef25e027e2"
    audit = json.loads(raw)
    assert audit["head"] == "648be4db083f78f8b7304190093100e4593787ae"
    assert audit["snapshot"] == "4cd698456e62e7d08a9dc6a5798407cd0c23349a9f89732956d5642c51e00e47"
    assert audit["native"] is False
    calls = audit["calls"]
    assert [(r["profile"], r["case"]) for r in calls] == [(p, t) for p in ("full", "compact") for t in TAGS]
    assert all(re.fullmatch("[0-9a-f]{64}", r["receipt"]) for r in calls)
    cases = audit["summary"]
    assert tuple(cases) == TAGS
    for tag, row in cases.items():
        checks = row["checks"]
        pair = row["coincident"]
        duplicate = tag in ("same", "split")
        assert row["duplicates"] == int(duplicate)
        assert row["ok"] is (not duplicate)
        assert row["complete"] is (not duplicate and tag != "tiny")
        assert checks["objective_defects"] == ("failed" if duplicate else "passed")
        assert checks["quality_coverage"] == ("missing" if duplicate else "passed")
        if duplicate:
            assert row["duplicate_node"] == 1
            assert row["sites"] == [3, 11 if tag == "same" else 12]
            assert "incomplete host operation" in row["recipe"]
            assert "Duplicate node IDs" in pair["reason"]
        else:
            assert row["recipe"] == pair
        if duplicate or tag == "tiny":
            assert checks["coincident_nodes"] == "missing"
            assert pair["mode"] == "unchecked" and pair["count"] is None and not pair["pairs"]
            if tag == "tiny":
                assert pair["tolerance"] == 1e-30 and "grid range" in pair["reason"]
            continue
        assert checks["coincident_nodes"] == ("passed" if tag == "clean" else "failed")
        assert pair["mode"] == ("within_tolerance" if tag == "tolerance" else "exact")
        if tag == "tolerance":
            assert pair["tolerance"] == 1e-6
        expected = [] if tag == "clean" else [(301, 701)] if tag == "mixed" else [(1, 91), (1, 92), (91, 92)]
        assert pair["count"] == len(expected) and not pair["truncated"]
        assert [(p["a"], p["b"], p["distance"]) for p in pair["pairs"]] == [(a, b, 0) for a, b in expected]


def test_each_native_report_locates_injected_entities_and_clean_controls():
    targets = {
        "unused": {("unused_definition", 901)},
        "missing_material": {("dangling_references", 902)},
        "duplicate_material": {("duplicate_ids", 1)},
        "missing_node": {("dangling_references", 90), ("solids_with_undefined_nodes", 1)},
        "inverted": {("inverted_or_degenerate_hexahedra", 1)},
        "coincident": {("coincident_nodes", 1)},
        "stretched": {("threshold_exceeded", 5)},
        "compact": {("threshold_exceeded", 501), ("threshold_exceeded", 601),
                    ("coincident_nodes", 301), ("unused_definition", 901)},
    }
    jobs = set()
    for name in ("entry", "recipes"):
        audit = json.loads((FOLDER / f"{name}.json").read_bytes())
        assert audit["head"] == "b01da85d37537780e38dd9ed6b0ebbef50b1a003"
        assert [r["version"] for r in audit["runs"]] == [f"4.{i}.0.1" for i in range(10, 15)]
        for run in audit["runs"]:
            cases = run["cases"]
            assert set(cases) == set(targets) | {"full", "clean"}
            for key, row in cases.items():
                assert row["job"] not in jobs
                jobs.add(row["job"])
                issues = row["issues"]
                assert all(type(i["entity_id"]) is int and i["entity_id"] > 0 for i in issues)
                if key in targets:
                    assert row["check"] == "failed"
                    assert targets[key] <= {(i["kind"], i["entity_id"]) for i in issues}
                    if key in ("coincident", "compact"):
                        assert [i["other_id"] for i in issues if i["kind"] == "coincident_nodes"] == [
                            70 if key == "coincident" else 701
                        ]
                else:
                    assert row["complete"] and row["check"] == "passed" and not issues
                    assert row["totals"] == dict(error=0, warning=0, unref=0, undefine=0)
    assert len(jobs) == 100
