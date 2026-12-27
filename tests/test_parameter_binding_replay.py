"""Check the Bolt A parameter sources and the nine material references on five builds."""

import hashlib
import inspect
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from examples.workflows import material_bindings
from ls_prepost_mcp import model_recipes
from tests.version_policy_evidence import assert_version_extension

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
VALIDATOR = "src/ls_prepost_mcp/automation/recipes.py"
RENEWED = ("p03-recipe-discovery-replay", "2edfb4890f7e7c88ed4bc5b1ed9f86f6aa57174de4ed151701f5e5953a30382d")
PLAN = "c9d9643ac024cd002f30b12a759fd19c8a3f45306e5a655cd660914123e6eb65"
PROOFS = {
    "p02": ("p02-parameter-replay", "e811e180f72a22c7bffeb13e43ad8fa2f8717b4bb659bb7afd41ea2328fd7905"),
    "p03": ("p03-binding-replay", "96088226a41d8f85a4b2e9e092ba1c2dde4cbe8d7f1325b2c6bc94549f26ffd4"),
}


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def proof(task, *, refresh=False):
    assert not refresh or task == "p03"
    name, token = RENEWED if refresh else PROOFS[task]
    path = EV / name / "evidence.json"
    previous = EV / f"{task}-five-builds/evidence.json"
    assert digest(path) == token
    raw = path.read_text(encoding="utf8")
    assert not re.search(r"(?<!\w)[a-zA-Z]:[\\/]|/Users/|/home/|\\\\", raw)
    data = json.loads(raw)
    old = json.loads(previous.read_bytes())
    assert data["schema"] == (2 if refresh else 1) and data["task"] == task.upper() and data["previous_sha256_lf"] == digest(previous)
    source = data["source"]
    if refresh:
        assert source["head"] == "565bf203fb9d52a31c2a74469a995b75749d2b52"
        assert source["tree"] == "1b8766b823bb8d0c540e29963d7f20186c2da3e8"
        assert source["snapshot"] == "1c7846ba41f1a3025375a80cb9d035d254c9bf37e3156708bb9abc7cdcbbeaf4"
        assert source["plan"] == "152109ef7a94f33071d9fa5f7865c7bc25788f889634ec5500cc1c8a7b4340fa"
        assert source["count"] == 1226 and source["dirty"] is False
        assert len(source["routing_lf"]) == 11 and set(source["routing_lf"]).isdisjoint(source["sources_lf"])
        for file, expected in source["routing_lf"].items():
            if file == "src/ls_prepost_mcp/native/versions.py":
                assert_version_extension(ROOT / file, expected)
            else:
                assert digest(ROOT / file) == expected, file
    else:
        assert source["head"] == "b946e7b515ffe656b47f4b25f36d8f148b241640"
        assert source["tree"] == "f3fdeb79e4812d94d75025cc13fa8c25a0e22401"
        assert source["snapshot"] == "56e84cec7e53f2d1d6753b0d173b2165d2ae8b1bf536475063dc1daefbe1212b"
        assert source["plan"] == PLAN and source["count"] == 1181 and source["dirty"] is False
    assert source["diff"] == hashlib.sha256(b"").hexdigest()
    assert data["originals_unchanged"] and not data["solver_executed"]
    for file, expected in source["sources_lf"].items():
        if task == "p03" and not refresh and file == VALIDATOR:
            assert expected == "4334cbd6e362236ce4b8becb476a8e67b356e2885ccd8de8f09514e9f5a46b5c"
        else:
            assert digest(ROOT / file) == expected, file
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


def test_all_nine_current_references_reproduce_the_same_materials_and_part_links():
    old, data = proof("p03", refresh=True)
    registry, types, provider, identity = model_recipes.load_registry()
    refs = [
        model_recipes.pinned_reference(registry[name], model_recipes.parameter_schema(registry[name], types),
                                       provider, identity)
        for name, _ in material_bindings.parameters("mm-t-s")
    ]
    _assert_material_outputs(old, data, refs)


def _assert_material_outputs(old, data, refs):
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


def test_consecutive_material_bindings_preserve_old_receipts_and_change_only_the_validator():
    prior, data = proof("p03")
    _, current = proof("p03", refresh=True)
    old, new = data["source"]["sources_lf"], current["source"]["sources_lf"]
    assert len(old) == len(new) == 13 and old.keys() == new.keys()
    assert [key for key in old if old[key] != new[key]] == [VALIDATOR]
    assert new[VALIDATOR] == "b1cf21ff605dd421e25a89f9c815cce6bd9f15c94cc5015309e0a1b71f495bbf"
    assert current["superseded_sha256_lf"] == PROOFS["p03"][1]
    registry, types, provider, identity = model_recipes.load_registry()
    assert identity["parameter_validation"]["sha256_lf"] == new[VALIDATOR]
    identity["parameter_validation"]["sha256_lf"] = old[VALIDATOR]
    references = [
        model_recipes.pinned_reference(registry[name], model_recipes.parameter_schema(registry[name], types),
                                       provider, identity)
        for name, _ in material_bindings.parameters("mm-t-s")
    ]
    _assert_material_outputs(prior, data, references)
    for a, b in zip(data["host"] + data["runs"], current["host"] + current["runs"], strict=True):
        assert a["profile"] == b["profile"] and a.get("version") == b.get("version")
        for before, after in zip(a["recipes"], b["recipes"], strict=True):
            assert before["reference"] != after["reference"] and before["sha256"] == after["sha256"]
    archive_jobs = {uid for row in data["host"] + data["runs"] for uid in row["jobs"]}
    assert all(archive_jobs.isdisjoint(row["jobs"]) for row in current["host"] + current["runs"])


def test_both_actual_source_commits_keep_their_recorded_product_and_dispatch_bytes():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=40)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Captured P03 sources require the original Git objects")
    for refresh in (False, True):
        _, evidence = proof("p03", refresh=refresh)
        source = evidence["source"]
        assert git("rev-parse", source["head"] + "^{tree}").decode().strip() == source["tree"]
        expected = source["sources_lf"] | source.get("routing_lf", {})
        for path, sha in expected.items():
            content = git("show", source["head"] + ":" + path).replace(b"\r\n", b"\n")
            assert hashlib.sha256(content).hexdigest() == sha


def test_dual_profile_receipts_include_all_nine_stale_rejections():
    _, records = proof("p03", refresh=True)
    path = EV / RENEWED[0] / "host-review.json"
    assert digest(path) == records["host_review_sha256_lf"] == (
        "bd60d0f5dd8929239f8563bd2e9a6b0ac2b323547270e54777ae767ac2254652"
    )
    review = json.loads(path.read_bytes())
    assert review["raw_files"] == 111 and not review["native"] and not review["solver"]
    assert review["route"] == ["find_recipe", "run_recipe", "edit_keywords"]
    assert review["providers_changed"] == ["parameter_validation"]
    previous = json.loads((EV / PROOFS["p03"][0] / "evidence.json").read_bytes())
    assert review["previous"] == previous["source"]["head"] and review["measured"] == records["source"]["head"]
    assert review["source"] == records["source"]["snapshot"]
    assert len(review["rows"]) == 18 and len(review["transition"]) == 9
    for a, b in zip(previous["host"], records["host"], strict=True):
        profile = b["profile"]
        receipt = review["profiles"][profile]
        assert receipt["fresh_jobs"] == receipt["rejected"] == 9 and receipt["created_by_rejections"] == 0
        assert receipt["prior"] == a["raw_report_sha256"] and receipt["current"] == b["raw_report_sha256"]
        rows = [entry for entry in review["rows"] if entry["profile"] == profile]
        for pos, (old, new, row) in enumerate(zip(a["recipes"], b["recipes"], rows, strict=True), 1):
            assert row["index"] == pos and row["stale"]
            assert row["old_job"] == old["job_id"] and row["new_job"] == new["job_id"]
            assert row["keyword"] == old["sha256"] == new["sha256"]
            assert review["transition"][row["recipe"]] == [old["reference"], new["reference"], row["keyword"]]


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_both_routes_reject_the_obsolete_material_pins_before_creating_jobs(tmp_path, profile):
    from ls_prepost_mcp.automation.recipes import RecipeTools
    from ls_prepost_mcp.compact_server import CompactTools
    from ls_prepost_mcp.config import Settings
    from ls_prepost_mcp.model_target_tools import ModelTargetTools
    from ls_prepost_mcp.server import build_server
    from ls_prepost_mcp.service import Service

    settings = Settings(tmp_path)
    if profile == "full":
        manager = build_server(settings, "full")._tool_manager
        run = manager.get_tool("run_recipe").fn
        assert inspect.unwrap(run).__func__ is RecipeTools.run_recipe
    else:
        compact = CompactTools(Service(settings))
        dispatch, context, _ = compact._resolve("run_recipe", "direct", None)
        assert dispatch.__func__ is RecipeTools.run_recipe and context is None

        def run(**kwargs):
            return compact.lspp_run_operation(operation="run_recipe", arguments=kwargs, execution="direct")

    assert Service.edit_keywords is ModelTargetTools.edit_keywords
    model = tmp_path / "impact.k"
    material = material_bindings.fixture.fixture()
    model.write_bytes(material)
    previous = json.loads((EV / PROOFS["p03"][0] / "evidence.json").read_bytes())
    for (name, params), row in zip(material_bindings.parameters("mm-t-s"), previous["host"][0]["recipes"], strict=True):
        assert row["reference"].split("@")[0] == name
        with pytest.raises(ValueError, match="Host model recipe reference is stale"):
            run(recipe=row["reference"], model=str(model), parameters=params)
        assert model.read_bytes() == material and not list((tmp_path / "jobs").glob("*"))
