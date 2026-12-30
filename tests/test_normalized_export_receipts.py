"""D103 compares four native round trips with both earlier failed inputs and controls."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

from tests.test_long_export_receipts import DIRECTORY, measured_long_exports
from tests.test_long_set_selectors import HEADERS, expected

ROOT = Path(__file__).resolve().parents[1]
FLOW = "examples/workflows/checked_set_export.py"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def receipt():
    raw = (DIRECTORY / "normalized.json").read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == "92d079aff4935a4607a76427ad2a1860dc23595958461450a5c4eb560c8df510"
    record = json.loads(raw)
    assert record["head"] == "5701631a1d66aebdd7980012a422eeebccc0dfe4"
    assert record["snapshot"] == "a25ff4b79a09f7eae72dde0ef34a69ba72dcfe354307360d6215ece3af8ada5e"
    assert record["source_count"] == 1504 and record["solver"] is False
    assert record["version"] == "4.13.4"
    return record


def test_measured_copy_workflow_and_earlier_unmodified_control_are_distinct():
    before, after = measured_long_exports(), receipt()
    for field in ("version", "config", "executable"):
        assert before[field] == after[field]
    assert set(before["sources"]) == set(after["sources"]) == {
        FLOW, "examples/workflows/engineering_request.py", "tests/test_long_set_selectors.py",
        "src/ls_prepost_mcp/service.py", "src/ls_prepost_mcp/export_order.py",
    }
    assert after["sources"][FLOW] == "b6b462c2b13f354153431ae56f5b3c1ce585596d997ee1851727003475257899"
    changed = {k for k, v in before["sources"].items() if after["sources"][k] != v}
    assert changed == {FLOW}
    for proof in (before, after):
        for path, token in proof["sources"].items():
            raw = subprocess.check_output(["git", "show", proof["head"] + ":" + path], cwd=ROOT, timeout=15)
            assert sha(raw) == token


def test_opt_in_copy_replays_the_failed_deck_and_preserves_order_across_two_exports():
    before, after = measured_long_exports(), receipt()
    previous = {(c["profile"], c["header"]): c for c in before["cases"]}
    seen = {j["job"] for c in before["cases"] for j in c["jobs"]}
    assert len(previous) == 4 and len(seen) == 6
    assert sorted(c["profile"] for c in after["cases"]) == ["compact", "full"]
    assert len({c["request"] for c in after["cases"]}) == len({c["completed"] for c in after["cases"]}) == 2
    assert len({c["guard"] for c in after["cases"]}) == 1
    cards = sha(("\n".join(before["cards"]) + "\n").encode("ascii"))
    original, staged = map(expected, HEADERS)
    assert staged == original.replace(b"*KEYWORD_LONG", b"*KEYWORD LONG=Y", 1)
    for case in after["cases"]:
        first, second = (previous[case["profile"], header] for header in HEADERS)
        assert not first["accepted"] and second["accepted"] and case["accepted"] is True
        failed, = first["jobs"]
        assert failed["state"] == "failed" and (failed["node_zero"], failed["part_zero"]) == (24, 6)
        assert case["prior_failure"] == failed["job"] and case["prior_success"] == second["jobs"][0]["job"]
        assert case["controller"] == "e2e7d1252fb592b8323b2d339ae7e5afd9e84d082a1fa70326163a34b84ce9dc"
        assert case["original_job"] == first["original_job"] and case["header"] == first["header"]
        assert first["input"] == sha(original) and case["input"] == sha(staged) == second["input"]
        assert case["change"] == dict(original=HEADERS[0], staged=HEADERS[1],
                                      original_sha256=first["input"], staged_sha256=second["input"])
        for key in ("guard", "request", "completed"):
            assert re.fullmatch(r"[a-f0-9]{64}", case[key])
        token = case["input"]
        assert len(case["jobs"]) == 2
        for index, row in enumerate(case["jobs"]):
            assert re.fullmatch(r"[a-f0-9]{32}", row["job"]) and row["job"] not in seen
            seen.add(row["job"])
            for key in ("manifest", "messages", "output"):
                assert re.fullmatch(r"[a-f0-9]{64}", row[key])
            assert row["state"] == "succeeded" and row["node_zero"] == row["part_zero"] == 0
            assert row["input"] == token and row["cards_sha256"] == cards and row["size"] == 7331
            assert row["set_order"] == dict(
                status="unchanged", input_sha256=token, output_sha256=row["output"],
                input_sets=7, output_sets=7, differences=[], difference_count=0, card_order_changed=index == 0,
            )
            token = row["output"]
    assert len(seen) == 10
