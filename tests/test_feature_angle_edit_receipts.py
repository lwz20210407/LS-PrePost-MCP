"""G03. Bind downstream set, coordinate and macro receipts to the original deformed selection."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

from tests.part_endpoint_evidence import check_endpoint_source
from tests.save_schema_evidence import assert_save_schema_extension

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
PREVIOUS = EV / "g03-feature-angle-edit/observations.json"
IDENTITY = EV / "g03-feature-angle-edit-identity/observations.json"
EDIT = EV / "g03-feature-angle-edit-endpoints/observations.json"
STATES = EV / "g03-feature-angle-states/observations.json"
DATA = json.loads(EDIT.read_bytes())
PRIOR = json.loads(STATES.read_bytes())
CASES = {row["tag"]: row for row in DATA["cases"]}
ORIGINAL = {row["tag"]: row for row in PRIOR["cases"]}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def lf(path):
    return digest(path.read_bytes().replace(b"\r\n", b"\n"))


def test_working_tree_and_upstream_selection_are_explicit():
    previous = json.loads(PREVIOUS.read_bytes())
    assert lf(PREVIOUS) == "ce29e907a20ba343f253842aa9bb73005780eb8e9c7b9a294c8cd713d09d8d9c"
    assert previous["task"] == "G03" and previous["schema"] == 1
    assert previous["native_executed"] is previous["solver_executed"] is False
    assert previous["tree"] == "6a43671caa7a0ba82075af0516afb123c99fafa1"
    assert previous["measured_source"]["working_tree_dirty"] is True
    assert previous["measured_source"]["actual_git_head"] == "96193f8e751803798e18cda395880a4608af084b"
    midway = json.loads(IDENTITY.read_bytes())
    assert lf(IDENTITY) == "50939218d257e620c09b9d045456df39aeb411757d35355e10463bf0477e752b"
    assert midway["task"] == "G03" and midway["schema"] == 2
    assert midway["native_executed"] is midway["solver_executed"] is False
    assert midway["tree"] == "72b4c75b528ca42618b9ccb734e2584ddee9688c"
    assert midway["selection_manifest_sha256_lf"] == previous["selection_manifest_sha256_lf"] == lf(STATES)
    assert midway["previous_observations_sha256_lf"] == lf(PREVIOUS)
    assert midway["previous_report_sha256_lf"] == lf(PREVIOUS.with_name("report.md"))
    assert midway["report_sha256_lf"] == lf(IDENTITY.with_name("report.md"))
    assert midway["failed_probe"] == previous["failed_probe"]
    assert midway["source_before_after_equal"] and midway["source_file_count"] == 1071
    source = midway["measured_source"]
    assert source["working_tree_dirty"] is False and source["git_diff_sha256"] == digest(b"")
    assert source["actual_git_head"] == "ce81fce07c8b75bfe745ef0b769fbaea2a6fd576"
    assert source["source_snapshot_sha256"] == "0a3252ab879a43a625939459a7797843544ebe7a38526b65b38ce1012515576a"
    for key in ["git_diff_sha256", "source_snapshot_sha256"]:
        assert re.fullmatch("[0-9a-f]{64}", previous["measured_source"][key])
    for current, prior in zip(midway["cases"], previous["cases"], strict=True):
        assert {k: v for k, v in current.items() if k != "runs"} == {k: v for k, v in prior.items() if k != "runs"}
        for profile, trial in current["runs"].items():
            assert trial["selection_sha256"] == prior["runs"][profile]["selection_sha256"]

    def ids(record):
        return {uid for case in record["cases"] for run in case["runs"].values() for uid in run.get("jobs", {}).values()}

    assert len(ids(previous)) == 40 and ids(previous).isdisjoint(ids(midway))
    assert set(midway["modules_sha256_lf"]) == set(previous["modules_sha256_lf"])
    changed = [p for p, h in midway["modules_sha256_lf"].items() if h != previous["modules_sha256_lf"][p]]
    assert sorted(changed) == midway["changed_sources"] == [
        f"src/ls_prepost_mcp/domain/model/{name}.py" for name in ("mesh", "operations", "sets")
    ]
    assert len(midway["modules_sha256_lf"]) == 18
    for path, sha in midway["modules_sha256_lf"].items():
        if path in PRIOR["modules_sha256_lf"]:
            assert sha == PRIOR["modules_sha256_lf"][path]

    assert lf(EDIT) == "f027a47c5762337c662afea1a0e5ba415955438626a2537fe18c744ff9a5eea1"
    assert DATA["task"] == "G03" and DATA["schema"] == 3
    assert DATA["native_executed"] is DATA["solver_executed"] is False
    assert DATA["tree"] == "adbb19e41120596e44ecde9ebf22973791783bca"
    assert DATA["source_file_count"] == 1085 and DATA["source_before_after_equal"]
    assert DATA["measured_source"] == dict(
        actual_git_head="76a39ca33175919c4687caa6ad59f5d7af8fdf6f", git_diff_sha256=digest(b""),
        working_tree_dirty=False,
        source_snapshot_sha256="661546d1b1a26d7c31dd4fd0714c3be929608a397f340b525e379f302bf44638",
    )
    assert DATA["previous_observations_sha256_lf"] == lf(IDENTITY)
    assert DATA["previous_report_sha256_lf"] == lf(IDENTITY.with_name("report.md"))
    assert DATA["report_sha256_lf"] == lf(EDIT.with_name("report.md"))
    assert DATA["selection_manifest_sha256_lf"] == midway["selection_manifest_sha256_lf"]
    assert DATA["failed_probe"] == midway["failed_probe"]
    assert len(ids(DATA)) == len(ids(midway)) == 40 and ids(DATA).isdisjoint(ids(previous) | ids(midway))
    for current, prior in zip(DATA["cases"], midway["cases"], strict=True):
        assert {k: v for k, v in current.items() if k != "runs"} == {k: v for k, v in prior.items() if k != "runs"}
        assert set(current["runs"]) == set(prior["runs"]) == {"full", "compact"}
        for profile, trial in current["runs"].items():
            assert trial["selection_sha256"] == prior["runs"][profile]["selection_sha256"]
    assert set(DATA["modules_sha256_lf"]) == set(midway["modules_sha256_lf"])
    changed = [p for p, h in DATA["modules_sha256_lf"].items() if h != midway["modules_sha256_lf"][p]]
    assert changed == DATA["changed_sources"] == ["src/ls_prepost_mcp/entity_query.py"]


def test_target_tool_change_replays_edits_on_fresh_endpoint_selections():
    path = EV / "g03-feature-angle-edit-targets/observations.json"
    states = EV / "g03-endpoint-replay/states.json"
    assert lf(states) == "412689aeb58053a264e4281b3c23a0816832165079d7a8df22edfb2d6c53e914"
    assert lf(path) == "304348721939df40a51893586a1581cf38a79c0de6e1df6e684c816b0c557080"
    upstream = json.loads(states.read_bytes())
    fresh = json.loads(path.read_bytes())
    assert fresh["schema"] == 4 and fresh["tree"] == "e90a6ad1f8535cfe749e5d3370b72619a7e4952e"
    assert fresh["previous_observations_sha256_lf"] == lf(EDIT)
    assert fresh["previous_report_sha256_lf"] == lf(EDIT.with_name("report.md"))
    assert fresh["report_sha256_lf"] == lf(path.with_name("report.md"))
    assert fresh["selection_manifest_sha256_lf"] == lf(states)
    assert fresh["source_before_after_equal"] and fresh["source_file_count"] == 1096
    assert fresh["measured_source"] == dict(
        actual_git_head="6b5baf01ebd042d0d9962f0a6f2cb607f285869d", git_diff_sha256=digest(b""),
        working_tree_dirty=False,
        source_snapshot_sha256="9dbae94e0fcf357a399e434f7f8f42916616eddd77be57ef7463f5b5c9434cbd",
    )
    for key in ("task", "native_executed", "solver_executed", "failed_probe", "job_count", "node_set",
                "shell_set", "translate", "tolerance", "changed_coordinate_rows"):
        assert fresh[key] == DATA[key]
    modules, original = fresh["modules_sha256_lf"], DATA["modules_sha256_lf"]
    assert modules.keys() == original.keys()
    changed = [k for k in original if original[k] != modules[k]]
    assert changed == fresh["changed_sources"] == ["src/ls_prepost_mcp/model_target_tools.py"]
    for name, token in modules.items():
        if name in upstream["modules_sha256_lf"]:
            assert token == upstream["modules_sha256_lf"][name]

    history = {uid for archive in (PREVIOUS, IDENTITY, EDIT) for row in json.loads(archive.read_bytes())["cases"]
               for run in row["runs"].values() for uid in run.get("jobs", {}).values()}
    assert len(history) == 120
    history.update(job["job_id"] for job in DATA["failed_probe"]["jobs"].values())
    selections, results, summaries, contracts = set(), set(), set(), set()
    for prior, row, source in zip(DATA["cases"], fresh["cases"], upstream["cases"], strict=True):
        assert row["tag"] == source["tag"] and row == dict(prior, runs=row["runs"])
        assert row["runs"].keys() == source["runs"].keys() == {"full", "compact"}
        for profile, run in row["runs"].items():
            previous = prior["runs"][profile]
            assert run["status"] == previous["status"]
            assert run["selection_jobs"] == source["runs"][profile]
            selections.update(run["selection_jobs"].values())
            assert run["selection_sha256"] != previous["selection_sha256"]
            assert re.fullmatch("[0-9a-f]{64}", run["selection_sha256"])
            summaries.add(run["selection_sha256"])
            if row["tag"] == "empty":
                assert run["status"] == "empty_selection_rejected"
                assert set(run) == {"selection_sha256", "selection_jobs", "status"}
                continue
            assert run["status"] == "host_verified" and run["jobs"].keys() == previous["jobs"].keys()
            assert re.fullmatch("[0-9a-f]{64}", run["prepared_sha256"])
            contracts.add(run["prepared_sha256"])
            for uid in run["jobs"].values():
                assert re.fullmatch("[0-9a-f]{32}", uid) and uid not in results
                results.add(uid)
    assert len(summaries) == 12 and len(contracts) == 10
    assert len(selections) == upstream["job_count"] == 56
    assert len(results) == 40 and results.isdisjoint(selections | history)


def test_set_inventory_change_replays_same_picks_and_preserves_all_previous_jobs():
    old_file = EV / "g03-feature-angle-edit-targets/observations.json"
    current = EV / "g03-feature-angle-edit-sets/observations.json"
    states = EV / "g03-endpoint-replay/states.json"
    assert lf(current) == "1a948469d36ad1be4d793d30809c1f21987c657d91280eda93331b5ecdd1810f"
    previous = json.loads(old_file.read_bytes())
    fresh = json.loads(current.read_bytes())
    assert fresh["schema"] == 5 and fresh["tree"] == "26e51b090a487ba922a55d5a71fa6b86b1e4325b"
    assert fresh["previous_observations_sha256_lf"] == lf(old_file)
    assert fresh["previous_report_sha256_lf"] == lf(old_file.with_name("report.md"))
    assert fresh["report_sha256_lf"] == lf(current.with_name("report.md"))
    assert fresh["source_before_after_equal"] and fresh["source_file_count"] == 1107
    assert fresh["measured_source"] == dict(
        actual_git_head="0e1c2ddb6ad22bdf036c151be5ca2b97acb51a27", git_diff_sha256=digest(b""),
        working_tree_dirty=False,
        source_snapshot_sha256="29f755c5d77ae2f93974393747385c033665ee97c4da4a9a92c92545432fe808",
    )
    for key in ("task", "native_executed", "solver_executed", "failed_probe", "job_count", "node_set",
                "shell_set", "translate", "tolerance", "changed_coordinate_rows", "selection_manifest_sha256_lf"):
        assert fresh[key] == previous[key]
    modules, old = fresh["modules_sha256_lf"], previous["modules_sha256_lf"]
    assert modules.keys() == old.keys() and len(modules) == 18
    assert [k for k in old if old[k] != modules[k]] == fresh["changed_sources"] == [
        "src/ls_prepost_mcp/domain/model/operations.py"]
    latest = json.loads((EV / "g03-property-validation-edit/observations.json").read_bytes())
    for name in modules:
        if name == "src/ls_prepost_mcp/model_target_tools.py":
            assert_save_schema_extension(ROOT / name, latest["modules_sha256_lf"][name])
        else:
            check_endpoint_source(name, latest["modules_sha256_lf"][name])
    history = {uid for path in (PREVIOUS, IDENTITY, EDIT, old_file) for row in json.loads(path.read_bytes())["cases"]
               for run in row["runs"].values() for uid in run.get("jobs", {}).values()}
    assert len(history) == 160
    history.update(job["job_id"] for job in fresh["failed_probe"]["jobs"].values())
    upstream = json.loads(states.read_bytes())
    assert fresh["selection_manifest_sha256_lf"] == lf(states)
    jobs, picks, contracts = set(), set(), set()
    for prev, row, source in zip(previous["cases"], fresh["cases"], upstream["cases"], strict=True):
        assert row == dict(prev, runs=row["runs"]) and row["tag"] == source["tag"]
        assert row["runs"].keys() == prev["runs"].keys() == {"full", "compact"}
        for profile, run in row["runs"].items():
            prior = prev["runs"][profile]
            assert run["selection_jobs"] == prior["selection_jobs"] == source["runs"][profile]
            picks.update(run["selection_jobs"].values())
            if row["tag"] == "empty":
                assert run == prior and run["status"] == "empty_selection_rejected"
                continue
            assert run == dict(prior, jobs=run["jobs"], prepared_sha256=run["prepared_sha256"])
            assert run["jobs"].keys() == {"create", "move", "query", "preview"}
            assert re.fullmatch("[0-9a-f]{64}", run["prepared_sha256"])
            contracts.add(run["prepared_sha256"])
            for uid in run["jobs"].values():
                assert re.fullmatch("[0-9a-f]{32}", uid) and uid not in jobs
                jobs.add(uid)
    assert len(contracts) == 10 and len(picks) == 56
    assert len(jobs) == 40 and jobs.isdisjoint(history | picks)


def test_selection_moves_only_chosen_coordinates_in_the_correct_keyword_file():
    assert set(CASES) == set(ORIGINAL) == {"bolt", "tight", "empty", "tri", "air", "hat"}
    assert len(DATA["cases"]) == 6
    assert (DATA["node_set"], DATA["shell_set"]) == (90011, 90012)
    assert DATA["translate"] == [.0001, 0., 0.] and DATA["tolerance"] == 1e-10
    changed = 0
    for name, row in CASES.items():
        before = ORIGINAL[name]
        selected = before["frames"]["deformed"]
        if name == "empty":
            assert set(row) == {"tag", "runs"}
            assert selected["shells"]["ids"] == selected["nodes"]["ids"] == []
            continue
        source = PRIOR["sources"][row["case"]]
        for key in ("case", "state", "time"):
            assert row[key] == before[key]
        assert row["shell_ids"] == selected["shells"]["ids"]
        assert row["node_ids"] == selected["nodes"]["ids"]
        assert row["changed_coordinate_rows"] == len(row["node_ids"]) == before["history"]["curves"]
        assert len(row["shell_ids"]) == before["field"]["selected_rows"]
        changed += len(row["node_ids"]) * len(row["runs"])
        assert re.fullmatch("[0-9a-f]{64}", row["coordinate_rows_sha256"])
        assert 0 <= row["reported_max_rounding"] == row["max_absolute_error"] <= DATA["tolerance"]
        original, created, moved = source["keyword_sha256"], row["set_copy"], row["translated_copy"]
        assert original.keys() == created.keys() == moved.keys()
        assert [p for p in original if original[p] != created[p]] == [source["model"]]
        coords = "bolted_connection_b.k" if row["case"] == "Bolt_B_Explicit" else source["model"]
        assert [p for p in created if created[p] != moved[p]] == [coords]
        assert all(re.fullmatch("[0-9a-f]{64}", s) for table in (created, moved) for s in table.values())
    assert changed == DATA["changed_coordinate_rows"] == 256
    assert max(r.get("max_absolute_error", 0) for r in CASES.values()) == 1.7763568394002505e-15
    assert CASES["tight"]["shell_ids"] == [200000]
    assert ORIGINAL["tight"]["frames"]["reference"]["shells"]["count"] == 0
    assert ORIGINAL["empty"]["frames"]["reference"]["shells"]["ids"] == [200000]


def test_two_independent_profiles_keep_reference_pick_warnings_and_reject_empty_before_jobs():
    prior = {uid for case in ORIGINAL.values() for run in case["runs"].values() for uid in run.values()}
    failed = DATA["failed_probe"]["jobs"]
    seen = set()
    summaries = set()
    contracts = set()
    for tag, row in CASES.items():
        assert set(row["runs"]) == {"full", "compact"}
        if tag != "empty":
            eid = row["pick_shell"]
            assert eid == ORIGINAL[tag]["seed_id"] and eid in row["shell_ids"]
            assert row["warnings"] == [
                "Material user IDs are unavailable for one or more identified Parts; no numeric fallback was used",
                "d3plot does not identify keyword material/section user IDs; no neighboring model was loaded",
            ]
            source = ("*macro begin select\ngenselect clear\ngenselect target shell\n"
                      "genselect shell add shell &E1(e)\n*macro end")
            commands = (f"parameter E1 {eid}\ngenselect clear\ngenselect target shell\n"
                        f"genselect shell add shell {eid}\n")
            assert row["source_macro_sha256_lf"] == digest(source.encode())
            assert row["compiled_sha256"] == digest(commands.encode())
        for run in row["runs"].values():
            assert re.fullmatch("[0-9a-f]{64}", run["selection_sha256"])
            summaries.add(run["selection_sha256"])
            if tag == "empty":
                assert run["status"] == "empty_selection_rejected"
                assert set(run) == {"status", "selection_sha256"}
                continue
            assert run["status"] == "host_verified"
            assert re.fullmatch("[0-9a-f]{64}", run["prepared_sha256"])
            contracts.add(run["prepared_sha256"])
            assert set(run["jobs"]) == {"create", "move", "query", "preview"}
            for uid in run["jobs"].values():
                assert re.fullmatch("[0-9a-f]{32}", uid) and uid not in seen
                seen.add(uid)
    assert len(seen) == DATA["job_count"] == 40
    assert len(summaries) == 12 and len(contracts) == 10
    assert seen.isdisjoint(prior) and seen.isdisjoint(job["job_id"] for job in failed.values())


def test_part_scoped_queries_and_edits_bind_fresh_selections_and_checked_modules():
    from tests.g03_part_scope_checks import (
        FEATURE,
        FEATURE_SOURCE,
        PAIRED,
        PAIRED_SOURCE,
        PID,
        PID_SOURCE,
        SEGMENT,
        SEGMENT_SOURCE,
        SOURCE,
        check_feature_pairs,
        check_paired,
        check_pairs,
        check_part_pairs,
        check_segment_pairs,
    )

    new = EV / "g03-feature-angle-edit-part-scope/observations.json"
    prior = EV / "g03-feature-angle-edit-sets/observations.json"
    state, selected = check_part_pairs("states")
    assert lf(new) == "3467c4255e9af081c795573bef0c54b14f0f71802c24a2e99e79a4ac2e047b31"
    latest = json.loads(new.read_bytes())
    last = json.loads(prior.read_bytes())
    assert latest["schema"] == 6 and latest["tree"] == state["tree"]
    assert latest["previous_observations_sha256_lf"] == lf(prior)
    assert latest["previous_report_sha256_lf"] == lf(prior.with_name("report.md"))
    assert latest["report_sha256_lf"] == lf(new.with_name("report.md"))
    assert latest["source_before_after_equal"] and latest["source_file_count"] == 1116
    assert latest["measured_source"] == SOURCE
    assert latest["selection_manifest_sha256_lf"] == lf(EV / "g03-part-scope/states.json")
    for key in ("task", "native_executed", "solver_executed", "failed_probe", "job_count", "node_set",
                "shell_set", "translate", "tolerance", "changed_coordinate_rows"):
        assert latest[key] == last[key]
    modules, old = latest["modules_sha256_lf"], last["modules_sha256_lf"]
    assert modules.keys() == old.keys() and len(modules) == 18
    assert sorted(k for k in old if old[k] != modules[k]) == latest["changed_sources"] == [
        "src/ls_prepost_mcp/domain/model/operations.py", "src/ls_prepost_mcp/domain/model/selectors.py",
        "src/ls_prepost_mcp/entity_query.py"]
    for name, token in modules.items():
        if name in state["modules_sha256_lf"]:
            assert token == state["modules_sha256_lf"][name]
    archives = (PREVIOUS, IDENTITY, EDIT, EV / "g03-feature-angle-edit-targets/observations.json", prior)
    old_jobs = {uid for path in archives for row in json.loads(path.read_bytes())["cases"]
                for run in row["runs"].values() for uid in run.get("jobs", {}).values()}
    old_jobs.update(j["job_id"] for j in last["failed_probe"]["jobs"].values())
    assert len(old_jobs) == 203
    past = _check_edit_jobs(latest, last, state, selected | old_jobs)
    assert len(past | old_jobs) == 243

    active = EV / "g03-feature-predicate-edit/observations.json"
    assert lf(active) == "1d8ccf7c75a7e89d75b7dd98966a1ccaf023c6c1a4a887326bdbf3ad0c63328a"
    new_states, new_selected = check_feature_pairs("states")
    fresh = json.loads(active.read_bytes())
    assert fresh["schema"] == 7 and fresh["tree"] == new_states["tree"]
    assert fresh["previous_observations_sha256_lf"] == lf(new)
    assert fresh["previous_report_sha256_lf"] == lf(new.with_name("report.md"))
    assert fresh["report_sha256_lf"] == lf(active.with_name("report.md"))
    assert fresh["source_before_after_equal"] and fresh["source_file_count"] == 1143
    assert fresh["measured_source"] == FEATURE_SOURCE
    assert fresh["selection_manifest_sha256_lf"] == lf(FEATURE / "states.json")
    for key in ("task", "native_executed", "solver_executed", "failed_probe", "job_count", "node_set",
                "shell_set", "translate", "tolerance", "changed_coordinate_rows"):
        assert fresh[key] == latest[key]
    current = fresh["modules_sha256_lf"]
    assert current.keys() == modules.keys()
    assert sorted(k for k in modules if modules[k] != current[k]) == fresh["changed_sources"] == [
        "src/ls_prepost_mcp/domain/model/selectors.py", "src/ls_prepost_mcp/result_entities.py"]
    for name, token in current.items():
        if name in new_states["modules_sha256_lf"]:
            assert token == new_states["modules_sha256_lf"][name]
    direct = {row["job"] for row in json.loads((FEATURE / "direct.json").read_bytes())["rows"]}
    prior_jobs = _check_edit_jobs(fresh, latest, new_states, selected | old_jobs | past | new_selected | direct)
    assert len(past | old_jobs | prior_jobs) == 283

    path = EV / "g03-segment-scope-edit/observations.json"
    assert lf(path) == "8bd55fc0925ac7d4d1bf3d4d7a5609f9154276b14481149bbb4e4d3514e82c79"
    states, jobs = check_segment_pairs("states")
    result = json.loads(path.read_bytes())
    assert result["schema"] == 8 and result["tree"] == states["tree"]
    assert result["previous_observations_sha256_lf"] == lf(active)
    assert result["previous_report_sha256_lf"] == lf(active.with_name("report.md"))
    assert result["report_sha256_lf"] == lf(path.with_name("report.md"))
    assert result["source_before_after_equal"] and result["source_file_count"] == 1181
    assert result["measured_source"] == SEGMENT_SOURCE
    assert result["selection_manifest_sha256_lf"] == lf(SEGMENT / "states.json")
    for key in ("task", "native_executed", "solver_executed", "failed_probe", "job_count", "node_set",
                "shell_set", "translate", "tolerance", "changed_coordinate_rows"):
        assert result[key] == fresh[key]
    now = result["modules_sha256_lf"]
    assert now.keys() == current.keys()
    assert sorted(k for k in current if current[k] != now[k]) == result["changed_sources"] == [
        "examples/workflows/selector_states.py", "src/ls_prepost_mcp/domain/model/operations.py",
        "src/ls_prepost_mcp/domain/model/selectors.py", "src/ls_prepost_mcp/model_target_tools.py",
    ]
    for name, token in now.items():
        if name in states["modules_sha256_lf"]:
            assert token == states["modules_sha256_lf"][name]
    typed = {row["job"] for row in json.loads((SEGMENT / "direct.json").read_bytes())["rows"]}
    _, surface = check_segment_pairs("surface")
    used = selected | old_jobs | past | new_selected | direct | prior_jobs | jobs | typed | surface
    last_jobs = _check_edit_jobs(result, fresh, states, used)
    assert len(past | old_jobs | prior_jobs | last_jobs) == 323

    active, fresh, current = path, result, now
    path = EV / "g03-paired-replay-edit/observations.json"
    assert lf(path) == "09f99f17e63e10e734408f410dad58cecfe8e049e2cb2a2a8d81d18d644acc4a"
    states, jobs = check_paired("states")
    result = json.loads(path.read_bytes())
    assert result["schema"] == 9 and result["tree"] == states["tree"]
    assert result["previous_observations_sha256_lf"] == lf(active)
    assert result["previous_report_sha256_lf"] == lf(active.with_name("report.md"))
    assert result["report_sha256_lf"] == lf(path.with_name("report.md"))
    assert result["source_before_after_equal"] and result["source_file_count"] == 1226
    assert result["measured_source"] == PAIRED_SOURCE
    assert result["selection_manifest_sha256_lf"] == lf(PAIRED / "states.json")
    for key in ("task", "native_executed", "solver_executed", "failed_probe", "job_count", "node_set",
                "shell_set", "translate", "tolerance", "changed_coordinate_rows"):
        assert result[key] == fresh[key]
    now = result["modules_sha256_lf"]
    assert now.keys() == current.keys()
    assert sorted(k for k in current if current[k] != now[k]) == result["changed_sources"] == [
        "src/ls_prepost_mcp/entity_query.py", "src/ls_prepost_mcp/model_target_tools.py",
    ]
    for name, token in now.items():
        if name in states["modules_sha256_lf"]:
            assert token == states["modules_sha256_lf"][name]
    typed = {row["job"] for row in json.loads((PAIRED / "direct.json").read_bytes())["rows"]}
    _, surface = check_paired("surface")
    used |= last_jobs | jobs | typed | surface
    latest_jobs = _check_edit_jobs(result, fresh, states, used)
    assert len(past | old_jobs | prior_jobs | last_jobs | latest_jobs) == 363

    active, fresh, current = path, result, now
    path = EV / "g03-pid-scope-edit/observations.json"
    assert lf(path) == "0f475f4e6863968e653d0fb1187875363b88fb39271cbb9994c55fe166de6a78"
    states, jobs = check_pairs("states")
    result = json.loads(path.read_bytes())
    assert result["schema"] == 10 and result["tree"] == states["tree"]
    assert result["previous_observations_sha256_lf"] == lf(active)
    assert result["previous_report_sha256_lf"] == lf(active.with_name("report.md"))
    assert result["report_sha256_lf"] == lf(path.with_name("report.md"))
    assert result["source_before_after_equal"] and result["source_file_count"] == 1240
    assert result["measured_source"] == PID_SOURCE
    assert result["selection_manifest_sha256_lf"] == lf(PID / "states.json")
    for key in ("task", "native_executed", "solver_executed", "failed_probe", "job_count", "node_set",
                "shell_set", "translate", "tolerance", "changed_coordinate_rows"):
        assert result[key] == fresh[key]
    now = result["modules_sha256_lf"]
    assert now.keys() == current.keys()
    assert sorted(k for k in current if current[k] != now[k]) == result["changed_sources"] == [
        "src/ls_prepost_mcp/domain/model/operations.py", "src/ls_prepost_mcp/domain/model/selectors.py",
    ]
    for name, token in now.items():
        if name in result["changed_sources"] or name.endswith("model_target_tools.py"):
            source = result["measured_source"]["actual_git_head"] + ":" + name
            blob = subprocess.check_output(["git", "show", source], cwd=ROOT)
            assert digest(blob.replace(b"\r\n", b"\n")) == token
        if name in states["modules_sha256_lf"]:
            assert token == states["modules_sha256_lf"][name]
    typed = {row["job"] for row in json.loads((PID / "direct.json").read_bytes())["rows"]}
    _, surface = check_pairs("surface")
    used |= latest_jobs | jobs | typed | surface
    pid_jobs = _check_edit_jobs(result, fresh, states, used)
    assert len(past | old_jobs | prior_jobs | last_jobs | latest_jobs | pid_jobs) == 403

    previous_path, previous = path, result
    path = EV / "g03-geometry-replay-edit/observations.json"
    assert lf(path) == "5b40c9f6160a6d6ba136afeb6a5f6051f80946ee6374ea04fd2a04c90feacb9e"
    geometry = json.loads(path.read_bytes())
    assert geometry["schema"] == 11 and geometry["tree"] == "44c2ceabddab922de1da85e5093cf109f612443e"
    assert geometry["source_before_after_equal"] and geometry["source_file_count"] == 1282
    assert geometry["measured_source"] == {
        "actual_git_head": "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd",
        "source_snapshot_sha256": "c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e",
        "working_tree_dirty": False, "git_diff_sha256": PID_SOURCE["git_diff_sha256"],
    }
    assert geometry["previous_observations_sha256_lf"] == lf(previous_path)
    assert geometry["previous_report_sha256_lf"] == lf(previous_path.with_name("report.md"))
    assert geometry["report_sha256_lf"] == lf(path.with_name("report.md"))
    assert geometry["selection_manifest_sha256_lf"] == lf(PID / "states.json")
    for key in ("task", "native_executed", "solver_executed", "failed_probe", "job_count", "node_set",
                "shell_set", "translate", "tolerance", "changed_coordinate_rows"):
        assert geometry[key] == previous[key]
    measured = geometry["modules_sha256_lf"]
    assert measured.keys() == now.keys()
    assert sorted(k for k in now if measured[k] != now[k]) == geometry["changed_sources"] == [
        "src/ls_prepost_mcp/domain/model/operations.py", "src/ls_prepost_mcp/model_target_tools.py",
    ]
    for name, token in measured.items():
        if name in geometry["changed_sources"]:
            blob = subprocess.check_output(["git", "show", geometry["tree"] + ":" + name], cwd=ROOT)
            assert digest(blob.replace(b"\r\n", b"\n")) == token
        if name in states["modules_sha256_lf"]:
            assert token == states["modules_sha256_lf"][name]
    # Only the downstream edit calls were repeated. The PID selection receipts stay immutable.
    for row, before in zip(geometry["cases"], previous["cases"], strict=True):
        assert row == dict(before, runs=row["runs"])
        for profile, entry in row["runs"].items():
            for key in ("status", "selection_sha256", "selection_jobs"):
                assert entry[key] == before["runs"][profile][key]
    # Compare both sets of edits with the same predecessor of the PID state plan.
    geometry_jobs = _check_edit_jobs(geometry, fresh, states, used | pid_jobs)
    assert len(past | old_jobs | prior_jobs | last_jobs | latest_jobs | pid_jobs | geometry_jobs) == 443

    updated = EV / "g03-contact-geometry-edit/observations.json"
    assert lf(updated) == "b005a2759ba261e726c5ca49ec30d8d8d71b7609cf3748eae0b349a988a5dfeb"
    current = json.loads(updated.read_bytes())
    assert current["schema"] == 12 and current["tree"] == "84fa9528b71db30271b98daa337c49fe61ac10dc"
    assert current["source_before_after_equal"] and current["source_file_count"] == 1295
    assert current["measured_source"] == dict(
        geometry["measured_source"],
        actual_git_head="426616d8770b2c9db0ccd2f9e13104891230b436",
        source_snapshot_sha256="fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7",
    )
    assert current["previous_observations_sha256_lf"] == lf(path)
    assert current["previous_report_sha256_lf"] == lf(path.with_name("report.md"))
    assert current["report_sha256_lf"] == lf(updated.with_name("report.md"))
    for key in ("task", "native_executed", "solver_executed", "failed_probe", "job_count", "node_set", "shell_set",
                "translate", "tolerance", "changed_coordinate_rows", "selection_manifest_sha256_lf", "changed_sources"):
        assert current[key] == geometry[key]
    live = current["modules_sha256_lf"]
    assert measured.keys() == live.keys()
    assert sorted(k for k in live if live[k] != measured[k]) == geometry["changed_sources"]
    current_jobs = _check_edit_jobs(current, fresh, states, used | pid_jobs | geometry_jobs)
    assert len(past | old_jobs | prior_jobs | last_jobs | latest_jobs | pid_jobs | geometry_jobs | current_jobs) == 483

    scoped = EV / "g03-scope-edit/observations.json"
    assert lf(scoped) == "9eca976e14809f557c26d26a855849c0548fea3924b062ed5523d34b5926369b"
    replay = json.loads(scoped.read_bytes())
    assert replay["schema"] == 13 and replay["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert replay["source_before_after_equal"] and replay["source_file_count"] == 1333
    assert replay["measured_source"] == dict(
        current["measured_source"],
        actual_git_head="ee5d35c810e1eec60c47a9795940f082dfe33741",
        source_snapshot_sha256="ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1",
    )
    assert replay["previous_observations_sha256_lf"] == lf(updated)
    assert replay["previous_report_sha256_lf"] == lf(updated.with_name("report.md"))
    assert replay["report_sha256_lf"] == lf(scoped.with_name("report.md"))
    for key in ("task", "native_executed", "solver_executed", "failed_probe", "job_count", "node_set", "shell_set",
                "translate", "tolerance", "changed_coordinate_rows", "selection_manifest_sha256_lf"):
        assert replay[key] == current[key]
    checked = replay["modules_sha256_lf"]
    assert checked.keys() == live.keys() and len(checked) == 18
    assert sorted(k for k in live if live[k] != checked[k]) == replay["changed_sources"] == [
        "src/ls_prepost_mcp/domain/model/operations.py",
    ]
    history = past | old_jobs | prior_jobs | last_jobs | latest_jobs | pid_jobs | geometry_jobs | current_jobs
    # Reuse the same PID selections as the two previous editor checks. New edit jobs are mandatory.
    for row, prior_row in zip(replay["cases"], current["cases"], strict=True):
        assert row == dict(prior_row, runs=row["runs"])
        for profile, run in row["runs"].items():
            before = prior_row["runs"][profile]
            assert run["selection_sha256"] == before["selection_sha256"]
            assert run["selection_jobs"] == before["selection_jobs"]
            if "jobs" in run:
                assert run["prepared_sha256"] != before["prepared_sha256"]
    added = _check_edit_jobs(replay, fresh, states, used | history)
    assert len(history | added) == 523

    update = EV / "g03-set-validation-edit/observations.json"
    assert lf(update) == "c469fbd559d0067f10fce232eca104e31bbfe719b52924af760151ef9a132fbf"
    latest = json.loads(update.read_bytes())
    assert latest["schema"] == 14 and latest["tree"] == "a65b482710788d1c2250d84d62d5384235b52ff0"
    assert latest["source_before_after_equal"] and latest["source_file_count"] == 1349
    assert latest["measured_source"] == dict(
        replay["measured_source"],
        actual_git_head="b4574709761d16d133ba3e86a6c622023f97fef5",
        source_snapshot_sha256="bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496",
    )
    assert latest["previous_observations_sha256_lf"] == lf(scoped)
    assert latest["previous_report_sha256_lf"] == lf(scoped.with_name("report.md"))
    assert latest["report_sha256_lf"] == lf(update.with_name("report.md"))
    for key in ("task", "native_executed", "solver_executed", "failed_probe", "job_count", "node_set", "shell_set",
                "translate", "tolerance", "changed_coordinate_rows", "selection_manifest_sha256_lf"):
        assert latest[key] == replay[key]
    modules = latest["modules_sha256_lf"]
    assert modules.keys() == checked.keys()
    assert sorted(k for k in modules if checked[k] != modules[k]) == latest["changed_sources"] == [
        "src/ls_prepost_mcp/domain/model/operations.py", "src/ls_prepost_mcp/domain/model/sets.py",
    ]
    for row, prior_row in zip(latest["cases"], replay["cases"], strict=True):
        assert row == dict(prior_row, runs=row["runs"])
        for profile, run in row["runs"].items():
            before = prior_row["runs"][profile]
            assert run["selection_sha256"] == before["selection_sha256"]
            assert run["selection_jobs"] == before["selection_jobs"]
            if "jobs" in run:
                assert run["prepared_sha256"] != before["prepared_sha256"]
    edits = _check_edit_jobs(latest, fresh, states, used | history | added)
    assert len(history | added | edits) == 563

    evidence = EV / "g03-property-validation-edit/observations.json"
    assert lf(evidence) == "4c4bdac0b9c54d9b90147c89a77a279f02a94225896403746ec8c756117a73b4"
    current = json.loads(evidence.read_bytes())
    assert current["schema"] == 15 and current["tree"] == "256242729c50f184b4c1bdc64b631ebfb2a61b85"
    assert current["source_before_after_equal"] and current["source_file_count"] == 1353
    assert current["measured_source"] == dict(
        latest["measured_source"],
        actual_git_head="2d5d432e0bab94fb94d7b771a25aef5d08738874",
        source_snapshot_sha256="d80d00a2951fc179ad88442faa4878a2594b1b4d1c5c97dd47a239badc6c11d5",
    )
    assert current["previous_observations_sha256_lf"] == lf(update)
    assert current["previous_report_sha256_lf"] == lf(update.with_name("report.md"))
    assert current["report_sha256_lf"] == lf(evidence.with_name("report.md"))
    for key in ("task", "native_executed", "solver_executed", "failed_probe", "job_count", "node_set", "shell_set",
                "translate", "tolerance", "changed_coordinate_rows", "selection_manifest_sha256_lf"):
        assert current[key] == latest[key]
    sources = current["modules_sha256_lf"]
    assert sources.keys() == modules.keys()
    assert sorted(k for k in sources if sources[k] != modules[k]) == current["changed_sources"] == [
        "src/ls_prepost_mcp/model_target_tools.py",
    ]
    for name, token in sources.items():
        if name == "src/ls_prepost_mcp/model_target_tools.py":
            assert_save_schema_extension(ROOT / name, token)
        else:
            check_endpoint_source(name, token)
    for row, prior_row in zip(current["cases"], latest["cases"], strict=True):
        assert row == dict(prior_row, runs=row["runs"])
        for profile, run in row["runs"].items():
            before = prior_row["runs"][profile]
            assert run["selection_sha256"] == before["selection_sha256"]
            assert run["selection_jobs"] == before["selection_jobs"]
            if "jobs" in run:
                assert run["prepared_sha256"] != before["prepared_sha256"]
    new_jobs = _check_edit_jobs(current, fresh, states, used | history | added | edits)
    assert len(history | added | edits | new_jobs) == 603


def _check_edit_jobs(latest, last, state, used_jobs):
    jobs, summaries, contracts = set(), set(), set()
    for row, before, selection in zip(latest["cases"], last["cases"], state["cases"], strict=True):
        assert row == dict(before, runs=row["runs"]) and row["tag"] == selection["tag"]
        assert set(row["runs"]) == {"full", "compact"}
        for profile, run in row["runs"].items():
            previous = before["runs"][profile]
            assert run.keys() == previous.keys() and run["status"] == previous["status"]
            assert run["selection_jobs"] == selection["runs"][profile]
            assert run["selection_sha256"] != previous["selection_sha256"]
            assert re.fullmatch("[0-9a-f]{64}", run["selection_sha256"])
            summaries.add(run["selection_sha256"])
            if row["tag"] == "empty":
                assert run["status"] == "empty_selection_rejected" and "jobs" not in run
                continue
            assert run["status"] == "host_verified"
            assert set(run["jobs"]) == {"create", "move", "query", "preview"}
            assert re.fullmatch("[0-9a-f]{64}", run["prepared_sha256"])
            contracts.add(run["prepared_sha256"])
            for uid in run["jobs"].values():
                assert re.fullmatch("[0-9a-f]{32}", uid) and uid not in jobs
                jobs.add(uid)
    assert len(summaries) == 12 and len(contracts) == 10
    assert len(jobs) == 40 and jobs.isdisjoint(used_jobs)
    return jobs


def test_hat_probe_remains_separate_from_the_checked_replay():
    probe = DATA["failed_probe"]
    assert probe["tag"] == "hat-compact"
    assert probe["capture_snapshot_available"] is False
    assert probe["preexisting_generated_sid"] == 4700000
    assert probe["new_list_sid"] == DATA["shell_set"]
    assert probe["status"] == "rejected_before_translation"
    assert probe["reason"].startswith("*SET_SHELL_LIST_GENERATE_TITLE")
    assert {k: r["status"] for k, r in probe["jobs"].items()} == {
        "create_entities": "succeeded", "query_entities": "partial", "prepare_native_program": "prepared"}
    assert all(re.fullmatch("[0-9a-f]{32}", r["job_id"]) for r in probe["jobs"].values())
    assert re.fullmatch("[0-9a-f]{64}", probe["log_sha256"])
    assert CASES["hat"]["runs"]["compact"]["status"] == "host_verified"
