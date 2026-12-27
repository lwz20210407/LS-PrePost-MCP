"""P09. Check each direct check_model call against a separate run_recipe invocation."""

import json
import re
from datetime import datetime

from tests.recipe_replay_identity import check_discovery_delta
from tests.test_model_audit_receipts import ARCHIVE, LATEST, PINS, REPLAY, check_program, digest

ENTRY = REPLAY.parents[1] / "p09-model-audit-t1-replay" / "entry.json"
DIRECT = json.loads(ENTRY.read_bytes())


def test_direct_call_has_its_own_measured_entry_and_keyword_check_sources():
    assert digest(ENTRY) == "99474ccfd5900a5444209c671965fd43862cd17f91b12f1ec2d106d0f1649d25"
    assert not re.search(rb"(?<!\w)[A-Za-z]:[\\/]|\\\\|/Users/|/home/", ENTRY.read_bytes())
    assert DIRECT["mode"] == "p09t1" and LATEST["mode"] == "p09t2"
    assert DIRECT["driver"] == LATEST["driver"] and DIRECT["probe"] != LATEST["probe"]
    for key in ("schema", "task", "head", "tree", "snapshot", "file_count", "dirty", "previous_sha256_lf",
                "plan", "source_url", "source_sha256", "read_only", "originals_unchanged", "solver_run"):
        assert DIRECT[key] == LATEST[key]
    assert DIRECT["read_only"] is DIRECT["originals_unchanged"] is True and DIRECT["solver_run"] is False
    files = DIRECT["source_files_lf"]
    assert len(files) == 18 and set(files) == set(LATEST["source_files_lf"]) | {
        "src/ls_prepost_mcp/automation/native_keyword_audit.py",
        "src/ls_prepost_mcp/native/recipes/keyword_check/template.cfile",
        "src/ls_prepost_mcp/native/recipes/keyword_check/recipe.yaml",
    }
    for path, checksum in files.items():
        check_discovery_delta(path, checksum, DIRECT["head"])
    assert LATEST["source_files_lf"].items() <= files.items()


def test_direct_and_recipe_use_separate_native_jobs_and_match_every_finding():
    historical = {row[key] for r in ARCHIVE["runs"] for row in r["cases"].values() for key in ("job_id", "prepared")}
    previous = {row["program"][key] for r in LATEST["runs"] for row in r["cases"].values()
                for key in ("job_id", "prepared")}
    lookup = {r["version"]: r for r in LATEST["runs"]}
    assert len(DIRECT["runs"]) == len(lookup) == 5
    assert {r["version"] for r in DIRECT["runs"]} == set(lookup)
    identified, = (r["cases"]["missing_node"] for r in ARCHIVE["runs"]
                   if r["file_version"] == "4.11.0.1" and r["validation"] == "passed")
    assert identified["job_id"] == "6950ec0b750248e494237571bec311f7"
    assert identified["report_sha256"] == "71fda4fbf0f93fb3e5c37368950ee36d2db7f2782bc924b3809645cc09babd56"
    ids, intervals, variants = set(), [], set()
    for run in DIRECT["runs"]:
        other = lookup[run["version"]]
        assert run["mode"] == "p09t1" and run["build"] == other["build"]
        assert run["config_sha256"] == other["config_sha256"]
        assert run["executable_sha256"] == other["executable_sha256"]
        for key in ("report", "log", "verified"):
            assert re.fullmatch("[0-9a-f]{64}", run[key]) and run[key] != other[key]
        assert run["exact_observation"] == {
            "mode": "exact", "tolerance": None, "count": 1, "pairs": [{"a": 1, "b": 70, "distance": 0.0}],
            "truncated": False,
        }
        assert list(run["cases"]) == list(other["cases"]) and set(run["cases"]) == set(PINS)
        for index, (name, row) in enumerate(run["cases"].items()):
            prior = other["cases"][name]
            profile = name if name in ("full", "compact") else ("full", "compact")[(index + int(run["build"])) % 2]
            assert row["profile"] == profile
            assert row.keys() == prior.keys()
            for key in ("source", "check", "counts", "complete", "caller_thresholds", "coverage_gaps",
                        "threshold_violations", "host_sha256"):
                assert row[key] == prior[key]
            if name == "missing_node" and run["build"] in ("410", "411"):
                variants.add(run["build"])
                assert row["check"] == "failed" and row["complete"] is False
                assert row["totals"] == identified["keyword_totals"] == dict(error=1, warning=0, unref=1, undefine=1)
                assert row["issues"] == identified["issues"] and row["input_uid"] == identified["job_id"]
                assert row["report_sha256"] == identified["report_sha256"] != prior["report_sha256"]
                assert prior["totals"]["error"] == 0
                assert [(item["entity"], item["entity_id"]) for item in row["issues"][:3]] == [
                    ("ELEMENT_SOLID", 1), ("NODE", 90), ("NODE_NODE", 19)]
            else:
                for key in ("totals", "report_sha256", "issues", "input_uid"):
                    assert row[key] == prior[key]
            assert row["coincident_nodes"] == dict(prior["coincident_nodes"], truncated=False)
            assert row["coincident_nodes"]["truncated"] is False
            assert row["source"] == PINS[name]
            for key in ("reply_sha256", "recipe_result_sha256"):
                assert re.fullmatch("[a-f0-9]{64}", row[key]) and row[key] != prior[key]
            program = row["program"]
            check_program(program, run, prior["program"], name)
            assert program["job_id"] == row["job"] and program["counts"] == row["counts"]
            for key in ("job_id", "prepared"):
                token = program[key]
                assert re.fullmatch("[0-9a-f]{32}", token) and token not in ids | previous | historical
                ids.add(token)
            intervals.append((datetime.fromisoformat(program["started_at"]), datetime.fromisoformat(program["finished_at"])))
    assert variants == {"410", "411"}
    times = sorted(intervals)
    assert len(ids) == 100 and len(times) == DIRECT["verified_job_count"] == 50
    assert all(a < b <= c < d for (a, b), (c, d) in zip(times, times[1:]))
