"""P09 actual missing-corner reruns. The other 90 rows retain their original measurement identity."""
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"
FOLDER = EVIDENCE / "p09-coverage-audit"
PIN = "1875b97360066c17672df7e1c3de0dd156d198cbc345c2c5b5139aab15161b81"
HOST = "7f3fef6766447e05dcff67c4b3456bef8d44c87fa2de98419343e7ac3a7aac9c"


def read(filename, expected):
    raw = (FOLDER / filename).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == expected
    return json.loads(raw)


def test_ungraded_corner_two_mcp_entries_retain_real_native_findings_on_five_builds():
    record = read("missing-node.json", "faba56bd5de8b1f17acdfe34620baa0f5219b4ab597442ddcb8b49ed6b841088")
    review = read("quality-replay.json", "bef4c7a50d88db6555c643784ba8d9c9c1f30e221d91f8a8f3062ef28962ba13")
    assert record["task"] == "P09" and record["schema"] == 1
    assert record["source"] == review["coverage_source"]
    assert record["source"]["head"] == "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd"
    assert record["plan"] == "ba9205a7b46cd21b94fac2e6f6337416f5f2ed95bceed9fbe595ec4bf0ff941b"
    assert record["host_sha256"] == HOST and record["model"] == PIN
    assert record["read_only"] is True and record["solver_run"] is False
    assert record["initial_host"] == {
        "t1": "ab5aeb232c2d81eea011616f39423f1b2129ad706e284e8e7c5aadbe30875944",
        "t2": "1056a7f03b5394273a288678a858e34d48c495bd80182aeede0c820fdb2a6bc1",
    }
    assert record["options"] == {"thresholds": {"aspect_ratio": 1.5}, "coincident_tolerance": 1e-6}
    assert record["previous"] == {
        "t1": "871e03385e6c430bc33311ccb4274d66285294b0dcefbe67b66dc6236cec6fca",
        "t2": "2945d35f44dc19ea358aebf07ea4cf001bf3b07498541c2fafc48e35e3a05bb6",
    }
    original, past = {}, set()
    for role, path in (("t1", "entry.json"), ("t2", "recipes.json")):
        for group in read(path, record["previous"][role])["runs"]:
            assert group["mode"] == "p09" + role
            original[group["mode"], group["version"]] = group
            for case in group["cases"].values():
                past.update((case["program"]["job_id"], case["program"]["prepared"]))
    assert len(original) == 10 and len(past) == 200
    boundary = {r["mode"]: r for r in review["rows"] if r["name"] == "missing_node"}
    earlier = json.loads((EVIDENCE / "p09-model-audit/recipes.json").read_bytes())
    library = {r["file_version"]: r["cases"]["missing_node"] for r in earlier["runs"] if r["validation"] == "passed"}
    versions = {f"4.{v}.0.1" for v in range(10, 15)}
    assert set(library) == versions
    expected = {(mode, version) for version in versions for mode in ("p09t1", "p09t2")}
    assert set(original) == expected and len(record["measured"]) == 10
    jobs, times = set(), []
    for row in record["measured"]:
        key = mode, version = row["mode"], row["version"]
        expected.remove(key)
        reference = original[key]
        prev = reference["cases"]["missing_node"]
        assert row["build"] == reference["build"] and row["profile"] == prev["profile"]
        assert row["config_sha256"] == reference["config_sha256"]
        assert row["source"] == prev["source"] == PIN and row["host_sha256"] == boundary[mode]["host"] == HOST
        assert row["check"] == prev["check"] == "failed" and row["complete"] is False
        assert row["unresolved_node"] == 90
        assert row["host_coverage"] == {
            "complete": False,
            "not_evaluated": [{
                "keyword": "*ELEMENT_SOLID", "count": 1, "ids": [1], "ids_truncated": False,
                "reason": "undefined node references",
            }],
            "thresholds_incomplete": ["aspect_ratio"],
        }
        assert row["caller_thresholds"] == {"aspect_ratio": 1.5} and row["threshold_violations"] == 0
        assert row["coverage_gaps"] == ["Incomplete keyword or mesh coverage", *prev["coverage_gaps"]]
        assert row["coincident_nodes"] == prev["coincident_nodes"]
        assert row["checks"] == dict(prev["checks"], quality_coverage="missing", caller_quality_limits="missing")
        assert row["checks"]["audit_coverage"] == "missing" and row["checks"]["keyword_findings"] == "failed"
        for name, value in boundary[mode]["checks"].items():
            assert row["checks"][name] == value
        # Two distinct reports exist for the absent corner on early builds. Match the exact recorded variant.
        prior = library[version]
        if row["report_sha256"] != prior["report_sha256"]:
            assert version in {"4.10.0.1", "4.11.0.1", "4.12.0.1"}
            prior = next(library[f"4.{v}.0.1"] for v in range(10, 14)
                         if library[f"4.{v}.0.1"]["report_sha256"] == row["report_sha256"])
        assert row["input_uid"] == prior["job_id"]
        assert row["totals"] == prior["keyword_totals"] and row["issues"] == prior["issues"]
        assert row["totals"]["undefine"] == row["totals"]["unref"] == 1
        for name in ("receipt", "reply_sha256", "recipe_result_sha256", "host_reply_sha256", "request"):
            assert re.fullmatch("[0-9a-f]{64}", row[name])
        program = row["program"]
        assert program["model_sha256"] == PIN
        assert program["counts"] == row["counts"] == {"nodes": 24, "elements": 5, "states": 1}
        assert program["program_sha256"] == prev["program"]["program_sha256"]
        assert program["executable_sha256"] == reference["executable_sha256"]
        assert program["file_version"] == version and program["runtime_verified"] is False
        assert program["resource_conflict"] is (version in ("4.10.0.1", "4.11.0.1"))
        assert program["fixed_file_version"] == ("4.9.0.1" if program["resource_conflict"] else version)
        assert program["engine_status"] == "unverified" and program["returncode"] == 0
        assert program["process_id"] > 0 and program["isolation"] == "windows_job"
        assert program["launch_mode"] == "c" and program["timed_out"] is False
        assert program["graphics"] is program["source_modified"] is False
        for name in ("manifest_sha256", "native_log_sha256", "command_echo_sha256"):
            assert re.fullmatch("[0-9a-f]{64}", program[name])
        for name in ("job_id", "prepared"):
            token = program[name]
            assert re.fullmatch("[0-9a-f]{32}", token) and token not in past and token not in jobs
            jobs.add(token)
        times.append((datetime.fromisoformat(program["started_at"]), datetime.fromisoformat(program["finished_at"])))
    assert len(jobs) == 20 and not expected
    assert all(a < b <= c < d for (a, b), (c, d) in zip(sorted(times), sorted(times)[1:]))
