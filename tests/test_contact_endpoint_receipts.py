"""Bind Contact Check to its recorded GUI forms, native passes and directional limits."""

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

import pytest

from examples.workflows.fixture_roundtrip import fixture
from ls_prepost_mcp.automation import contact_check as contact
from ls_prepost_mcp.automation.recipes import ROOT, load_recipe
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.service import Service
from tests.contact_audit_scope import check_source, raw
from tests.mixed_pick_evidence import before_mixed_picks
from tests.p06_p09_replay import check_after_d62

PROJECT = Path(__file__).resolve().parents[1]
REPORT = "docs/decisions/evidence/p06-contact-endpoints/report.md"
PRIOR = "docs/decisions/evidence/p06-contact-recipes/report.md"
ARCHIVE = (PROJECT / REPORT).with_name("recipes.json")
PREVIOUS = (PROJECT / PRIOR).with_name("recipes.json")
DATA = json.loads(ARCHIVE.read_bytes())
REPLAY = ARCHIVE.parents[1] / "p06-contact-t2-replay" / "recipes.json"
LATEST = json.loads(REPLAY.read_bytes())
IDENTIFIED_FILE = ARCHIVE.parents[1] / "p06-identified-contact-replay" / "recipes.json"
IDENTIFIED = json.loads(IDENTIFIED_FILE.read_bytes())
CHECKER = "src/ls_prepost_mcp/automation/contact_check.py"
VERSIONS = [f"4.{n}.0.1" for n in range(10, 15)]
OLD = {"contact_check_parts", "contact_check_nodes"}
FORMS = {
    "contact_check_parts": ("full", dict(slave_part=42, master_part=21), (3, 3)),
    "contact_check_nodes": ("compact", dict(node_set=31, master_part=21), (4, 3)),
    "contact_check_eroding": ("full", dict(slave_part=42, master_part=21), (3, 3)),
    "contact_check_part_sets": ("compact", dict(slave_part_set=71, master_part_set=83), (2, 2)),
    "contact_check_segment_sets": ("full", dict(slave_segment_set=71, master_segment_set=83), (0, 0)),
}
DRIVER = "tests/test_contact_check_recipe.py"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def lf(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def measured_yaml(path):
    # The three candidates were promoted only after all five serial captures.
    text = lf(path).decode()
    if path.parent.name not in OLD:
        verified = "versions_verified: [" + ", ".join(VERSIONS) + "]\n"
        verified += "execution_modes:\n  c_nographics:\n    status: verified\n    by_version:\n"
        verified += "".join(f"      {v}: verified\n" for v in VERSIONS)
        verified += f"    evidence: {REPORT}\n"
        original = "versions_verified: []\nexecution_modes:\n  c_nographics:\n    status: unverified\n"
        assert text.count(verified) == 1
        text = text.replace(verified, original + f"    evidence: {DRIVER}\n")
    return text.encode()


def test_bound_source_and_promoted_modes(tmp_path):
    assert sha(lf(ARCHIVE)) == "6bef3f2ee318c04d2369fc21d697ea677daecd7667842365ca5c1c242232f17a"
    assert DATA["previous_sha256_lf"] == sha(lf(PREVIOUS))
    assert DATA["schema"] == 2 and DATA["task"] == "P06" and DATA["fixture_sha256"] == sha(fixture())
    assert DATA["read_only"] is True and DATA["solver_run"] is DATA["repair_performed"] is False
    context = DATA["measured_source"]
    assert context["actual_git_head"] == "2ff49dce12ec213b0e5f0959ad4149cbeb2840ef"
    assert context["git_tree"] == "e4ebdd9b261fb986ec138cd0a6b6cbdc3e9f4dd0"
    assert context["source_snapshot_sha256"] == "9fbc66ed98d31c0d987b841bb1760d6c9ac4811cdee49e729839c1a6e7ecc34f"
    assert context["source_file_count"] == 1095 and context["working_tree_dirty"] is False
    assert context["git_diff_sha256"] == sha(b"")
    files = context["source_files"]
    # The later driver adds a separate check_model entry. Both share the same fixture and parameters.
    assert files[DRIVER]["sha256_lf"] == "9f8fcf7a01de9d7193f9634eb43cfc50b86f23ac4864ccdc17e85659c6271c47"
    driver = lf(PROJECT / DRIVER)
    check_after_d62(DRIVER, "7dcb2428e4a1c6196c58d25f0f2cb171de1663cc8af0606498bf6b362b4a036a")
    assert sha(driver.split(b"async def exercise(")[0]) == "5198435526eb1867534376d41c5e334314dd817674661f02b94ad00e3634a236"
    assert len(files) == 16 and "src/ls_prepost_mcp/automation/contact_check.py" in files
    check_replay_source(files)
    found = Service(Settings(tmp_path)).find_recipe(task_id="P06")
    assert {row["reference"] for row in found} == set(contact.FAMILIES) == set(FORMS)
    for row in found:
        name = row["reference"]
        assert row["tier"] == "T2" and row["versions_verified"] == VERSIONS
        assert row["execution_modes"]["c_nographics"] == dict(
            status="verified", by_version=dict.fromkeys(VERSIONS, "verified"), evidence=PRIOR if name in OLD else REPORT)
        assert row["execution_modes"]["runc"]["status"] == "unverified"
        assert row["l2_case"] == f"{DRIVER}::test_contact_check_native[{name.removeprefix('contact_check_')}]"
        assert (PROJECT / row["execution_modes"]["c_nographics"]["evidence"]).is_file()


def check_replay_source(original):
    assert sha(lf(REPLAY)) == "a982562217ccdc65665f5de65063c41e88ab464e68e5b84aa4217dea3f0cd10c"
    assert LATEST["schema"] == 3 and LATEST["previous_sha256_lf"] == sha(lf(ARCHIVE))
    for key in ("task", "read_only", "solver_run", "repair_performed", "fixture_sha256"):
        assert LATEST[key] == DATA[key]
    assert LATEST["executable_plan_sha256"] == "3efc79311b508fbaa4e0a9b7b8ae31fe4979c95478b960c5858b9aa0e38e4dfd"
    context = LATEST["measured_source"]
    assert context["actual_git_head"] == "b946e7b515ffe656b47f4b25f36d8f148b241640"
    assert context["git_tree"] == "f3fdeb79e4812d94d75025cc13fa8c25a0e22401"
    assert context["source_snapshot_sha256"] == "56e84cec7e53f2d1d6753b0d173b2165d2ae8b1bf536475063dc1daefbe1212b"
    assert context["source_file_count"] == 1181 and context["working_tree_dirty"] is False
    assert context["git_diff_sha256"] == sha(b"")
    files = context["source_files"]
    assert files.keys() == original.keys()
    updated = {
        "src/ls_prepost_mcp/automation/recipes.py": "7811e1c5a7725437aa4b680cd03f905ad74949726d9425b1f6c5ce560f2c33af",
        "src/ls_prepost_mcp/script_tools.py": "9b14932697134b5299bf184ca9a8e9609614e7fedcbe7598cc9ba67f0b3d49eb",
    }
    promoted = {f"src/ls_prepost_mcp/native/recipes/{name}/recipe.yaml" for name in set(FORMS) - OLD}
    assert {k for k in files if files[k] != original[k]} == set(updated) | promoted | {DRIVER}
    check_identified_source(files)
    for name, info in files.items():
        if name == DRIVER:
            assert info["sha256_lf"] == "e200efcc0bc7abc6281ee8829ea0a850b3736f7bf4030cd8f9284174118e45a5"
            continue
        if name == CHECKER:
            assert info == original[name]
            assert info["sha256_lf"] == "93b92f8fcdc6578af6683de59b135bc61e49ca61875a39aba62513a1b26fa64a"
            continue
        path = PROJECT / name
        check_source(name, info["sha256_lf"])
        if name == "src/ls_prepost_mcp/native/commands.py":
            revision = DATA["measured_source"]["actual_git_head"]
            assert sha(raw(revision, name)) == original[name]["sha256_lf"] == info["sha256_lf"]
            assert sha(lf(path)) == "75e680294fd880c6898fd3aba8ec8d8351d9fc74625430e311ac2b8c733d1fcf"
        elif name in updated:
            assert original[name]["sha256_lf"] == updated[name]
        else:
            before = measured_yaml(path) if path.name == "recipe.yaml" else before_mixed_picks(path)
            assert sha(before) == original[name]["sha256_lf"]


def test_gui_observations_replay_the_recorded_contact_only_with_changed_side_ids():
    records = DATA["gui_records"]
    assert records["file_version"] == "4.13.0.1" and records["gui_title_version"] == "4.13.4"
    assert records["source"] == "a4f39922f9941ded1c950ecef9f7f10bb503c3af"
    assert records["executable_sha256"] == DATA["versions"][records["file_version"]]["executable_sha256"]
    assert len(records["observations"]) == 3
    assert {r["recipe"] for r in records["observations"]} == set(FORMS) - OLD
    for row in records["observations"]:
        name = row["recipe"]
        gui = row["gui"]
        assert row["source_unchanged"] is row["preferences_unchanged"] is True
        assert row["controls"] == dict(selected=1, penet=True, crossed_edges=False, check_only=True)
        assert gui["pid"] > 0 and row["batch_pid"] > 0
        for key in ("cfile", "msg", "selected", "checked", "model"):
            assert re.fullmatch("[0-9a-f]{64}", gui[f"{key}_sha256"])
        _, params, _ = FORMS[name]
        original = (2, 1) if name == "contact_check_eroding" else (1, 2)
        _, template, *_ = load_recipe(ROOT / name / "recipe.yaml")
        assert render_cfile(template, dict(zip(params, original, strict=True))).splitlines() == [
            *contact.SETUP, gui["command"]]
        for run in (r for r in DATA["runs"] if r["recipe"] == name):
            case = run["overlap"]
            assert case["keyword"] == "*CONTACT_" + gui["keyword"]
            assert case["report_sha256"] == row["batch_report_sha256"]
            assert case["steps"][1]["peak_display"] == gui["peak"]


def check_sides(case, name, moved):
    one_way = name == "contact_check_nodes"
    segments = name == "contact_check_segment_sets"
    rows = case["nodes"]
    a = list(range(101, 110)) * moved
    b = [38] if moved and not one_way else []
    assert len(rows) == len(a) + len(b)
    assert [n["node"] for n in rows if n["side"] == "A"] == a
    assert [n["node"] for n in rows if n["side"] == "B"] == b
    native = {n["node"]: n["depth"] for n in rows}
    for node in rows:
        nid = node["node"]
        expected = {38: .399994, 105: .399997}.get(nid, .399990 if nid % 2 else .399996)
        depth = .4 if segments else expected
        assert node["vector"] == [0, 0, depth if nid == 38 else -depth]
        assert node["depth"] == depth and abs(depth - .4) <= 1.1e-5
    covered = case["host_coverage"]
    assert covered["complete"] and covered["status"] == "passed" and covered["not_checked_contacts"] == 0
    assert covered["total_contacts"] == covered["evaluated_contacts"] == 1
    assert covered["candidate_nodes_found"] == covered["candidate_nodes_reported"] == len(a)
    assert covered["budget_used"]["max_slave_nodes"] == (9 if one_way else 26)
    reverse = case["host_b_to_a"]
    if one_way:
        assert reverse is case["comparison_b_to_a"] is None
    else:
        assert reverse["direction"] == "B_to_A" and reverse["complete"] is reverse["native_verified"] is False
        assert reverse["coverage"] == dict(slave_nodes=50, nearest_feature_evaluated=18, unsearched_slave_nodes=32)
        assert reverse["candidates_found"] == len(b)
        comparison = case["comparison_b_to_a"]
        assert comparison["complete"] is False and comparison["native_count"] == len(b)
        assert set(comparison) == {"complete", "native_count", "matched"}
    assert case["comparison_a_to_b"]["host_only"] == case["comparison_a_to_b"]["native_only"] == []
    assert case["comparison_a_to_b"]["native_only_count"] == 0
    for direction, ids in (("a_to_b", a), ("b_to_a", b)):
        if one_way and direction == "b_to_a":
            continue
        candidates = case["host_a_to_b"] if direction == "a_to_b" else reverse["candidates"]
        host = {v["node"]: v["depth"] for v in candidates}
        assert len(candidates) == len(ids) and sorted(host) == ids
        assert all(abs(v - .4) < 1e-12 for v in host.values())
        matches = case[f"comparison_{direction}"]["matched"]
        assert [r["node"] for r in matches] == ids
        for row in matches:
            nid = row["node"]
            assert row["native_minus_host"] == native[nid] - host[nid]
            assert abs(row["native_minus_host"]) <= 1.1e-5


def job_ids(rows):
    ids = [edit["job_id"] for r in rows for edit in r["edits"]]
    ids.extend(j[k] for r in rows for mode in ("gap", "overlap") for j in r[mode]["steps"] for k in ("job_id", "prepared"))
    assert all(re.fullmatch("[0-9a-f]{32}", value) for value in ids)
    assert len(set(ids)) == len(ids) == len(rows) * 9
    return set(ids)


def test_t2_replay_has_distinct_jobs_and_preserves_all_comparison_results():
    assert job_ids(LATEST["runs"]).isdisjoint(job_ids(DATA["runs"]))
    prior = {(r["file_version"], r["recipe"]): r for r in DATA["runs"]}
    for row in LATEST["runs"]:
        version = row["file_version"]
        info = LATEST["versions"][version]
        assert info["raw_files"] == 469
        for key in ("raw_inventory_sha256", "pytest_report_sha256", "wrapper_sha256"):
            assert re.fullmatch("[0-9a-f]{64}", info[key])
        before = prior[version, row["recipe"]]
        assert [e["model_sha256"] for e in row["edits"]] == [e["model_sha256"] for e in before["edits"]]
        for mode in ("gap", "overlap"):
            assert row[mode].keys() == before[mode].keys()
            assert {k for k in row[mode] if row[mode][k] != before[mode][k]} == {"recipe_result_sha256", "steps"}


def check_identified_source(files):
    assert sha(lf(IDENTIFIED_FILE)) == "576791418882d7efa3fd6395d18527c809f7f9dbd77981f0d138218f6ac8fce7"
    assert IDENTIFIED["schema"] == 4 and IDENTIFIED["mode"] == "t2"
    assert IDENTIFIED["previous_sha256_lf"] == sha(lf(REPLAY))
    assert IDENTIFIED["driver"] == "d3ab0b34b93d5290d1375a17ec5e8b04a60c6bd00e13964e59627b824fd79e6a"
    for key in ("task", "read_only", "solver_run", "repair_performed", "fixture_sha256", "executable_plan_sha256"):
        assert IDENTIFIED[key] == LATEST[key]
    context = IDENTIFIED["measured_source"]
    assert context["actual_git_head"] == "65c6664aa31bd18ea0d82a476e1b49158b7da6cd"
    assert context["git_tree"] == "6361b011f11d0a5d4bbb301c132638fed6a5238c"
    assert context["source_snapshot_sha256"] == "4fe13d201ff17c7627394d750de59fbe4b58796e8fdab86a9abd84b515731937"
    assert context["source_file_count"] == 1188 and context["working_tree_dirty"] is False
    assert context["git_diff_sha256"] == sha(b"")
    active = context["source_files"]
    assert set(active) == set(files) | {
        "src/ls_prepost_mcp/domain/model/contact.py", "src/ls_prepost_mcp/model_target_tools.py"}
    assert len(active) == 18 and {key for key in files if active[key] != files[key]} == {DRIVER, CHECKER}
    assert active[CHECKER]["sha256_lf"] == "261be07d38f172833d626c5205e043c567afd7b515c8d327fe9988a28f647b3b"
    # The next capture fixes the CID suffix parser. Keep both measured implementations pinned.
    options = IDENTIFIED_FILE.with_name("options.json")
    assert sha(lf(options)) == "64a6b4562c0ca0243fe5cb5dfc11c710af546aeeec312cccf4026dcff0f5967d"
    current = json.loads(options.read_bytes())["measured_source"]["source_files"]
    assert {name for name in active if current[name] != active[name]} == {CHECKER}
    assert current[CHECKER]["sha256_lf"] == "0614f1f6287f5be7c8b32f2c923a75c1412c9fc06db52a9ab52e9cd51645273e"
    for name, info in current.items():
        check_source(name, info["sha256_lf"])


def test_identified_checker_preserves_the_five_default_cards_and_every_direction():
    ids = job_ids(IDENTIFIED["runs"])
    assert ids.isdisjoint(job_ids(LATEST["runs"]) | job_ids(DATA["runs"]))
    lookup = {(r["file_version"], r["recipe"]): r for r in LATEST["runs"]}
    for case in IDENTIFIED["runs"]:
        version, recipe = case["file_version"], case["recipe"]
        info = IDENTIFIED["versions"][version]
        assert info["raw_files"] == 469
        for key in ("raw_inventory_sha256", "pytest_report_sha256", "wrapper_sha256", "binding_sha256", "config_sha256"):
            assert re.fullmatch("[0-9a-f]{64}", info[key])
        prior = lookup[version, recipe]
        assert [e["model_sha256"] for e in case["edits"]] == [e["model_sha256"] for e in prior["edits"]]
        assert case["identifier"] is None and case["erosop"] is False
        for moved, stage in enumerate(("gap", "overlap")):
            now, old = case[stage], prior[stage]
            assert now["operation"] == "run_recipe" and now["contact_id"] is now["erosop"] is None
            assert now["model_sha256"] == now["saved_model_sha256"] == case["edits"][1 + moved]["model_sha256"]
            assert {k for k in old if now[k] != old[k]} == {"steps", "recipe_result_sha256"}
            assert re.fullmatch("[0-9a-f]{64}", now["reply_sha256"])


@pytest.mark.parametrize("archive", [DATA, LATEST, IDENTIFIED], ids=["original", "replay", "identified"])
def test_count_then_dump_across_five_serial_versions(archive):
    runs = archive["runs"]
    previous = json.loads(PREVIOUS.read_bytes())["runs"]
    assert len(previous) == 10 and len(runs) == 25
    assert job_ids(runs).isdisjoint(job_ids(previous))
    assert {(r["file_version"], r["recipe"]) for r in runs} == {(v, name) for v in VERSIONS for name in FORMS}
    assert archive["executable_sha256_source"] == "audit_readback_after_size_mtime_check"
    assert set(archive["versions"]) == set(VERSIONS)
    assert len({v["executable_sha256"] for v in archive["versions"].values()}) == 5
    times, checksums = [], {}
    for row in runs:
        version, name = row["file_version"], row["recipe"]
        version_info = archive["versions"][version]
        assert version_info["executable_size"] > 64 * 1024**2 and version_info["executable_mtime_ns"] > 0
        earlier = {r["recipe"]: r for r in previous if r["file_version"] == version}
        assert {r["gap"]["steps"][0]["executable_sha256"] for r in earlier.values()} == {version_info["executable_sha256"]}
        profile, parameters, types = FORMS[name]
        assert row["profile"] == profile and row["parameters"] == parameters
        assert [e["operation"] for e in row["edits"]] == ["mesh_ops", "create_entities", "mesh_ops"]
        assert len({e["model_sha256"] for e in row["edits"]}) == 3
        _, template, *_ = load_recipe(ROOT / name / "recipe.yaml")
        commands = render_cfile(template, parameters).splitlines()
        for moved, mode in enumerate(("gap", "overlap")):
            case = row[mode]
            assert contact.recipe_for(case["keyword"], *types) == (name, *parameters)
            assert case["command"] == commands[-1] and commands[:-1] == contact.SETUP
            assert case["execution_accepted"] is True and case["check_status"] == ("failed" if moved else "passed")
            assert len(case["steps"]) == 1 + moved
            if name in earlier:
                for key in ("nodes", "host_a_to_b", "check_status", "report_sha256"):
                    assert case[key] == earlier[name][mode][key]
            check_sides(case, name, moved)
            if moved:
                assert re.fullmatch("[0-9a-f]{64}", case["report_sha256"])
                assert checksums.setdefault(name, case["report_sha256"]) == case["report_sha256"]
            else:
                assert case["report_sha256"] is None
            for dump, job in enumerate(case["steps"]):
                expected = "\n".join([*commands, *([contact.DUMP] if dump else [])]) + "\n"
                assert job["program_sha256"] == sha(expected.encode("ascii"))
                assert job["model_sha256"] == row["edits"][1 + moved]["model_sha256"]
                assert job["executable_sha256"] == version_info["executable_sha256"]
                assert job["file_version"] == version and job["runtime_verified"] is False
                assert job["resource_conflict"] is (version in VERSIONS[:2])
                assert job["fixed_file_version"] == ("4.9.0.1" if version in VERSIONS[:2] else version)
                assert job["launch_mode"] == "c" and job["isolation"] == "windows_job" and job["process_id"] > 0
                assert job["returncode"] == 0 and job["engine_status"] == "unverified"
                assert job["timed_out"] is job["graphics"] is job["source_modified"] is False
                assert job["counts"] == dict(nodes=77, elements=24, states=1)
                assert job["phase"] == ("dump" if dump else "count") and job["count"] == len(case["nodes"])
                assert job["max_depth"] == max((n["depth"] for n in case["nodes"]), default=0.)
                assert job["peak_display"] == (str(job["max_depth"]) if moved else None)
                times.append((datetime.fromisoformat(job["started_at"]), datetime.fromisoformat(job["finished_at"])))
    assert len(set(checksums.values())) == 3 and len(times) == 75
    assert all(a[0] < a[1] <= b[0] < b[1] for a, b in zip(sorted(times), sorted(times)[1:]))


@pytest.mark.parametrize("a,b", [(0, False), (False, 0), (2.0, 2), (2, "2"), (2, 3), (3, 0), (4, 3)])
def test_contact_dispatch_never_coerces_unknown_or_mixed_surface_types(a, b):
    with pytest.raises(ValueError, match="No recorded Contact Check"):
        contact.recipe_for("*CONTACT_AUTOMATIC_SURFACE_TO_SURFACE", a, b)
