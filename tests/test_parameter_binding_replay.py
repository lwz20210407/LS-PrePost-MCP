"""Check the Bolt A parameter sources and the nine material references on five builds."""

import hashlib
import inspect
import io
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from examples.workflows import material_bindings
from ls_prepost_mcp import model_recipes
from ls_prepost_mcp.domain.model import operations
from tests.version_policy_evidence import assert_version_extension

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
VALIDATOR = "src/ls_prepost_mcp/automation/recipes.py"
OPERATIONS = "src/ls_prepost_mcp/domain/model/operations.py"
KEYWORD_RUN = EV / "p02-p03-merge-guard/observations.json"
RENEWED = ("p03-recipe-discovery-replay", "2edfb4890f7e7c88ed4bc5b1ed9f86f6aa57174de4ed151701f5e5953a30382d")
PLAN = "c9d9643ac024cd002f30b12a759fd19c8a3f45306e5a655cd660914123e6eb65"
PROOFS = {
    "p02": ("p02-parameter-replay", "e811e180f72a22c7bffeb13e43ad8fa2f8717b4bb659bb7afd41ea2328fd7905"),
    "p03": ("p03-binding-replay", "96088226a41d8f85a4b2e9e092ba1c2dde4cbe8d7f1325b2c6bc94549f26ffd4"),
}


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


MEASURED = {
    "p02": ("p02-parameter-persistence", "f6ffe5805974be94966d4f146bffc6a3dc8235af9a4c36b0751e3dbdf7e2dda7"),
    "p03": ("p03-binding-persistence", "965a8db45abccdbf1bce763e9c306cb73eee7f86590fc8d19b7f07f25d27190f"),
}
MERGE_HASH = "907c32f6ddf0a760b6b7ea66addc313459a96e903e71a6864cbd23f39c08c737"
PAST_SOURCES = {
    OPERATIONS: "85faac5197b21233a16d655d675788ce5a639b760daf221d6185caed19fe94ca",
    "src/ls_prepost_mcp/domain/model/cards.py": "ebdbb5a8741359b349ddce005d70d3cfb4e5688000c389b4eaf377ef2b4d984c",
    "src/ls_prepost_mcp/domain/model/persist.py": "abb10c14eb432b8427a4720775de24b128975272c64036ad3ef8635b382e5575",
}
PAST_DISPATCH = {
    "src/ls_prepost_mcp/model_target_tools.py": "1a17d81b1e51dcd6818cda0bca7ccc26f98e9583ba4e9c7eeee19aa102fe689d",
    "src/ls_prepost_mcp/server.py": "0dc4b29f802fdf9ef64a8a14321040d5a0fffb74b3e25faa19b77a541d9f3dd4",
}
PRIOR_VALIDATOR = "b1cf21ff605dd421e25a89f9c815cce6bd9f15c94cc5015309e0a1b71f495bbf"
ACTIVE_VALIDATOR = "12cf42f82ce429b3af93316b603b00b95686cedc3d1f074bf360b58919ad5bd2"
PERSISTED = {
    OPERATIONS: "2fe097f42054cf440dc187b99d4f16f38416a6fd0f52bed7ea655f627bb9ea41",
    VALIDATOR: "6d696eb0db161d1bf6a0f999cedb427945045929d2ae1439f2ac21f7adae1759",
    "src/ls_prepost_mcp/model_target_tools.py": "0db9d74406d0f0101f531e17838bcb4c8545719b9251c78f79b1c5add6b89ba2",
    "src/ls_prepost_mcp/server.py": "ad0e482e0e2e9224e55301e3dee10556be854abcba668d3ec058e228bd1c5a44",
}
CONTACT = {
    "p02": ("p02-parameter-contact", "552e921d983f12a4e27268fa4feca08ce185b280465c0b625c82a5584813a9c2"),
    "p03": ("p03-binding-contact", "f0587f0b7d29f2ccde8ccdad5ccfeda864ba9bc60352c885f38050155e38b610"),
}
ARCHIVES = {"original": PROOFS, "discovery": {"p03": RENEWED}, "persistence": MEASURED, "contact": CONTACT}
CONTACT_REVIEW = EV / "p02-p03-material-routing/d62.json"
HOST_REVIEW = EV / "p02-p03-material-routing/d59.json"


def _assert_keyword_branch_change(expected, raw):
    assert expected == "85faac5197b21233a16d655d675788ce5a639b760daf221d6185caed19fe94ca"
    assert hashlib.sha256(raw).hexdigest() == MERGE_HASH
    call = b'return renumber.merge_duplicate_nodes(deck, edit["tolerance"], ids)'
    previous = b'return renumber.merge_duplicate_nodes(deck, float(edit["tolerance"]), ids)'
    assert raw.count(call) == 1 and call in inspect.getsource(operations._mesh_op).encode()
    assert hashlib.sha256(raw.replace(call, previous)).hexdigest() == expected


def proof(task, revision="original"):
    name, token = ARCHIVES[revision][task]
    path = EV / name / "evidence.json"
    previous = EV / f"{task}-five-builds/evidence.json"
    assert digest(path) == token
    raw = path.read_text(encoding="utf8")
    assert not re.search(r"(?<!\w)[a-zA-Z]:[\\/]|/Users/|/home/|\\\\", raw)
    data = json.loads(raw)
    old = json.loads(previous.read_bytes())
    assert data["schema"] == {"original": 1, "discovery": 2, "persistence": 3, "contact": 4}[revision]
    assert data["task"] == task.upper() and data["previous_sha256_lf"] == digest(previous)
    source = data["source"]
    if revision == "contact":
        assert source["head"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
        assert source["tree"] == "84fa9528b71db30271b98daa337c49fe61ac10dc"
        assert source["snapshot"] == "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7"
        assert source["plan"] == "aae1a7fbef9d9bdbdc66ae8654fbcc95e9e721a92c19685bb607b743e24c777a"
        assert source["count"] == 1295 and source["dirty"] is False
        assert len(source["sources_lf"]) == (6 if task == "p02" else 13)
        assert len(source["routing_lf"]) == 12 and set(source["routing_lf"]).isdisjoint(source["sources_lf"])
        assert all(digest(ROOT / path) == expected for path, expected in source["routing_lf"].items())
        assert data["superseded_sha256_lf"] == MEASURED[task][1]
        assert data["keyword_review_sha256_lf"] == digest(CONTACT_REVIEW) == (
            "716890fe3f57a3104050f535f7eae09f81e3269221732a8a6626c92f56ea139a"
        )
        assert data["producer"] == {
            "dispatch.py": "04ab9f979b412d3e03bd86d5b8ebc9aef1dcaafe88b3c81d2bcb62c0d5fbefac",
            "guard34.py": "bb162325486eb366c4102fbb19ffc62b541195feeeb4d8bf2cb8987f1446c420",
            "gates.py": "70c9feb8c07bba7a67b59fa9bbab4e1b63ce5663c936b31bc17b4765fb3f73d1",
        }
        assert data["audit"] == "0f7fd11d598972e95bc26efb1e97cf434cd8dbb2b63010c77507d9e251f69c16"
    elif revision == "persistence":
        assert source["head"] == "648be4db083f78f8b7304190093100e4593787ae"
        assert source["tree"] == "5539dd7f3ac035c7c8cfbe19e358713a4439050a"
        assert source["snapshot"] == "4cd698456e62e7d08a9dc6a5798407cd0c23349a9f89732956d5642c51e00e47"
        assert source["plan"] == "5643c3e95ff2f00b8108ea9d1bcaa66d465c7396b67c9a0cfbd77cd5e6d3ed4f"
        assert source["count"] == 1286 and source["dirty"] is False
        assert len(source["sources_lf"]) == (6 if task == "p02" else 13)
        assert len(source["routing_lf"]) == 12 and set(source["routing_lf"]).isdisjoint(source["sources_lf"])
        for file, expected in source["routing_lf"].items():
            assert expected == (PERSISTED[file] if file in PERSISTED else digest(ROOT / file)), file
        assert data["superseded_sha256_lf"] == (PROOFS[task][1] if task == "p02" else RENEWED[1])
        assert data["keyword_review_sha256_lf"] == digest(HOST_REVIEW) == (
            "5705d65e549438fb166a8d000e326c80a3d96161da6bfa6b50cce919d18c84fa"
        )
        assert data["producer"] == {
            "dispatch.py": "1a2afa2040e3ad4cb6f7aa9380d4e9816f0dcd6b18a700bb5cf4615d049ed424",
            "guard34.py": "814b38b1d06aae29232161cc07c3058c1dc745200c05cc2cd6642c6a45dfa3bb",
            "gates.py": "ddf89719e3d578fa77f3b5230d019ea6a7162055588b803ecb127cf8649b2087",
        }
        assert data["audit"] == "37629ed6a51bb93b73f3cc2c50ec5986f477b73dad9c99eca2dd162fd5803493"
    elif revision == "discovery":
        assert source["head"] == "565bf203fb9d52a31c2a74469a995b75749d2b52"
        assert source["tree"] == "1b8766b823bb8d0c540e29963d7f20186c2da3e8"
        assert source["snapshot"] == "1c7846ba41f1a3025375a80cb9d035d254c9bf37e3156708bb9abc7cdcbbeaf4"
        assert source["plan"] == "152109ef7a94f33071d9fa5f7865c7bc25788f889634ec5500cc1c8a7b4340fa"
        assert source["count"] == 1226 and source["dirty"] is False
        assert len(source["routing_lf"]) == 11 and set(source["routing_lf"]).isdisjoint(source["sources_lf"])
        for file, expected in source["routing_lf"].items():
            if file == "src/ls_prepost_mcp/native/versions.py":
                assert_version_extension(ROOT / file, expected)
            elif file in PAST_DISPATCH:
                assert expected == PAST_DISPATCH[file]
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
        if revision == "persistence" and file in PERSISTED:
            assert expected == PERSISTED[file], file
        elif revision in ("original", "discovery") and file in PAST_SOURCES:
            assert expected == PAST_SOURCES[file]
        elif revision in ("original", "discovery") and task == "p03" and file == VALIDATOR:
            assert expected == (PRIOR_VALIDATOR if revision == "discovery" else
                                "4334cbd6e362236ce4b8becb476a8e67b356e2885ccd8de8f09514e9f5a46b5c")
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


@pytest.mark.parametrize("revision", ["original", "persistence", "contact"])
def test_parameter_and_expression_use_the_definition_and_field_lines_from_bolt_a(revision):
    old, data = proof("p02", revision)
    for row in data["host"] + data["runs"]:
        assert row["units"] == "kg-mm-ms" and re.fullmatch("[0-9a-f]{64}", row["parameter_reads_sha256"])
        assert len(row["edits"]) == 3
        if revision == "contact":
            assert row["contact"] == dict(
                source="control_explicit.k", keyword="*CONTACT_AUTOMATIC_SINGLE_SURFACE_ID", line=92,
                cid=10001, fields_line=97, file_sha256=old["source"]["control_explicit.k"],
                values=dict(ssid=10001, msid=None, sstyp=2, mstyp=None),
            )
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
    old, data = proof("p03", "contact")
    registry, types, provider, identity = model_recipes.load_registry()
    assert identity["parameter_validation"]["sha256_lf"] == data["source"]["sources_lf"][VALIDATOR] == ACTIVE_VALIDATOR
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
    _, current = proof("p03", "discovery")
    old, new = data["source"]["sources_lf"], current["source"]["sources_lf"]
    assert len(old) == len(new) == 13 and old.keys() == new.keys()
    assert [key for key in old if old[key] != new[key]] == [VALIDATOR]
    assert new[VALIDATOR] == "b1cf21ff605dd421e25a89f9c815cce6bd9f15c94cc5015309e0a1b71f495bbf"
    assert current["superseded_sha256_lf"] == PROOFS["p03"][1]
    registry, types, provider, identity = model_recipes.load_registry()
    assert identity["parameter_validation"]["sha256_lf"] == ACTIVE_VALIDATOR
    _, persisted = proof("p03", "persistence")
    identity["parameter_validation"]["sha256_lf"] = persisted["source"]["sources_lf"][VALIDATOR]
    persisted_references = [
        model_recipes.pinned_reference(registry[name], model_recipes.parameter_schema(registry[name], types),
                                       provider, identity)
        for name, _ in material_bindings.parameters("mm-t-s")
    ]
    _assert_material_outputs(prior, persisted, persisted_references)
    identity["parameter_validation"]["sha256_lf"] = new[VALIDATOR]
    renewed_references = [
        model_recipes.pinned_reference(registry[name], model_recipes.parameter_schema(registry[name], types),
                                       provider, identity)
        for name, _ in material_bindings.parameters("mm-t-s")
    ]
    _assert_material_outputs(prior, current, renewed_references)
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
    checked = {}
    for revision, task in [(name, key) for name, records in ARCHIVES.items() for key in records]:
        _, evidence = proof(task, revision)
        source = evidence["source"]
        head = source["head"]
        assert git("rev-parse", head + "^{tree}").decode().strip() == source["tree"]
        for path, sha in (source["sources_lf"] | source.get("routing_lf", {})).items():
            assert checked.setdefault(f"{head}:{path}", sha) == sha
    raw = subprocess.check_output(
        ["git", "cat-file", "--batch"], cwd=ROOT, timeout=40, input=("\n".join(checked) + "\n").encode()
    )
    stream = io.BytesIO(raw)
    for spec, expected in checked.items():
        _, kind, size = stream.readline().split()
        assert kind == b"blob"
        body = stream.read(int(size))
        assert len(body) == int(size) and stream.read(1) == b"\n"
        assert hashlib.sha256(body.replace(b"\r\n", b"\n")).hexdigest() == expected, spec
    assert stream.read() == b""


@pytest.mark.parametrize(
    "revision,prior,files,checksum",
    [
        ("discovery", "original", 111, "bd60d0f5dd8929239f8563bd2e9a6b0ac2b323547270e54777ae767ac2254652"),
        ("persistence", "discovery", 157, "027ac4340470477ced46572278328cd231b5712c8269c2ca9dec9141dd6a8447"),
        ("contact", "persistence", 157, "0460d74748bbfb00cc56bcb46ed0f04660f49a8fb9109762fe3214cabd65c434"),
    ],
)
def test_dual_profile_receipts_include_all_nine_stale_rejections(revision, prior, files, checksum):
    _, records = proof("p03", revision)
    path = EV / ARCHIVES[revision]["p03"][0] / "host-review.json"
    assert digest(path) == records["host_review_sha256_lf"] == checksum
    review = json.loads(path.read_bytes())
    assert review["raw_files"] == files and not review["native"] and not review["solver"]
    assert review["route"] == ["find_recipe", "run_recipe", "edit_keywords"]
    assert review["providers_changed"] == ["parameter_validation"]
    previous = proof("p03", prior)[1]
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
@pytest.mark.parametrize("revision", ["original", "discovery", "persistence"])
def test_both_routes_reject_the_obsolete_material_pins_before_creating_jobs(tmp_path, profile, revision):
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
    previous = proof("p03", revision)[1]
    for (name, params), row in zip(material_bindings.parameters("mm-t-s"), previous["host"][0]["recipes"], strict=True):
        assert row["reference"].split("@")[0] == name
        with pytest.raises(ValueError, match="Host model recipe reference is stale"):
            run(recipe=row["reference"], model=str(model), parameters=params)
        assert model.read_bytes() == material and not list((tmp_path / "jobs").glob("*"))


def test_material_and_bolt_requests_keep_their_actual_non_mesh_routes_and_outputs():
    assert digest(KEYWORD_RUN) == "c59be88f3afa9fd3015fc0f0bb8046a2012ae367cf2c10952a736143436e7913"
    run = json.loads(KEYWORD_RUN.read_bytes())
    assert run["head"] == "e2d2d955d80acf9cccbd96d9871aa30ef209c9cc"
    assert run["tree"] == "576dbf519536ddabd1978c8104509c5c2a1095e9"
    assert run["snapshot"] == "161e6cceee604cae07299cf59851a2c5bffb7addd3d077eb8d6e87eafa89b5a8"
    assert run["count"] == 1240 and run["raw_files"] == 113
    assert run["source"] == OPERATIONS and run["current"] == MERGE_HASH
    assert not run["native"] and not run["solver"]
    assert run["previous"] == PAST_SOURCES[OPERATIONS]
    for field in ("audit", "manifest", "operator_trace", "initial_assertion", "first_driver", "continuation"):
        assert re.fullmatch("[a-f0-9]{64}", run[field])
    old = {"p02": proof("p02")[1], "p03": proof("p03", "discovery")[1]}
    assert [(group["task"], group["profile"]) for group in run["comparison"]] == [
        (task, profile) for task in ("p02", "p03") for profile in ("full", "compact")
    ]
    past = {j for entry in old.values() for row in entry["host"] + entry["runs"] for j in row["jobs"]}
    latest = set()
    total_calls = total_files = rejected = 0
    for group in run["comparison"]:
        task = group["task"]
        assert group["archive"] == (PROOFS["p02"][1] if task == "p02" else RENEWED[1])
        prior, = [entry for entry in old[task]["host"] if entry["profile"] == group["profile"]]
        assert group["original_report"] == prior["raw_report_sha256"] != group["active_report"]
        items = group["jobs"]
        assert sorted(e["compared"] for e in items) == prior["jobs"]
        for item in items:
            uid = item["job"]
            assert uid not in past and uid not in latest and re.fullmatch("[a-f0-9]{32}", uid)
            latest.add(uid)
            assert re.fullmatch("[a-f0-9]{64}", item["normalized_packet"])
            edits = [op["op"] for op in item["edits"]]
            assert operations.MESH_OPS.isdisjoint(edits)
            path = "_apply" if task == "p02" else "_setup_op"
            assert all((op in operations.SUMMARY_OPS) == (task == "p03") for op in edits)
            assert item["calls"] == [[path, op] for op in edits]
            total_calls += len(item["calls"])
            total_files += len(item["output"])
            rejected += item["status"] == "failed"
        if task == "p02":
            assert group["units"] == "kg-mm-ms" and len(items) == 4
            assert [e["edits"][0]["op"] for e in items] == ["set", "insert", "delete", "delete"]
            assert items[0]["edits"][0]["value"] == 0.19 and items[1]["edits"][0]["card"]["fields"]["mid"] == 901
            assert items[-1]["edits"][0]["match"] == {"mid": 10}
            assert items[-1]["status"] == "failed" and not items[-1]["output"]
            assert all(len(e["output"]) == 4 and e["status"] == "succeeded" for e in items[:3])
            assert [e["output"]["bolted_connection_a.k"] for e in items[:3]] == prior["target_sha256"]
        else:
            assert group["units"] == "mm-t-s" and len(items) == 9
            registry, *_ = model_recipes.load_registry()
            inputs = material_bindings.parameters("mm-t-s")
            for item, previous, (name, params) in zip(items, prior["recipes"], inputs, strict=True):
                assert item["edits"] == model_recipes._operations(registry[name], params)
                assert item["status"] == "succeeded" and item["compared"] == previous["job_id"]
                assert item["reference"] == previous["reference"] and item["output"] == {"impact.k": previous["sha256"]}
    assert (len(latest), rejected, total_calls, total_files) == (26, 2, 32, 42)


def test_recorded_bolt_and_material_edits_keep_the_exact_git_sources_before_and_after_merge_change():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=40)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Historical and new captures require Git objects")
    data = json.loads(KEYWORD_RUN.read_bytes())
    assert git("rev-parse", data["head"] + "^{tree}").decode().strip() == data["tree"]
    for task in ("p02", "p03"):
        prior = proof(task, "discovery" if task == "p03" else "original")[1]["source"]
        for path, expected in prior["sources_lf"].items():
            previous = git("show", prior["head"] + ":" + path).replace(b"\r\n", b"\n")
            active = git("show", data["head"] + ":" + path).replace(b"\r\n", b"\n")
            assert hashlib.sha256(previous).hexdigest() == expected
            if path == OPERATIONS:
                _assert_keyword_branch_change(expected, active)
            else:
                assert hashlib.sha256(active).hexdigest() == expected
            assert (previous != active) == (path == OPERATIONS)


def test_five_build_persistence_runs_are_disjoint_and_bound_to_the_new_host_jobs():
    dispatch = proof("p03", "discovery")[1]["source"]["routing_lf"]
    host = json.loads(HOST_REVIEW.read_bytes())
    jobs = set()
    times = []
    for task in ("p02", "p03"):
        before = proof(task, "discovery" if task == "p03" else "original")[1]
        after = proof(task, "persistence")[1]
        previous, current = before["source"]["sources_lf"], after["source"]["sources_lf"]
        changed = set(PAST_SOURCES) | ({VALIDATOR} if task == "p03" else set())
        assert previous.keys() == current.keys()
        assert {path for path in previous if previous[path] != current[path]} == changed
        bindings = after["source"]["routing_lf"]
        assert bindings.keys() == dispatch.keys() | {"src/ls_prepost_mcp/domain/model/references.py"}
        assert {k for k, v in dispatch.items() if bindings[k] != v} == (
            set(PAST_DISPATCH) | {"src/ls_prepost_mcp/native/versions.py"}
        )
        earlier = {uid for row in before["host"] + before["runs"] for uid in row["jobs"]}
        for a, b in zip(before["host"] + before["runs"], after["host"] + after["runs"], strict=True):
            assert a["profile"] == b["profile"] and a.get("version") == b.get("version")
            assert jobs.isdisjoint(b["jobs"]) and earlier.isdisjoint(b["jobs"])
            jobs.update(b["jobs"])
            if "version" in b:
                times.extend((datetime.fromisoformat(e["started"]), datetime.fromisoformat(e["ended"]))
                             for e in b["native"])
            else:
                receipt, = [r for r in host["comparison"] if r["task"] == task and r["profile"] == b["profile"]]
                assert receipt["original_report"] == a["raw_report_sha256"]
                assert receipt["active_report"] == b["raw_report_sha256"]
                assert sorted(j["job"] for j in receipt["jobs"]) == b["jobs"]
            if task == "p02":
                assert a["target_sha256"] == b["target_sha256"] and a["definitions"] == b["definitions"]
            else:
                for old, new in zip(a["recipes"], b["recipes"], strict=True):
                    assert old["reference"] != new["reference"] and old["sha256"] == new["sha256"]
    assert len(jobs) == 141 and len(times) == 35
    times.sort()
    assert all(a < b <= c < d for (a, b), (c, d) in zip(times, times[1:]))


def test_five_build_contact_replay_keeps_material_outputs_and_uses_fresh_native_jobs():
    host = json.loads(CONTACT_REVIEW.read_bytes())
    jobs = set()
    earlier = set()
    intervals = []
    for task in ("p02", "p03"):
        before, after = (proof(task, key)[1] for key in ("persistence", "contact"))
        previous = before["source"]["sources_lf"] | before["source"]["routing_lf"]
        current = after["source"]["sources_lf"] | after["source"]["routing_lf"]
        assert current.keys() == previous.keys()
        changed = set(PERSISTED) - ({VALIDATOR} if task == "p02" else set())
        assert {path for path in current if previous[path] != current[path]} == changed
        for revision, records in ARCHIVES.items():
            if revision != "contact" and task in records:
                history = proof(task, revision)[1]
                earlier.update(uid for row in history["host"] + history["runs"] for uid in row["jobs"])
        for a, b in zip(before["host"] + before["runs"], after["host"] + after["runs"], strict=True):
            assert a["profile"] == b["profile"] and a.get("version") == b.get("version")
            assert jobs.isdisjoint(b["jobs"])
            jobs.update(b["jobs"])
            if "version" in b:
                intervals.extend((datetime.fromisoformat(job["started"]), datetime.fromisoformat(job["ended"]))
                                 for job in b["native"])
            else:
                receipt, = [r for r in host["comparison"] if r["task"] == task and r["profile"] == b["profile"]]
                assert receipt["original_report"] == a["raw_report_sha256"]
                assert receipt["active_report"] == b["raw_report_sha256"]
                assert sorted(j["job"] for j in receipt["jobs"]) == b["jobs"]
                if task == "p02":
                    assert receipt["contact_fields"]["validated"] == b["contact"]["values"]
            if task == "p02":
                assert a["target_sha256"] == b["target_sha256"] and a["definitions"] == b["definitions"]
            else:
                for old, new in zip(a["recipes"], b["recipes"], strict=True):
                    assert old["reference"] != new["reference"] and old["sha256"] == new["sha256"]
    assert jobs.isdisjoint(earlier) and len(jobs) == 141 and len(intervals) == 35
    intervals.sort()
    assert all(a < b <= c < d for (a, b), (c, d) in zip(intervals, intervals[1:]))
