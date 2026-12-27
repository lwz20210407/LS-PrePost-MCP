"""Keep the failed CID readback and all serial native replays independently auditable."""

import json
import re
from datetime import datetime

from ls_prepost_mcp.automation import contact_check as contact
from tests.test_contact_endpoint_receipts import (
    CHECKER,
    DATA,
    FORMS,
    IDENTIFIED,
    IDENTIFIED_FILE,
    LATEST,
    REPLAY,
    VERSIONS,
    check_sides,
    job_ids,
    lf,
    sha,
)

OPTIONS = IDENTIFIED_FILE.with_name("options.json")
FIRST = IDENTIFIED_FILE.with_name("first-failure.json")
RUN = json.loads(OPTIONS.read_bytes())
FAILURE = json.loads(FIRST.read_bytes())
SCENARIOS = {
    "check-model-contact-parts-ID-erosop0": ("parts", "ID", False),
    "check-model-contact-parts-TITLE-erosop0": ("parts", "TITLE", False),
    "check-model-contact-nodes-ID-erosop0": ("nodes", "ID", False),
    "check-model-contact-eroding-plain-erosop1": ("eroding", None, True),
    "check-model-contact-eroding-ID-erosop1": ("eroding", "ID", True),
}


def test_new_checker_and_explicit_forms_are_bound_to_their_actual_source():
    assert sha(lf(OPTIONS)) == "64a6b4562c0ca0243fe5cb5dfc11c710af546aeeec312cccf4026dcff0f5967d"
    assert RUN["schema"] == 4 and RUN["mode"] == "explicit" and RUN["run"] == "r2"
    assert RUN["previous_sha256_lf"] == sha(lf(REPLAY))
    for key in ("task", "read_only", "solver_run", "repair_performed", "fixture_sha256", "driver",
                "executable_sha256_source", "executable_plan_sha256"):
        assert RUN[key] == IDENTIFIED[key]
    current = RUN["measured_source"]
    assert current["actual_git_head"] == "697188c77e727eee002844d48a96843b3463853b"
    assert current["git_tree"] == "cddd01b08ba23c2e20e6b9b12862277afc3830f0"
    assert current["source_snapshot_sha256"] == "2bec092da6331ab7cd68a85283fe4780d3489958053cc844e0521566cd4fe100"
    assert current["source_file_count"] == 1205 and current["working_tree_dirty"] is False
    assert current["git_diff_sha256"] == sha(b"")
    original = IDENTIFIED["measured_source"]["source_files"]
    files = current["source_files"]
    assert len(files) == 21 and {k for k in original if original[k] != files[k]} == {CHECKER}
    assert set(files) - original.keys() == {
        "src/ls_prepost_mcp/automation/native_contact_audit.py",
        "src/ls_prepost_mcp/domain/model/contacts.py",
        "src/ls_prepost_mcp/domain/model/operations.py",
    }


def test_replay_keeps_original_413_cid_count_failures_and_the_one_passing_plain_card():
    assert sha(lf(FIRST)) == "8f07a543c53c169d9f54141f35462941f5e825333a25e0e453db0b314bced78f"
    prior = IDENTIFIED["measured_source"]
    assert FAILURE["head"] == prior["actual_git_head"] and FAILURE["tree"] == prior["git_tree"]
    assert FAILURE["snapshot"] == prior["source_snapshot_sha256"] and FAILURE["count"] == 1188
    assert FAILURE["exit_status"] == 1 and FAILURE["native_jobs"] == 7 and FAILURE["file_count"] == 242
    assert FAILURE["solver_run"] is FAILURE["acceptance_changed"] is False
    assert FAILURE["version"] == "4.13.0.1"
    for name, digest in FAILURE["source_lf"].items():
        assert prior["source_files"][name]["sha256_lf"] == digest
    repeated = {r["leaf"]: r for r in RUN["runs"] if r["file_version"] == FAILURE["version"]}
    cases = FAILURE["case_results"]
    assert len(cases) == 5 and {r["leaf"] for r in cases} == set(SCENARIOS)
    ids, times = [], []
    for row in cases:
        new = repeated[row["leaf"]]
        for key in ("recipe", "profile", "identifier", "erosop"):
            assert row[key] == new[key]
        identified = row["identifier"] is not None
        assert row["status"] == ("failed" if identified else "passed")
        assert [e["model_sha256"] for e in row["edits"]] == [e["model_sha256"] for e in new["edits"]]
        ids.extend(e["job_id"] for e in row["edits"])
        stages = row["observations"]
        assert set(stages) == ({"gap"} if identified else {"gap", "overlap"})
        for mode, case in stages.items():
            if identified:
                assert case["status"] == "failed" and case["complete"] is case["ok"] is False
                assert case["error"] == dict(type="ValueError", message="Missing or ambiguous native penetration count")
                assert case["card"][1].strip() == "17Impact"
            else:
                assert case["status"] == "succeeded" and case["complete"] is True
            for job, fixed in zip(case["steps"], new[mode]["steps"], strict=True):
                assert job["executable_sha256"] == FAILURE["executable"]
                for key in ("program_sha256", "model_sha256", "executable_sha256", "count_line", "returncode", "counts"):
                    assert job[key] == fixed[key]
                ids.extend([job["job_id"], job["prepared"]])
                times.append((datetime.fromisoformat(job["started_at"]), datetime.fromisoformat(job["finished_at"])))
    assert len(times) == 7 and len(ids) == len(set(ids)) == 29
    assert set(ids).isdisjoint(job_ids(RUN["runs"]))
    assert all(a[0] < a[1] <= b[0] < b[1] for a, b in zip(sorted(times), sorted(times)[1:]))


def test_full_and_compact_explicit_check_model_preserve_counts_vectors_and_limits():
    rows = RUN["runs"]
    assert len(rows) == 25 and {r["file_version"] for r in rows} == set(RUN["versions"]) == set(VERSIONS)
    assert {(r["file_version"], r["leaf"]) for r in rows} == {(v, k) for v in VERSIONS for k in SCENARIOS}
    for previous in (DATA, LATEST, IDENTIFIED):
        assert job_ids(rows).isdisjoint(job_ids(previous["runs"]))
    defaults = {(r["file_version"], r["recipe"]): r for r in IDENTIFIED["runs"]}
    times = []
    for row in rows:
        version = row["file_version"]
        info = RUN["versions"][version]
        assert info["raw_files"] == 471
        assert info["executable_sha256"] == IDENTIFIED["versions"][version]["executable_sha256"]
        for key in ("raw_inventory_sha256", "pytest_report_sha256", "wrapper_sha256", "binding_sha256", "config_sha256"):
            assert re.fullmatch("[0-9a-f]{64}", info[key])
        kind, identifier, erosop = SCENARIOS[row["leaf"]]
        assert row["identifier"] == identifier and row["erosop"] is erosop
        name = "contact_check_" + kind
        assert row["recipe"] == name
        profile, parameters, types = FORMS[name]
        assert row["profile"] != profile and row["profile"] in ("full", "compact")
        assert row["parameters"] == parameters
        assert [e["operation"] for e in row["edits"]] == ["mesh_ops", "create_entities", "mesh_ops"]
        for moved, stage in enumerate(("gap", "overlap")):
            case = row[stage]
            default = defaults[version, name][stage]
            assert case["operation"] == "check_model" and case["execution_accepted"] is True
            assert case["check_status"] == ("failed" if moved else "passed")
            assert case["contact_index_1based"] == 1 and case["contact_id"] == (17 if identifier else None)
            assert case["erosop"] == (1 if erosop else None)
            assert case["keyword"] == default["keyword"] + (f"_{identifier}" if identifier else "")
            assert contact.recipe_for(case["keyword"], *types) == (name, *parameters)
            assert case["saved_model_sha256"] == row["edits"][1 + moved]["model_sha256"]
            assert (case["saved_model_sha256"] != case["model_sha256"]) is (identifier == "TITLE")
            for field in ("nodes", "report_sha256", "command", "comparison_a_to_b", "comparison_b_to_a"):
                assert case[field] == default[field]
            check_sides(case, name, moved)
            assert len(case["steps"]) == 1 + moved
            for job, prior in zip(case["steps"], default["steps"], strict=True):
                for key in ("program_sha256", "executable_sha256", "fixed_file_version", "resource_conflict",
                            "file_version", "runtime_verified", "launch_mode", "graphics", "isolation", "counts",
                            "engine_status", "source_modified", "returncode", "timed_out", "phase", "count",
                            "max_depth", "peak_display"):
                    assert job[key] == prior[key]
                suffix = "(17)" if identifier else ""
                assert job["count_line"] == f"{len(case['nodes'])} nodes to surface penetrations for contact 1{suffix}"
                assert job["model_sha256"] == case["model_sha256"]
                assert job["process_id"] > 0
                times.append((datetime.fromisoformat(job["started_at"]), datetime.fromisoformat(job["finished_at"])))
    assert len(times) == 75
    assert all(a[0] < a[1] <= b[0] < b[1] for a, b in zip(sorted(times), sorted(times)[1:]))
