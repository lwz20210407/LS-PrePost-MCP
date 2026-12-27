"""G03. Bind downstream set, coordinate and macro receipts to the original deformed selection."""

import hashlib
import json
import re
from pathlib import Path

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
        assert lf(ROOT / name) == token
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
