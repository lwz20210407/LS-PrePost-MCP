"""P09.3 checks on the original mixed mesh with and without caller-specified limits."""
import hashlib
import json
import re
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/p09-coverage-audit"
TAGS = ("unknown", "none", "exceeded", "accepted", "missing", "no-mesh", "empty", "post")


def test_callers_control_quality_grading_on_the_mixed_mesh():
    raw = (FOLDER / "limits-d59.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "4ad6a125373af5810cc4a663b05c99f1b0385fd441ca86c9b364f0c6119fc2f0"
    record = json.loads(raw)
    assert record["head"] == "648be4db083f78f8b7304190093100e4593787ae"
    assert record["snapshot"] == "4cd698456e62e7d08a9dc6a5798407cd0c23349a9f89732956d5642c51e00e47"
    assert record["native"] is False
    calls = record["cases"]
    assert [(r["profile"], r["tag"]) for r in calls] == [(p, t) for p in ("full", "compact") for t in TAGS]
    assert {r["source"] for r in calls} == {"a6a443ab362e4d706810978e9b263e0db5b666a672a89fa9b2b4bb3ca0d779be"}
    assert all(re.fullmatch("[a-f0-9]{64}", r["receipt"]) for r in calls)
    assert [r["tag"] for r in record["summary"]] == list(TAGS)
    for test in record["summary"]:
        key = test["tag"]
        if key in ("unknown", "no-mesh"):
            assert test["status"] == "failed" and test["error"]["type"] == "ValueError"
            marker = "misspelled" if key == "unknown" else "include_mesh"
            assert marker in test["error"]["message"] and not test["complete"]
            assert test["limits"] is None and "area" not in test
            continue
        assert test["status"] == "succeeded" and test["objective"] == "passed"
        assert test["complete"] is (key != "missing")
        assert test["area"]["worst"] == [{"id": 501, "value": 1.0}]
        assert test["volume"]["worst"] == [{"id": 601, "value": 1 / 6}]
        assert test["counts"] == (2 if key == "exceeded" else 0)
        assert test["not_applied"] == (["length"] if key == "missing" else [])
        if key in ("none", "post", "empty", "missing"):
            assert test["limits"] == ("missing" if key == "missing" else "not_applicable")
            for metric in ("area", "volume"):
                assert not {"threshold", "failing", "failing_ids"}.intersection(test[metric])
        else:
            bad = key == "exceeded"
            assert test["limits"] == ("failed" if bad else "passed")
            assert test["parameters"]["thresholds"] == ({"area": 1.5, "volume": .5} if bad else {"area": 1, "volume": .1})
            for name, uid in (("area", 501), ("volume", 601)):
                assert test[name]["threshold"] == test["parameters"]["thresholds"][name]
                assert test[name]["failing"] == int(bad) and test[name]["failing_ids"] == ([uid] if bad else [])
