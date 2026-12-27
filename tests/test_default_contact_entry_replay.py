"""D35f. Tie both default Contact Check routes to the numbered and EROSOP observations."""

import json
from datetime import datetime

from tests.test_contact_default_replay import DEFAULTS, NUMBERED, check_serial_replay
from tests.test_contact_endpoint_receipts import DATA, IDENTIFIED, IDENTIFIED_FILE, LATEST, job_ids, lf, sha

ENTRY_FILE = IDENTIFIED_FILE.with_name("entry.json")
ENTRY = json.loads(ENTRY_FILE.read_bytes())


def test_default_entry_uses_the_same_input_as_the_recipe_in_the_opposite_profile():
    assert sha(lf(ENTRY_FILE)) == "6e7a7c6fccc5e1a0eb8aba80f562cf34b9b18eaef40e883477407e178ef5f1ee"
    assert ENTRY["mode"] == "t1"
    for other in (DEFAULTS, NUMBERED):
        assert set(ENTRY) == set(other)
        assert {k for k in ENTRY if ENTRY[k] != other[k]} == {"mode", "versions", "runs"}
    assert all(v["raw_files"] == 469 for v in ENTRY["versions"].values())
    assert all("declared_rows" in r[s] for r in ENTRY["runs"] for s in ("gap", "overlap"))
    check_serial_replay(ENTRY, DEFAULTS, "check_model")
    for older in (DATA, LATEST, IDENTIFIED):
        assert job_ids(ENTRY["runs"]).isdisjoint(job_ids(older["runs"]))


def test_explicit_cid_and_erosop_keep_the_same_directions_as_both_default_routes():
    records = (ENTRY, DEFAULTS, NUMBERED)
    intervals = []
    seen = set()
    for doc in records:
        runs = doc["runs"]
        ids = job_ids(runs)
        assert len(ids) == 225 and not (ids & seen)
        seen.update(ids)
        for row in runs:
            for stage in ("gap", "overlap"):
                for step in row[stage]["steps"]:
                    intervals.append((datetime.fromisoformat(step["started_at"]),
                                      datetime.fromisoformat(step["finished_at"])))
    assert len(intervals) == 225 and len(seen) == 675
    intervals.sort()
    assert all(a < b <= c < d for (a, b), (c, d) in zip(intervals, intervals[1:]))
    defaults = {(r["file_version"], r["recipe"]): r for r in ENTRY["runs"]}
    for row in NUMBERED["runs"]:
        reference = defaults[row["file_version"], row["recipe"]]
        assert row["profile"] == reference["profile"] and row["parameters"] == reference["parameters"]
        for stage in ("gap", "overlap"):
            current, previous = row[stage], reference[stage]
            assert current["model_sha256"] != previous["model_sha256"]
            assert current["contact_id"] == (17 if row["identifier"] else None)
            assert current["erosop"] == (1 if row["erosop"] else None)
            for key in ("operation", "execution_accepted", "check_status", "command", "nodes", "report_sha256",
                        "host_coverage", "comparison_a_to_b", "comparison_b_to_a", "host_a_to_b", "host_b_to_a"):
                assert current[key] == previous[key]
            for step, old in zip(current["steps"], previous["steps"], strict=True):
                for name in ("program_sha256", "phase", "count", "max_depth", "peak_display", "counts",
                             "executable_sha256", "fixed_file_version"):
                    assert step[name] == old[name]
                suffix = "(17)" if row["identifier"] else ""
                assert step["count_line"] == old["count_line"] + suffix
