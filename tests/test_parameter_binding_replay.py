"""Check the Bolt A parameter sources and the nine material references on five builds."""

import ast
import hashlib
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from examples.workflows import material_bindings
from ls_prepost_mcp import model_recipes

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
PLAN = "c9d9643ac024cd002f30b12a759fd19c8a3f45306e5a655cd660914123e6eb65"
HOST = EV / "p03-recipe-isolation/host.json"
VALIDATOR = "src/ls_prepost_mcp/automation/recipes.py"
CAPTURE = "252b583f2c21a72394e53e62c026f68c8f8605d9"
PROOFS = {
    "p02": ("p02-parameter-replay", "e811e180f72a22c7bffeb13e43ad8fa2f8717b4bb659bb7afd41ea2328fd7905"),
    "p03": ("p03-binding-replay", "96088226a41d8f85a4b2e9e092ba1c2dde4cbe8d7f1325b2c6bc94549f26ffd4"),
}


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def proof(task):
    name, token = PROOFS[task]
    path = EV / name / "evidence.json"
    previous = EV / f"{task}-five-builds/evidence.json"
    assert digest(path) == token
    raw = path.read_text(encoding="utf8")
    assert not re.search(r"(?<!\w)[a-zA-Z]:[\\/]|/Users/|/home/|\\\\", raw)
    data = json.loads(raw)
    old = json.loads(previous.read_bytes())
    assert data["schema"] == 1 and data["task"] == task.upper() and data["previous_sha256_lf"] == digest(previous)
    source = data["source"]
    assert source["head"] == "b946e7b515ffe656b47f4b25f36d8f148b241640"
    assert source["tree"] == "f3fdeb79e4812d94d75025cc13fa8c25a0e22401"
    assert source["snapshot"] == "56e84cec7e53f2d1d6753b0d173b2165d2ae8b1bf536475063dc1daefbe1212b"
    assert source["plan"] == PLAN and source["count"] == 1181 and source["dirty"] is False
    assert source["diff"] == hashlib.sha256(b"").hexdigest()
    assert data["originals_unchanged"] and not data["solver_executed"]
    for file, expected in source["sources_lf"].items():
        if task == "p03" and file == VALIDATOR:
            assert expected == "4334cbd6e362236ce4b8becb476a8e67b356e2885ccd8de8f09514e9f5a46b5c"
        else:
            assert digest(ROOT / file) == expected
    assert [r["profile"] for r in data["host"]] == ["full", "compact"]
    assert [r["version"] for r in data["runs"]] == ["4.13.0.1", "4.14.0.1", "4.10.0.1", "4.11.0.1", "4.12.0.1"]
    earlier = {r["version"]: r for r in old["runs"]}
    actions = ["inspect_model", "inspect_model"] * 2 if task == "p02" else ["inspect_model"] * 2 + ["export_keyword"]
    intervals = []
    jobs = set()
    for row in data["host"] + data["runs"]:
        assert all(re.fullmatch("[0-9a-f]{64}", row[k]) for k in ("checks_sha256", "raw_report_sha256"))
        assert len(set(row["jobs"])) == len(row["jobs"])
        for uid in row["jobs"]:
            assert uid not in jobs and re.fullmatch("[0-9a-f]{32}", uid)
            jobs.add(uid)
        if "version" not in row:
            assert "native" not in row
            continue
        prior = earlier[row["version"]]
        assert row["profile"] == prior["profile"]
        assert row["exe_sha256"] == prior["exe_sha256"] and row["cfg_sha256"] == prior["config_sha256"]
        assert [s["action"] for s in row["native"]] == actions
        for entry in row["native"]:
            assert entry["job"] in row["jobs"] and entry["pid"] > 0 and entry["engine"] == "unverified"
            assert re.fullmatch("[0-9a-f]{64}", entry["manifest"])
            begin, end = (datetime.fromisoformat(entry[k]) for k in ("started", "ended"))
            assert datetime.fromisoformat(row["started"]) <= begin < end <= datetime.fromisoformat(row["ended"])
            intervals.append((begin, end))
    assert len(jobs) == data["job_count"] == (58 if task == "p02" else 83)
    assert len(intervals) == data["native_count"] == (20 if task == "p02" else 15)
    assert all(a[1] <= b[0] for a, b in zip(intervals, intervals[1:]))
    assert jobs.isdisjoint(re.findall(r"\b[0-9a-f]{32}\b", previous.read_text(encoding="utf8")))
    return old, data


def test_parameter_and_expression_use_the_definition_and_field_lines_from_bolt_a():
    old, data = proof("p02")
    for row in data["host"] + data["runs"]:
        assert row["units"] == "kg-mm-ms" and re.fullmatch("[0-9a-f]{64}", row["parameter_reads_sha256"])
        assert len(row["edits"]) == 3
        assert row["target_sha256"] == [old["field"], old["insert"], old["field"]]
        for field, param, line in zip(row["definitions"], old["params"], (23, 36), strict=True):
            assert field == dict(
                card=param["keyword"], field=param["field"], line=param["line"], raw=param["token"],
                value=param["value"], definition=dict(
                    name=param["token"][1:], raw=param["source"], expression=param["expression"],
                    local=False, file="mainboltaexpl.k", line=line,
                ),
            )
        rejected = row["rejected"]
        assert rejected["status"] == "failed" and rejected["dangling"] == old["runs"][0]["rejected"]["dangling"]
        jobs = [*row["edits"], rejected["job_id"]]
        if "version" in row:
            assert [r["tree_sha256"] for r in row["saves"]] == old["save_trees"]
            assert [s["job"] for s in row["native"]] == [uid for r in row["saves"] for uid in r["native_jobs"]]
        else:
            assert row["saves"] == []
        for saved in row["saves"]:
            assert saved["counts"] == dict(nodes=1946, elements=1341, states=1) and saved["part_ids"] == [10, 20, 100]
            assert saved["raw_reopen"] and saved["root"] == "mainboltaexpl.k"
            jobs.extend([saved["save_job"], *saved["native_jobs"]])
        assert sorted(jobs) == row["jobs"]


def test_all_nine_archived_references_reproduce_the_same_materials_and_part_links():
    old, data = proof("p03")
    registry, types, provider, identity = model_recipes.load_registry()
    # Reconstruct the archived pins with their measured validator, keeping all five original builds.
    identity["parameter_validation"]["sha256_lf"] = data["source"]["sources_lf"][VALIDATOR]
    refs = [
        model_recipes.pinned_reference(registry[name], model_recipes.parameter_schema(registry[name], types),
                                       provider, identity)
        for name, _ in material_bindings.parameters("mm-t-s")
    ]
    assert len(set(refs)) == 9
    for ref, prior in zip(refs, old["recipes"], strict=True):
        assert ref != prior["reference"] and ref.split("@")[0] == prior["reference"].split("@")[0]
    for row in data["host"] + data["runs"]:
        assert row["records"] == old["checked_records"] and row["mesh"] == old["mesh"]
        assert row["units"] == old["units"] == "mm-t-s"
        assert [r["reference"] for r in row["recipes"]] == refs
        assert [r["sha256"] for r in row["recipes"]] == [r["sha256"] for r in old["recipes"]]
        jobs = [r["job_id"] for r in row["recipes"]]
        if "version" in row:
            before, = [r for r in old["runs"] if r["version"] == row["version"]]
            assert row["export"] == {k: before[k] for k in ("parts", "sections", "after_preamble", "section_headers",
                                                           "node_first")}
            saved = row["saved"]
            assert saved["counts"] == dict(nodes=77, elements=24, states=1) and saved["part_ids"] == [1, 2]
            assert saved["raw_reopen"] and saved["root"] == "impact.k" and saved["tree_sha256"] == before["tree"]
            assert saved["file_version"] == row["version"]
            assert [e["job"] for e in row["native"]] == [*saved["native_jobs"], saved["export_job"]]
            jobs.extend([saved["save_job"], *saved["native_jobs"], saved["export_job"]])
        assert sorted(jobs) == row["jobs"]


def reviewed_host():
    assert digest(HOST) == "daf4d756f5514605966a5792a12a18fe64508bd72c2843e49051f189e0018fef"
    data = json.loads(HOST.read_bytes())
    assert data["measured"] == CAPTURE and data["tree"] == "3e981b7863d325107cd146dd086d150aa6eee5d8"
    assert data["source"] == "42dd1f008984b888155b416d2864fd0a3c7cb8b642f852f08b84975695505d0d"
    assert data["source_files"] == 1204 and data["raw_files"] == 110
    assert data["route"] == ["find_recipe", "run_recipe", "edit_keywords"]
    assert data["providers_changed"] == ["parameter_validation"]
    assert not data["solver"] and not data["native"]
    assert len(data["active_lf"]) == 24
    for file, expected in data["active_lf"].items():
        assert digest(ROOT / file) == expected, file
    return data


def test_all_nine_current_references_reproduce_the_same_materials_and_part_links():
    old, past = proof("p03")
    host = reviewed_host()
    assert host["previous"] == past["source"]["head"]
    assert len(host["transition"]) == 9 and len(host["rows"]) == 18
    registry, types, provider, identity = model_recipes.load_registry()
    assert identity["parameter_validation"]["sha256_lf"] == host["active_lf"][VALIDATOR]
    assert [k for k, v in past["source"]["sources_lf"].items() if v != host["active_lf"][k]] == [VALIDATOR]
    comparison = host["comparison"]["matched"]
    assert len(comparison) == len({m["job"] for m in comparison}) == len({m["compared"] for m in comparison}) == 18
    assert {m["job"] for m in comparison}.isdisjoint(m["compared"] for m in comparison)
    assert {m["job"] for m in comparison}.isdisjoint(j for row in past["host"] + past["runs"] for j in row["jobs"])
    for original in past["host"]:
        profile = original["profile"]
        receipt = host["profiles"][profile]
        assert receipt["prior"] == original["raw_report_sha256"] != receipt["current"]
        assert receipt["fresh_jobs"] == receipt["rejected"] == 9 and receipt["created_by_rejections"] == 0
        rows = [r for r in host["rows"] if r["profile"] == profile]
        jobs = [r for r in comparison if r["profile"] == profile]
        inputs = material_bindings.parameters("mm-t-s")
        checks = zip(inputs, rows, jobs, original["recipes"], old["recipes"], strict=True)
        for num, ((name, params), row, job, prior, first) in enumerate(checks, 1):
            definition = registry[name]
            schema = model_recipes.parameter_schema(definition, types)
            current = model_recipes.pinned_reference(definition, schema, provider, identity)
            assert current == job["recipe"] != prior["reference"]
            assert host["transition"][name] == [prior["reference"], current, job["sha256"]]
            assert row["index"] == num and row["recipe"] == name and row["stale"]
            assert row["old_job"] == prior["job_id"] and row["new_job"] == job["job"]
            assert job["edits"] == model_recipes._operations(definition, params)
            assert job["sha256"] == row["keyword"] == first["sha256"] == prior["sha256"]
            assert re.fullmatch("[a-f0-9]{64}", job["normalized"])


def test_development_branch_comparison_is_scoped_to_the_measured_material_dispatch():
    host = reviewed_host()
    other = host["comparison"]
    assert other["previous"] == "565bf203fb9d52a31c2a74469a995b75749d2b52"
    assert other["evidence_lf"] == "2edfb4890f7e7c88ed4bc5b1ed9f86f6aa57174de4ed151701f5e5953a30382d"
    target = "src/ls_prepost_mcp/model_target_tools.py"
    assert other["target"] == target and other["source_lf"].keys() == host["active_lf"].keys()
    assert [p for p, h in other["source_lf"].items() if host["active_lf"][p] != h] == [target]
    text = (ROOT / target).read_text(encoding="utf8")
    cls, = [n for n in ast.parse(text).body if isinstance(n, ast.ClassDef) and n.name == "ModelTargetTools"]
    methods = {n.name: hashlib.sha256(ast.get_source_segment(text, n).encode()).hexdigest()
               for n in cls.body if isinstance(n, ast.FunctionDef)}
    assert methods == other["active_methods"] and methods.keys() == other["observed_methods"].keys()
    changed = sorted(k for k, v in methods.items() if other["observed_methods"][k] != v)
    assert changed == other["changed_methods"] == ["check_model", "mesh_ops", "query_entities"]
    assert {"_edit", "_guard", "_input", "edit_keywords", "save_model"} <= methods.keys() - set(changed)


def test_archived_and_current_material_route_bytes_match_their_own_git_objects():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=30)

    host = reviewed_host()
    _, old = proof("p03")
    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Source history requires the recorded Git objects")
    for revision, tree, sources in [
        (old["source"]["head"], old["source"]["tree"], old["source"]["sources_lf"]),
        (CAPTURE, host["tree"], host["active_lf"]),
    ]:
        assert git("rev-parse", revision + "^{tree}").decode().strip() == tree
        for path, expected in sources.items():
            raw = git("show", f"{revision}:{path}").replace(b"\r\n", b"\n")
            assert hashlib.sha256(raw).hexdigest() == expected, path
