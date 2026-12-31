"""Default unnumbered Contact Check cards must still identify a bare ordinal after the CID fix."""

import json
import re
from datetime import datetime

from tests.test_contact_endpoint_receipts import (
    DATA,
    FORMS,
    IDENTIFIED,
    IDENTIFIED_FILE,
    LATEST,
    VERSIONS,
    check_sides,
    job_ids,
    lf,
    sha,
)
from tests.test_contact_option_receipts import RUN as NUMBERED

DEFAULTS_FILE = IDENTIFIED_FILE.with_name("defaults.json")
DEFAULTS = json.loads(DEFAULTS_FILE.read_bytes())


def check_serial_replay(capture, previous, operation):
    rows = capture["runs"]
    assert len(rows) == 25 and set(capture["versions"]) == set(VERSIONS)
    assert {(r["file_version"], r["recipe"]) for r in rows} == {(v, f) for v in VERSIONS for f in FORMS}
    prior = {(r["file_version"], r["recipe"]): r for r in previous["runs"]}
    previous_ids = job_ids(previous["runs"])
    assert job_ids(rows).isdisjoint(previous_ids)
    intervals = []
    for row in rows:
        version, recipe = row["file_version"], row["recipe"]
        info = capture["versions"][version]
        earlier = previous["versions"][version]
        for key in ("raw_inventory_sha256", "pytest_report_sha256", "wrapper_sha256", "binding_sha256"):
            assert re.fullmatch("[0-9a-f]{64}", info[key]) and info[key] != earlier[key]
        for key in ("executable_sha256", "executable_size", "executable_mtime_ns", "config_sha256"):
            assert info[key] == earlier[key]
        old = prior[version, recipe]
        profile, parameters, types = FORMS[recipe]
        if operation == "check_model":
            profile = "full" if profile == "compact" else "compact"
        assert row["profile"] == profile and row["parameters"] == parameters
        assert row["identifier"] is None and row["erosop"] is False
        assert [r["operation"] for r in row["edits"]] == ["mesh_ops", "create_entities", "mesh_ops"]
        assert [r["model_sha256"] for r in row["edits"]] == [r["model_sha256"] for r in old["edits"]]
        for moved, stage in enumerate(("gap", "overlap")):
            now, before = row[stage], old[stage]
            assert now["operation"] == operation and now["contact_id"] is now["erosop"] is None
            assert now["model_sha256"] == now["saved_model_sha256"] == row["edits"][1 + moved]["model_sha256"]
            assert now["check_status"] == ("failed" if moved else "passed") and now["execution_accepted"] is True
            assert re.fullmatch("[0-9a-f]{64}", now["recipe_result_sha256"])
            assert re.fullmatch("[0-9a-f]{64}", now["reply_sha256"])
            assert (now["reply_sha256"] == now["recipe_result_sha256"]) is (operation == "run_recipe")
            for field in ("model_sha256", "keyword", "command", "nodes", "report_sha256", "host_coverage",
                          "comparison_a_to_b", "comparison_b_to_a", "host_a_to_b", "host_b_to_a"):
                assert now[field] == before[field]
            check_sides(now, recipe, moved)
            assert len(now["steps"]) == 1 + moved
            for step, earlier_job in zip(now["steps"], before["steps"], strict=True):
                for field in ("program_sha256", "model_sha256", "executable_sha256", "file_version",
                              "fixed_file_version", "resource_conflict", "runtime_verified", "launch_mode",
                              "graphics", "isolation", "engine_status", "source_modified", "returncode", "timed_out",
                              "counts", "phase", "count", "max_depth", "peak_display"):
                    assert step[field] == earlier_job[field]
                assert step["model_sha256"] == now["model_sha256"]
                assert step["executable_sha256"] == info["executable_sha256"] and step["process_id"] > 0
                for key in ("program_sha256", "manifest_sha256", "native_log_sha256", "command_echo_sha256"):
                    assert re.fullmatch("[0-9a-f]{64}", step[key])
                intervals.append((datetime.fromisoformat(step["started_at"]), datetime.fromisoformat(step["finished_at"])))
            if "declared_rows" in now:
                assert now["contact_index_1based"] == 1
                cards = now["declared_rows"]
                assert len(cards) == 4 and cards[0] == now["keyword"]
                assert list(map(int, cards[1].split())) == [*parameters.values(), *types]
                assert list(map(float, cards[2].split())) == [.15, .12, 1e20]
                assert list(map(float, cards[3].split())) == [1.] * 6
                for step in now["steps"]:
                    assert step["count_line"] == f"{len(now['nodes'])} nodes to surface penetrations for contact 1"
    assert len(intervals) == 75
    assert all(a[0] < a[1] <= b[0] < b[1] for a, b in zip(sorted(intervals), sorted(intervals)[1:]))


def test_numbered_parser_does_not_change_any_default_contact_replay():
    assert sha(lf(DEFAULTS_FILE)) == "9e43e613c7b932578274c630c0a7c6eb36310f6d114c8de81467406f943d1c27"
    assert DEFAULTS["mode"] == "t2"
    assert set(DEFAULTS) == set(NUMBERED)
    assert {key for key in DEFAULTS if DEFAULTS[key] != NUMBERED[key]} == {"mode", "runs", "versions"}
    for version in DEFAULTS["versions"].values():
        assert version["raw_files"] == 469
    for archive in (DATA, LATEST, NUMBERED):
        assert job_ids(DEFAULTS["runs"]).isdisjoint(job_ids(archive["runs"]))
    assert all("declared_rows" in r[s] for r in DEFAULTS["runs"] for s in ("gap", "overlap"))
    check_serial_replay(DEFAULTS, IDENTIFIED, "run_recipe")
