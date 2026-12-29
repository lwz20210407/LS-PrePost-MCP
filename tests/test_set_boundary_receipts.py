"""Join the direct MCP requests to the exact P05 saved and staged models, without assigning new native work."""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
FILE = EV / "p05-boundary-readback/stdio-d74.json"
NATIVE = EV / "include-transform-source-refresh/p05-boundary-control-fields/evidence.json"
DATA = json.loads(FILE.read_bytes())
CASES = DATA["checks"]


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_actual_stdio_requests_use_distinct_jobs_and_the_captured_test_code():
    assert digest(FILE) == "ca475aa80646defc420983346787178a48c67e63de6c1ae0528c792c27cd2e72"
    assert DATA["scope"] == ["P04", "P05"] and DATA["transport"] == "stdio"
    assert not any(DATA[k] for k in ("native", "solver", "dirty", "acceptance_changed"))
    assert DATA["test"] == digest(ROOT / "tests/test_set_boundary_transport.py")
    assert DATA["source_count"] == 1367 and DATA["head"] == "5e3412a86e86a682b83b30334c798104d2e32ad5"
    assert set(DATA["profiles"]) == {"full", "compact"}
    seen = set()
    for profile in DATA["profiles"].values():
        records = profile["records"]
        assert records.keys() == CASES.keys() and len(CASES) == 32
        for name, item in records.items():
            assert ("job" in item) == ("manifest" in item) == (CASES[name]["op"] != "check_model")
            for field in item.keys() - {"job"}:
                assert re.fullmatch("[a-f0-9]{64}", item[field])
            if "job" in item:
                assert re.fullmatch("[a-f0-9]{32}", item["job"]) and item["job"] not in seen
                seen.add(item["job"])
    assert len(seen) == 42
    assert DATA["profiles"]["full"]["sets"] == DATA["profiles"]["compact"]["sets"]
    assert sum(c["status"] == "failed" for c in CASES.values()) == 15
    for name in ("raw-unit", "mixed-units", "omitted-units"):
        assert CASES[name]["status"] == "failed" and "unit" in CASES[name]["detail"]
    assert CASES["mixed-units"]["failed_edit"] == 1 and CASES["raw-declared"]["status"] == "succeeded"


def test_sampled_faces_preserve_the_chosen_orientation_and_invalid_direction_is_rejected():
    sets = [CASES[k] for k in ("plane", "box", "explicit")]
    assert len({item["output"] for item in sets}) == 1 and len({item["edits"] for item in sets}) == 3
    assert DATA["cases"]["members"] == [[8 * i + j for j in (5, 8, 7, 6)] for i in range(25)]
    indices = DATA["cases"]["indices"]
    assert len(indices) == len(set(indices)) == 20 and set(indices) < set(range(25))
    assert "nonzero" in CASES["zero-direction"]["detail"]
    assert "direction angle" in CASES["wrong-angle"]["detail"]
    assert "distinct" in CASES["same-corner"]["detail"]
    assert "resolved assembly IDs" in CASES["offset"]["detail"]
    assert CASES["long-sets"]["status"] == "succeeded"


def test_malformed_load_definitions_remain_incomplete_even_with_no_evaluated_defect():
    checks = {k: row for k, row in CASES.items() if row.get("complete") is False}
    assert len(checks) == 10
    for item in checks.values():
        assert item["op"] == "check_model" and item["ok"] and item["issues"]
    assert {issue["field"] for item in checks.values() for issue in item["issues"]} == {"lcid", "ssid", "styp", "points"}
    for name in ("negative-pressure", "negative-non-reflecting"):
        assert "positive" in CASES[name]["detail"] and CASES[name]["status"] == "failed"
    for name in ("descending", "duplicate-time"):
        assert "strictly increasing" in CASES[name]["detail"]


def test_both_stdio_profiles_and_both_native_versions_agree_on_the_boundary_input():
    assert digest(NATIVE) == DATA["native_receipt"]
    evidence = json.loads(NATIVE.read_bytes())
    assert evidence["actual_git_revision"] == DATA["head"] and evidence["source_snapshot_sha256"] == DATA["snapshot"]
    actual = CASES["nine-boundaries"]["output"]
    assert CASES["nine-check"]["model"] == actual and CASES["nine-check"]["complete"] and CASES["nine-check"]["ok"]
    runs = evidence["native_captures"]
    assert [run["profile"]["version"] for run in runs] == ["4.13", "4.10"]
    for run in runs:
        assert run["saved_sha256"] == run["staged_input_sha256"] == actual
        assert run["status"] == "passed" and run["boundary_count"] == 9 and len(run["processes"]) == 3
        assert len(run["strict_card_differences"]) == 59 and run["semantic_differences"] == []
        for key in ("source_definition_projection", "native_definition_projection"):
            projection = run[key]
            assert projection["curves"]["701"]["points"] == [[0, 0], [0.5, 0.5], [1, 1]]
            assert projection["curves"]["702"]["points"] == [[0, 0], [1, 2]]
            controls = projection["boundaries"]
            assert [controls[k]["lcid"] for k in ("*BOUNDARY_PRESCRIBED_MOTION_RIGID", "*LOAD_NODE_SET",
                                                  "*LOAD_BODY_Z", "*LOAD_SEGMENT_SET")] == [701, 701, 701, 702]
