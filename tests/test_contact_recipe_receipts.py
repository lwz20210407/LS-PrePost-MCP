"""P06. Verify the real count/dump sequence without re-launching a native executable."""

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
REPORT = "docs/decisions/evidence/p06-contact-recipes/report.md"
ARCHIVE = (PROJECT / REPORT).with_name("recipes.json")
VERSIONS = [f"4.{i}.0.1" for i in range(10, 15)]
ORIGINAL = {"contact_check_nodes", "contact_check_parts"}
# This commit contains byte-equivalent LF copies of the two original Python files.
# It is not the dirty checkout recorded by the first native run.
ARCHIVED_CODE = "40abab685d813671d62a8133e4c0bee7c648ec76"
ORIGINAL_PYTHON = {
    "src/ls_prepost_mcp/automation/contact_check.py": "d2beaa1d4f7fb27aced93d46a4ce4752a952aed0dfa36177fb01c4088a7d54b9",
    "tests/test_contact_check_recipe.py": "1343df32e947381f1038fe263071b586ce562570fc911eb1ef7bb6202adf8fc9",
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def test_original_contact_checker_and_driver_match_archived_code():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=PROJECT, timeout=20)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Original source objects require full Git history")
    for name, digest in ORIGINAL_PYTHON.items():
        assert sha(git("show", ARCHIVED_CODE + ":" + name).replace(b"\r\n", b"\n")) == digest


def test_bound_source_and_verified_launch_mode(tmp_path):
    raw = ARCHIVE.read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == "77b91d044dc2e5cca3f1fde9d33ff6ea57360c89d948604b4bc88d1fe44eef5a"
    data = json.loads(raw)
    assert data["schema"] == 1 and data["fixture_sha256"] == sha(fixture())
    assert data["read_only"] is True and data["solver_run"] is data["repair_performed"] is False
    context = data["measured_source"]
    assert context["actual_git_head"] == "82a17e5e5614b0d562a32cee0574d9772ae04c2a"
    assert context["git_tree"] == "d154ddb3187377f4a8ab5763c1ff3b9d3c3dd41a"
    assert context["source_file_count"] == 1026 and context["working_tree_dirty"] is True
    source = context["source_files"]
    assert {name: source[name]["sha256_lf"] for name in ORIGINAL_PYTHON} == ORIGINAL_PYTHON
    for recipe in ORIGINAL:
        name = f"src/ls_prepost_mcp/native/recipes/{recipe}/template.cfile"
        assert sha((PROJECT / name).read_bytes().replace(b"\r\n", b"\n")) == source[name]["sha256_lf"]
    assert set(contact.FAMILIES) == ORIGINAL | {
        "contact_check_eroding", "contact_check_part_sets", "contact_check_segment_sets"}
    published = Service(Settings(tmp_path)).find_recipe(task_id="P06")
    expected = set()
    for recipe in contact.FAMILIES:
        spec, *_ = load_recipe(ROOT / recipe / "recipe.yaml")
        if spec.versions_verified and spec.l2_case:
            expected.add(recipe)
    assert len(published) == len(expected) and {row["reference"] for row in published} == expected
    results = [row for row in published if row["reference"] in ORIGINAL]
    assert len(results) == 2 and {row["reference"] for row in results} == ORIGINAL
    for row in results:
        assert row["tier"] == "T2" and row["versions_verified"] == VERSIONS
        assert row["execution_modes"]["c_nographics"] == dict(
            status="verified", by_version=dict.fromkeys(VERSIONS, "verified"), evidence=REPORT)
        assert row["execution_modes"]["runc"]["status"] == "unverified"
        assert row["l2_case"].startswith("tests/test_contact_check_recipe.py::test_contact_check_native[")


def test_p06_replays_five_file_versions_each_with_gap_and_overlap():
    data = json.loads(ARCHIVE.read_bytes())
    runs = data["runs"]
    assert len(runs) == 10
    assert {(r["file_version"], r["recipe"]) for r in runs} == {
        (v, name) for name in ORIGINAL for v in VERSIONS}
    seen, times, reports, executables = set(), [], {}, {}

    def fresh(uid):
        assert re.fullmatch("[a-f0-9]{32}", uid) and uid not in seen
        seen.add(uid)

    for row in runs:
        name, version = row["recipe"], row["file_version"]
        parts = name == "contact_check_parts"
        assert row["profile"] == ("full" if parts else "compact")
        assert row["parameters"] == (dict(slave_part=42, master_part=21) if parts else dict(node_set=31, master_part=21))
        spec, template, *_ = load_recipe(ROOT / name / "recipe.yaml")
        assert spec.task_id == "P06" and spec.channel == "cfile"
        commands = render_cfile(template, row["parameters"]).splitlines()
        assert [e["operation"] for e in row["edits"]] == ["mesh_ops", "create_entities", "mesh_ops"]
        assert len({e["model_sha256"] for e in row["edits"]}) == 3
        for edit in row["edits"]:
            fresh(edit["job_id"])
        for moved, key in enumerate(("gap", "overlap")):
            case = row[key]
            assert case["check_status"] == ("failed" if moved else "passed")
            assert len(case["steps"]) == moved + 1
            assert (case["report_sha256"] is not None) is bool(moved)
            if moved:
                assert re.fullmatch("[a-f0-9]{64}", case["report_sha256"])
                assert reports.setdefault(name, case["report_sha256"]) == case["report_sha256"]
            for dump, job in enumerate(case["steps"]):
                fresh(job["job_id"])
                fresh(job["prepared"])
                assert job["phase"] == ("dump" if dump else "count")
                code = "\n".join([*commands, *([contact.DUMP] if dump else [])]) + "\n"
                assert job["program_sha256"] == sha(code.encode("ascii"))
                assert job["model_sha256"] == row["edits"][1 + moved]["model_sha256"]
                assert job["file_version"] == version and job["runtime_verified"] is False
                conflict = version in VERSIONS[:2]
                assert job["fixed_file_version"] == ("4.9.0.1" if conflict else version)
                assert job["resource_conflict"] is conflict
                assert executables.setdefault(version, job["executable_sha256"]) == job["executable_sha256"]
                assert job["counts"] == dict(nodes=77, elements=24, states=1)
                assert job["launch_mode"] == "c" and job["isolation"] == "windows_job" and job["process_id"] > 0
                assert job["returncode"] == 0 and job["engine_status"] == "unverified"
                assert job["timed_out"] is job["graphics"] is job["source_modified"] is False
                assert job["count"] == len(case["nodes"]) == (9 + int(parts)) * moved
                assert job["max_depth"] == max((r["depth"] for r in case["nodes"]), default=0.)
                times.append((datetime.fromisoformat(job["started_at"]), datetime.fromisoformat(job["finished_at"])))
            host = {r["node"]: r["depth"] for r in case["host_a_to_b"]}
            assert sorted(host) == list(range(101, 110)) * moved
            assert sorted(r["node"] for r in case["nodes"] if r["side"] == "A") == sorted(host)
            assert [r["node"] for r in case["nodes"] if r["side"] == "B"] == ([38] if moved and parts else [])
            for node in case["nodes"]:
                x, y, z = node["vector"]
                assert x == y == 0 and abs(z) == node["depth"] and abs(abs(z) - .4) <= 1.1e-5
                if node["side"] == "A":
                    assert z < 0 and abs(host[node["node"]] + z) <= 1.1e-5
                else:
                    assert z > 0
    assert len(seen) == 90 and len(times) == 30
    assert len(set(executables.values())) == 5 and len(set(reports.values())) == 2
    assert all(t[0] < t[1] <= nxt[0] < nxt[1] for t, nxt in zip(sorted(times), sorted(times)[1:]))
