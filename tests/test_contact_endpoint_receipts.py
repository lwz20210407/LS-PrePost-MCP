"""Bind Contact Check to its recorded GUI forms, native passes and directional limits."""

import ast
import hashlib
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from examples.workflows.fixture_roundtrip import fixture
from ls_prepost_mcp.automation import contact_check as contact
from ls_prepost_mcp.automation.recipes import ROOT, load_recipe
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.service import Service

PROJECT = Path(__file__).resolve().parents[1]
REPORT = "docs/decisions/evidence/p06-contact-endpoints/report.md"
PRIOR = "docs/decisions/evidence/p06-contact-recipes/report.md"
ARCHIVE = (PROJECT / REPORT).with_name("recipes.json")
PREVIOUS = (PROJECT / PRIOR).with_name("recipes.json")
DATA = json.loads(ARCHIVE.read_bytes())
REPLAY = ARCHIVE.parents[1] / "p06-contact-t2-replay" / "recipes.json"
LATEST = json.loads(REPLAY.read_bytes())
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
    assert sha(driver) in {files[DRIVER]["sha256_lf"], "e200efcc0bc7abc6281ee8829ea0a850b3736f7bf4030cd8f9284174118e45a5"}
    assert sha(driver.split(b"async def exercise(")[0]) == "21c8ddb1ceffb3d607ee53a93a88e16c2682090c66ed4b19bcaa28cae384e2bb"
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


def _method(cls, name):
    found, = [node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == name]
    return found


def _strip_discovery(module, new):
    cls, = [n for n in module.body if isinstance(n, ast.ClassDef) and n.name == "RecipeTools"]
    cls.body.remove(_method(cls, "find_recipe"))
    helpers = {"_requested_yaml", "_candidate_issue"}
    if new:
        warnings, = [node for node in module.body if isinstance(node, ast.Import)
                     and len(node.names) == 1 and node.names[0].name == "warnings"]
        module.body.remove(warnings)
        for helper in helpers:
            module.body.remove(_method(module, helper))
    excluded = {"warnings", "find_recipe"} | helpers
    assert not any((isinstance(n, ast.Name) and n.id in excluded) or
                   (isinstance(n, ast.Attribute) and n.attr in excluded) for n in ast.walk(module))


def check_discovery_delta(path, recorded):
    """Prove that only discovery changed and keep the original replay bytes pinned."""
    revision = "697188c77e727eee002844d48a96843b3463853b"
    raw = subprocess.check_output(["git", "show", f"{revision}:{path}"], cwd=PROJECT, timeout=30)
    old = raw.replace(b"\r\n", b"\n")
    active = lf(PROJECT / path)
    assert sha(old) == recorded == "4334cbd6e362236ce4b8becb476a8e67b356e2885ccd8de8f09514e9f5a46b5c"
    assert sha(active) == "b1cf21ff605dd421e25a89f9c815cce6bd9f15c94cc5015309e0a1b71f495bbf"
    before, after = map(ast.parse, (old, active))
    _strip_discovery(before, False)
    _strip_discovery(after, True)
    assert ast.dump(before) == ast.dump(after)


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
    for name, info in files.items():
        path = PROJECT / name
        if name == "src/ls_prepost_mcp/automation/recipes.py":
            check_discovery_delta(name, info["sha256_lf"])
        else:
            assert sha(lf(path)) == info["sha256_lf"]
        if name in updated:
            assert original[name]["sha256_lf"] == updated[name]
        elif name != DRIVER:
            before = measured_yaml(path) if path.name == "recipe.yaml" else lf(path)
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


@pytest.mark.parametrize("archive", [DATA, LATEST], ids=["original", "replay"])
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
