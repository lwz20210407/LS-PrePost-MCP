"""Validate the public historical replay without freezing stale aggregate scores."""

import hashlib
import json
import sqlite3
import subprocess
from collections import Counter
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

import pytest

from ls_prepost_mcp import knowledge_api, knowledge_commands
from ls_prepost_mcp.knowledge import search_docs
from ls_prepost_mcp.knowledge_index import Document, build_index, repository_documents
from tools.refresh_knowledge_evidence import PRODUCT_PATHS, SETS, check_active_product_sources, validate_suite

ROOT = Path(__file__).resolve().parents[1]
PID_REPLAY = ROOT / "docs/decisions/evidence/a10-pid-reservations-refresh"
RECIPE_REPLAY = ROOT / "docs/decisions/evidence/a10-recipe-discovery-refresh"
MESH_REPLAY = ROOT / "docs/decisions/evidence/a10-compact-mesh-discovery"
ROUTING_REPLAY = ROOT / "docs/decisions/evidence/a10-contact-routing"
DISCOVERY = ROOT / "docs/decisions/evidence/a10-contact-discovery"
ATTRIBUTED = DISCOVERY.parent / "a10-attributed-search"
BOUNDARY = DISCOVERY.parent / "a10-boundary-sets"
API_REPLAY = BOUNDARY.parent / "a10-api-identifiers"
VALIDATION = API_REPLAY.parent / "a10-recipe-validation"
SELECTION = VALIDATION.parent / "a10-selection-validation"
SEGMENT = SELECTION.parent / "a10-segment-validation"
EVIDENCE = SEGMENT.parent / "a10-shell-patch"
SHELL_RECIPE = "src/ls_prepost_mcp/native/recipes/shell_patch/recipe.yaml"
PLANS = "src/ls_prepost_mcp/automation/workflow_plans.py"
DECK = "src/ls_prepost_mcp/domain/model/deck.py"
MATERIALS = "src/ls_prepost_mcp/domain/model/materials.py"


def test_recipe_discovery_replay_changes_one_product_without_touching_prior_records():
    archive = PID_REPLAY
    hashes = {
        path.name: hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for path in archive.iterdir() if path.is_file()
    }
    assert len(hashes) == 6
    assert hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() == (
        "f9659945e5554b1e73f9a57d32afba348c1ad43100427c8dc9a8de12195b9fb8"
    )
    previous = json.loads((archive / "evidence.json").read_bytes())
    current = json.loads((RECIPE_REPLAY / "evidence.json").read_bytes())
    assert previous["actual_git_revision"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert current["actual_git_revision"] == "565bf203fb9d52a31c2a74469a995b75749d2b52"
    _assert_recipe_replay_delta(previous, current)


def test_compact_mesh_discovery_replay_changes_one_product_without_touching_prior_records():
    archive = RECIPE_REPLAY
    hashes = {
        path.name: hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for path in archive.iterdir() if path.is_file()
    }
    assert len(hashes) == 6
    assert hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() == (
        "23eff1674eb1df14ef6b5f3fc160e283b188f2f456a6ed1764e9a9aa9cbf7f2f"
    )
    previous = json.loads((archive / "evidence.json").read_bytes())
    current = json.loads((MESH_REPLAY / "evidence.json").read_bytes())
    assert previous["actual_git_revision"] == "565bf203fb9d52a31c2a74469a995b75749d2b52"
    assert current["actual_git_revision"] == "b01da85d37537780e38dd9ed6b0ebbef50b1a003"
    _assert_runner_and_recipe_changes(previous, current)


def test_contact_routing_replay_changes_one_product_without_touching_prior_records():
    archive = MESH_REPLAY
    hashes = {
        path.name: hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for path in archive.iterdir() if path.is_file()
    }
    assert len(hashes) == 6
    assert hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() == (
        "2ababc25fc7ead28d0a24b2cf7b90f15d6f6fca7b5522e242e77b69afd85e4de"
    )
    previous = json.loads((archive / "evidence.json").read_bytes())
    current = json.loads((ROUTING_REPLAY / "evidence.json").read_bytes())
    assert previous["actual_git_revision"] == "b01da85d37537780e38dd9ed6b0ebbef50b1a003"
    assert current["actual_git_revision"] == "9d77ff8f0070e80a7162c399969cc46dbb07ad93"
    _assert_runner_and_recipe_changes(previous, current)


def test_contact_discovery_replay_changes_one_product_without_touching_prior_records():
    archive = ROUTING_REPLAY
    hashes = {
        path.name: hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for path in archive.iterdir() if path.is_file()
    }
    assert len(hashes) == 6
    assert hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() == (
        "ccc0f5dfb79c69c2b8032390a6af7b14b39db443598e1627aaf39944b18a1cb8"
    )
    previous = json.loads((archive / "evidence.json").read_bytes())
    current = json.loads((DISCOVERY / "evidence.json").read_bytes())
    assert previous["actual_git_revision"] == "9d77ff8f0070e80a7162c399969cc46dbb07ad93"
    assert current["actual_git_revision"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
    _assert_runner_and_recipe_changes(previous, current)


def _check_replay_files(folder, expected):
    hashes = {
        path.name: hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for path in folder.iterdir() if path.is_file()
    }
    assert len(hashes) == 6
    assert hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() == expected
    return json.loads((folder / "evidence.json").read_bytes())


def test_source_attribution_replay_preserves_every_search_result_and_all_misses():
    old = _check_replay_files(DISCOVERY, "d644d3d84aef591a83053dfce9f90446f4e2d642034678043e6fab37f01b4d0f")
    new = _check_replay_files(ATTRIBUTED, "e40050d91c913a4e7fc8f36dc32891f21f7590d9ac9f0b53a3381c908428bd5f")
    assert old["actual_git_revision"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
    assert new["actual_git_revision"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert new["index"]["visibility"] == {"public": 68385}
    _check_scope_changes(old, new)
    changes = Counter()
    for name in SETS:
        a, b = old["sets"][name], new["sets"][name]
        assert a["questions"] == b["questions"]
        assert a["run"] == dict(b["run"], results=a["run"]["results"])
        for before, after in zip(a["run"]["results"], b["run"]["results"], strict=True):
            assert before == dict(after, returned=before["returned"])
            for left, right in zip(before["returned"], after["returned"], strict=True):
                assert left == dict(right, id=left["id"], version=left["version"], evidence_level=left["evidence_level"])
                if left["id"] != right["id"]:
                    assert right["source_id"] in {"native-command-builders", "project-scripting-examples"}
                    assert left["version"] != right["version"]
                if left["evidence_level"] != right["evidence_level"]:
                    changes[left["evidence_level"], right["evidence_level"]] += 1
    assert changes == {("source_example", "documented"): 42, ("native_verified", "documented"): 35}


def _check_scope_changes(old, new):
    from tools.refresh_knowledge_evidence import MODEL_RECIPE_INPUT_PATHS, index_input_paths

    products = new["product_source_identity"]
    inputs = new["index"]["build"]["input_source_identity"]
    assert len(products) == 33 and {item["path"] for item in products} == set(PRODUCT_PATHS)
    # The historical capture predates the P08 shell patch. Compare its exact
    # input set with the current one, accounting only for this addition.
    historical_paths = {item["path"] for item in inputs}
    assert len(inputs) == len(historical_paths) == 93
    assert SHELL_RECIPE not in historical_paths
    assert historical_paths | {SHELL_RECIPE} == set(index_input_paths())
    for previous, current, count in (
        (old["product_source_identity"], products, 15),
        (old["index"]["build"]["input_source_identity"], inputs, 74),
    ):
        prior = {item["path"] for item in previous}
        fresh = {item["path"] for item in current}
        assert len(prior) == count and prior < fresh
        assert fresh - prior <= set(MODEL_RECIPE_INPUT_PATHS)
    for group, changed in (("runner", "tools/refresh_knowledge_evidence.py"),
                           ("test", "tests/test_a10_current_replay_evidence.py")):
        key = group + "_source_identity"
        assert [a["path"] for a, b in zip(old[key], new[key], strict=True) if a != b] == [changed]


def test_boundary_and_set_replay_preserves_all_frozen_results_and_source_bindings():
    old = _check_replay_files(ATTRIBUTED, "e40050d91c913a4e7fc8f36dc32891f21f7590d9ac9f0b53a3381c908428bd5f")
    new = _check_replay_files(BOUNDARY, "40a2be03459b16c77500a7d0a2b30301c5dbb596ad56ea1e6a8a83c94d21654f")
    assert new["actual_git_revision"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert old["sets"] == new["sets"]
    assert old["runner_source_identity"] == new["runner_source_identity"]
    assert new["index"]["visibility"] == {"public": 68385}
    for previous, current, count in (
        (old["product_source_identity"], new["product_source_identity"], 33),
        (old["index"]["build"]["input_source_identity"], new["index"]["build"]["input_source_identity"], 93),
    ):
        prior, fresh = ({item["path"]: item for item in rows} for rows in (previous, current))
        assert len(previous) == len(current) == len(prior) == len(fresh) == count
        assert prior.keys() == fresh.keys()
        assert {path for path in prior if prior[path] != fresh[path]} == {
            "src/ls_prepost_mcp/domain/model/operations.py",
            "src/ls_prepost_mcp/domain/model/references.py",
            "src/ls_prepost_mcp/domain/model/tree.py",
        }
    tests = zip(old["test_source_identity"], new["test_source_identity"], strict=True)
    assert [(a["path"], b["path"]) for a, b in tests if a != b] == [
        ("tests/test_a10_current_replay_evidence.py", "tests/test_a10_current_replay_evidence.py")
    ]


def test_api_ranking_refresh_keeps_all_public_top_three_rows_including_misses():
    old = _check_replay_files(BOUNDARY, "40a2be03459b16c77500a7d0a2b30301c5dbb596ad56ea1e6a8a83c94d21654f")
    new = _check_replay_files(API_REPLAY, "d0373046d3f901edba2e72b6ab65d1162daa4eaef3d843eb3a1f176a735f2e2e")
    assert new["actual_git_revision"] == "5e3412a86e86a682b83b30334c798104d2e32ad5"
    assert old["sets"] == new["sets"] and new["index"]["visibility"] == {"public": 68385}
    assert sum(s["run"]["queries"] for s in new["sets"].values()) == 98
    assert old["runner_source_identity"] == new["runner_source_identity"]
    models = {"src/ls_prepost_mcp/model_recipes.py", "src/ls_prepost_mcp/model_target_tools.py"}
    for first, second, count, changes in (
        (old["product_source_identity"], new["product_source_identity"], 33,
         models | {"src/ls_prepost_mcp/knowledge_index.py"}),
        (old["index"]["build"]["input_source_identity"], new["index"]["build"]["input_source_identity"], 93, models),
    ):
        previous, current = ({r["path"]: r for r in rows} for rows in (first, second))
        assert len(previous) == len(current) == len(first) == len(second) == count
        assert previous.keys() == current.keys()
        assert {path for path in previous if previous[path] != current[path]} == changes
    cases = zip(old["test_source_identity"], new["test_source_identity"], strict=True)
    assert [(a["path"], b["path"]) for a, b in cases if a != b] == [
        ("tests/test_a10_current_replay_evidence.py", "tests/test_a10_current_replay_evidence.py")
    ]


def test_recipe_validation_rebuild_preserves_each_public_query_answer_and_score():
    old = _check_replay_files(API_REPLAY, "d0373046d3f901edba2e72b6ab65d1162daa4eaef3d843eb3a1f176a735f2e2e")
    new = _check_replay_files(VALIDATION, "235c70965f812b84fde52df536ab08811b8456590708644e74458c5655e0e4c0")
    assert new["actual_git_revision"] == "a6dde2a55e0040b92b77af25596cbc47468134ff"
    assert new["index"]["build"]["actual_git_revision"] == new["actual_git_revision"]
    assert old["sets"] == new["sets"] and sum(row["run"]["queries"] for row in new["sets"].values()) == 98
    assert old["runner_source_identity"] == new["runner_source_identity"]
    assert old["index"]["visibility"] == new["index"]["visibility"] == {"public": 68385}
    assert old["index"]["sha256"] != new["index"]["sha256"]
    assert new["index"]["sha256"] == "e32e1d966acba1710b2ed5a00c53a677fa53ba403fc6204bc0f72e0a3e665465"
    affected = {"src/ls_prepost_mcp/automation/recipes.py", "src/ls_prepost_mcp/domain/model/persist.py"}
    for first, second, count, changes in (
        (old["product_source_identity"], new["product_source_identity"], 33, affected),
        (old["index"]["build"]["input_source_identity"], new["index"]["build"]["input_source_identity"], 93, affected),
        (old["test_source_identity"], new["test_source_identity"], len(old["test_source_identity"]),
         {"tests/test_a10_current_replay_evidence.py"}),
    ):
        previous, current = ({r["path"]: r for r in rows} for rows in (first, second))
        assert len(previous) == len(current) == len(first) == len(second) == count
        assert previous.keys() == current.keys()
        assert {path for path in previous if previous[path] != current[path]} == changes


@pytest.mark.parametrize(
    ("previous_dir", "current_dir", "old_hash", "new_hash", "head", "index_hash"),
    [
        (
            VALIDATION, SELECTION,
            "235c70965f812b84fde52df536ab08811b8456590708644e74458c5655e0e4c0",
            "20565cb250dea4d069b88206a1ad3b6f82b53df2e02532d19f5274bdc8a3958a",
            "3b497c6068c2c70b976ac9592892546dedab384b",
            "8d8339c6ef5ed5709a771768658f80476d7cc7f577d45e3b820c37615684ff10",
        ),
        (
            SELECTION, SEGMENT,
            "20565cb250dea4d069b88206a1ad3b6f82b53df2e02532d19f5274bdc8a3958a",
            "20fb59e9800b2092a07351f1ab85eb8c07211a258cf2e3a3d4bfd239d1fa83d0",
            "95f7e356d56f1896468b786e1fdaf83bcbaf603b",
            "7c0695735f37f232eabb5997bbef8abdf40380411cd1cb083e78d27d1bc1263d",
        ),
    ],
)
def test_mesh_operation_rebuild_preserves_each_public_query_answer_and_score(
    previous_dir, current_dir, old_hash, new_hash, head, index_hash
):
    old = _check_replay_files(previous_dir, old_hash)
    new = _check_replay_files(current_dir, new_hash)
    assert new["actual_git_revision"] == head
    assert new["index"]["build"]["actual_git_revision"] == new["actual_git_revision"]
    assert old["sets"] == new["sets"] and sum(row["run"]["queries"] for row in new["sets"].values()) == 98
    assert old["runner_source_identity"] == new["runner_source_identity"]
    assert old["index"]["visibility"] == new["index"]["visibility"] == {"public": 68385}
    assert old["index"]["sha256"] != new["index"]["sha256"]
    assert new["index"]["sha256"] == index_hash
    affected = {"src/ls_prepost_mcp/domain/model/operations.py"}
    for first, second, count, changes in (
        (old["product_source_identity"], new["product_source_identity"], 33, affected),
        (old["index"]["build"]["input_source_identity"], new["index"]["build"]["input_source_identity"], 93, affected),
        (old["test_source_identity"], new["test_source_identity"], len(old["test_source_identity"]),
         {"tests/test_a10_current_replay_evidence.py"}),
    ):
        previous, current = ({r["path"]: r for r in rows} for rows in (first, second))
        assert len(previous) == len(current) == len(first) == len(second) == count
        assert previous.keys() == current.keys()
        assert {path for path in previous if previous[path] != current[path]} == changes


def _assert_runner_and_recipe_changes(previous, current):
    assert previous["runner_source_identity"] == current["runner_source_identity"]
    tests = zip(previous["test_source_identity"], current["test_source_identity"], strict=True)
    assert [(a["path"], b["path"]) for a, b in tests if a != b] == [
        ("tests/test_a10_current_replay_evidence.py", "tests/test_a10_current_replay_evidence.py")
    ]
    _assert_recipe_replay_delta(previous, current)


def _assert_recipe_replay_delta(previous, current):
    for old, new, count in (
        (previous["product_source_identity"], current["product_source_identity"], 15),
        (previous["index"]["build"]["input_source_identity"], current["index"]["build"]["input_source_identity"], 74),
    ):
        prior = {row["path"]: row for row in old}
        fresh = {row["path"]: row for row in new}
        assert len(old) == len(new) == len(prior) == len(fresh) == count and prior.keys() == fresh.keys()
        assert {k for k in fresh if fresh[k] != prior[k]} == {
            "src/ls_prepost_mcp/automation/recipes.py",
        }
    assert current["index"]["visibility"] == {"public": 68385}
    for name in SETS:
        assert current["sets"][name]["questions"] == previous["sets"][name]["questions"]
        assert current["sets"][name]["run"] == previous["sets"][name]["run"]


def test_pid_replay_retains_the_contact_suite_and_identifies_all_changed_inputs():
    archive = EVIDENCE.parent / "a10-contact-endpoints-refresh"
    hashes = {
        path.name: hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for path in archive.iterdir() if path.is_file()
    }
    assert len(hashes) == 6
    assert hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() == (
        "36fa19477b770a865d738f4ee5f6c451bf9c8af9185d627ee7a5036fc43edd9d"
    )
    previous = json.loads((archive / "evidence.json").read_bytes())
    current = json.loads((PID_REPLAY / "evidence.json").read_bytes())
    assert previous["actual_git_revision"] == "c40b085a20d505a2c4aff93dad832347ebdf5f73"
    assert current["actual_git_revision"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    for old, new, count in (
        (previous["product_source_identity"], current["product_source_identity"], 15),
        (previous["index"]["build"]["input_source_identity"], current["index"]["build"]["input_source_identity"], 74),
    ):
        prior = {row["path"]: row for row in old}
        fresh = {row["path"]: row for row in new}
        assert len(old) == len(new) == len(prior) == len(fresh) == count and prior.keys() == fresh.keys()
        assert {k for k in fresh if fresh[k] != prior[k]} == {
            "src/ls_prepost_mcp/automation/recipes.py", "src/ls_prepost_mcp/model_recipes.py", MATERIALS,
        }
    assert current["index"]["visibility"] == {"public": 68385}
    for name in SETS:
        assert current["sets"][name]["questions"] == previous["sets"][name]["questions"]
        assert current["sets"][name]["run"] == previous["sets"][name]["run"]


def test_previous_recipe_414_replay_keeps_all_six_files():
    archive = EVIDENCE.parent / "a10-recipe-414-refresh"
    hashes = {
        path.name: hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for path in archive.iterdir() if path.is_file()
    }
    assert len(hashes) == 6
    assert hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() == (
        "2015cfd42d7f31a1eabd1cb6b79f88043c1b9dbac26a72c2dad65c58a756d0c4"
    )


def test_previous_material_identifiers_replay_keeps_all_six_files():
    archive = EVIDENCE.parent / "a10-material-identifiers-refresh"
    hashes = {
        path.name: hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for path in archive.iterdir() if path.is_file()
    }
    assert len(hashes) == 6
    assert hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() == (
        "b95de94c74ec1a6f943113dee479728f9ccdb583a561f76fa7020c3d618677ac"
    )


def test_previous_engineering_terms_replay_keeps_all_six_files():
    archive = EVIDENCE.parent / "a10-engineering-terms-refresh"
    hashes = {
        path.name: hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for path in archive.iterdir() if path.is_file()
    }
    assert len(hashes) == 6
    assert hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() == (
        "f9e15aea5afa6abfb6a110c4afba50d2175d0e3527dd2b3123f90e53b3d62439"
    )


def test_previous_scripting_replay_keeps_all_six_files():
    archive = EVIDENCE.parent / "a10-scripting-api-refresh"
    hashes = {
        path.name: hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for path in archive.iterdir() if path.is_file()
    }
    assert len(hashes) == 6
    assert hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() == (
        "86ea7ff2fc94810293109f513a6d4356047619b4f132e3ab1edf3be307dfebcd"
    )


def test_previous_english_replay_keeps_all_seven_files_and_original_api_misses():
    archive = EVIDENCE.parent / "a10-english-prose-refresh"
    hashes = {
        path.name: hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for path in archive.iterdir() if path.is_file()
    }
    assert len(hashes) == 7
    assert hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() == (
        "e20939c4a2343cd147579eaf99f15374c01457b04313d15ca90d6aa86a480a74"
    )
    previous = json.loads((archive / "evidence.json").read_bytes())
    assert previous["index"]["categories"].get("api", 0) == 0
    for record in previous["sets"].values():
        assert record["category_totals"]["api"]["hits_at_3"] == 0


def test_previous_control_replay_and_initial_regression_keep_all_eight_files():
    archive = EVIDENCE.parent / "a10-control-recipes-refresh"
    hashes = {
        path.name: hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for path in archive.iterdir() if path.is_file()
    }
    assert len(hashes) == 8 and "first-regression.json" in hashes
    digest = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    assert digest == "b3fd38ac97b9304919b6e49c36443068d623617247edcd7abe8e8dc54309d6d3"


def test_previous_workflow_replay_keeps_all_seven_files():
    archive = EVIDENCE.parent / "a10-workflow-plans-refresh"
    hashes = {
        path.name: hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for path in archive.iterdir() if path.is_file()
    }
    assert len(hashes) == 7
    assert hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() == (
        "9195975e8499e7bfd71685d43b2557933f6dcff09377819c573a7738650808d2"
    )


def test_previous_recipe_guard_replay_keeps_all_seven_files():
    archive = EVIDENCE.parent / "a10-recipe-guard-refresh"
    hashes = {
        path.name: hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        for path in archive.iterdir() if path.is_file()
    }
    assert len(hashes) == 7
    assert hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() == (
        "22e51d7f54778b67166cecf72407605e529c5198aaa1cd7f1f5650ef24205c2d"
    )


def artifacts():
    evidence = json.loads((EVIDENCE / "evidence.json").read_text(encoding="utf8"))
    markdown = (EVIDENCE / "summary.md").read_text(encoding="utf8")
    tables = {key: (EVIDENCE / (key + "-top3.md")).read_text(encoding="utf8") for key in SETS}
    return evidence, markdown, tables


def test_material_visibility_keeps_its_six_file_public_capture():
    previous = _check_replay_files(
        EVIDENCE.parent / "a10-material-visibility",
        "4a55475db2f549d264dfa350141914da95f12a8198b211215f2308fce08aa2c9",
    )
    assert previous["actual_git_revision"] == "6cbe9745386fc71ff5f40dfc85f983bf87920988"
    assert previous["index"]["categories"]["recipe"] == 63
    assert len(previous["index"]["build"]["input_source_identity"]) == 93


def test_shell_patch_refresh_tracks_one_recipe_and_preserves_all_98_top_three_decisions():
    from tools.refresh_knowledge_evidence import index_input_paths

    old = json.loads((EVIDENCE.parent / "a10-material-visibility/evidence.json").read_bytes())
    new = _check_replay_files(EVIDENCE, "a3dfd70cc27e02082d6d2b0bcf50771b6d2a778b7abcc34ac09be0b87ad597e2")
    assert new["actual_git_revision"] == "a2642ab6c174e96f1c7807b3f64ac0ce14922b25"
    assert new["index"]["build"]["actual_git_revision"] == new["actual_git_revision"]
    assert new["index"]["visibility"] == {"public": 68386}
    assert new["index"]["categories"]["recipe"] == 64
    before, after = (
        {r["path"]: r for r in data["index"]["build"]["input_source_identity"]}
        for data in (old, new)
    )
    assert len(after) == 94 and set(after) == set(index_input_paths())
    assert after.keys() - before.keys() == {SHELL_RECIPE}
    assert all(after[path] == row for path, row in before.items())
    ranks = []
    count = 0
    for key in SETS:
        a, b = old["sets"][key], new["sets"][key]
        assert a["questions"] == b["questions"]
        for x, y in zip(a["run"]["results"], b["run"]["results"], strict=True):
            assert (x["id"], x["query"], x["hit_at_3"]) == (y["id"], y["query"], y["hit_at_3"])
            if x["first_correct_rank"] != y["first_correct_rank"]:
                ranks.append((key, x["id"], x["first_correct_rank"], y["first_correct_rank"]))
            count += 1
    assert count == 98
    assert ranks == [("holdout_24", "HR02", 1, 2)]


@pytest.mark.parametrize("fault", ["missing", "duplicate", "changed", "retired"])
def test_active_replay_binds_the_complete_native_recipe_inventory(fault):
    evidence, markdown, tables = artifacts()
    rows = evidence["index"]["build"]["input_source_identity"]
    recipe = next(row for row in rows if row["path"].endswith("/recipe.yaml"))
    if fault == "missing":
        rows.remove(recipe)
    elif fault == "duplicate":
        rows.append(recipe)
    elif fault == "changed":
        recipe["sha256_lf"] = "0" * 64
    else:
        rows.append(dict(recipe, path="src/ls_prepost_mcp/native/recipes/retired/recipe.yaml"))
    with pytest.raises(ValueError, match="native recipe"):
        validate_suite(evidence, markdown, tables)


@pytest.mark.parametrize("mutation", [
    "UPDATE documents SET text='edited' WHERE source_id=?",
    "UPDATE documents SET locator='repo://wrong' WHERE source_id=?",
    "UPDATE search_terms SET terms='extra' WHERE id IN (SELECT id FROM documents WHERE source_id=?)",
    "DELETE FROM documents WHERE source_id=?",
])
def test_index_capture_checks_native_recipe_content_references_and_terms(tmp_path, mutation):
    from tools.refresh_knowledge_evidence import index_metadata

    path = tmp_path / "public.sqlite"
    rows = [row for row in repository_documents() if row.category in ("api", "recipe")]
    build_index(path, rows)
    index_metadata(path, require_native_recipes=True)
    source = "src/ls_prepost_mcp/native/recipes/contact_check_parts/recipe.yaml"
    with sqlite3.connect(path) as db:
        assert db.execute(mutation, (source,)).rowcount == 1
    with pytest.raises(ValueError, match="native recipe"):
        index_metadata(path, require_native_recipes=True)


def test_contact_recipe_references_preserve_version_and_mode_scope(tmp_path, monkeypatch):
    evidence, _, _ = artifacts()
    docs = [doc for doc in repository_documents() if doc.category == "recipe"]
    assert len(docs) == evidence["index"]["categories"]["recipe"]
    path = tmp_path / "bundled.sqlite"
    build_index(path, docs)
    monkeypatch.setenv("LSPP_KNOWLEDGE_INDEX", str(path))
    versions = [f"4.{minor}.0.1" for minor in range(10, 15)]
    for kind in ("nodes", "parts", "part_sets", "segment_sets", "eroding"):
        recipe = "contact_check_" + kind
        row, = search_docs(recipe, category="recipe", limit=1)
        source = f"src/ls_prepost_mcp/native/recipes/{recipe}/recipe.yaml"
        assert row["source_id"] == row["verification_attribution"] == source
        assert row["status"] == "reference_unverified" and row["executable"] is False
        assert row["evidence_level"] == "native_verified" and row["private"] is False
        assert row["recipe_verification"] == {
            "versions_verified": versions,
            "execution_modes": {"c_nographics": dict.fromkeys(versions, "verified")},
            "l2_case": f"tests/test_contact_check_recipe.py::test_contact_check_native[{kind}]",
        }


def test_current_public_replay_artifacts_and_frozen_questions_are_consistent():
    evidence, markdown, tables = artifacts()
    validate_suite(evidence, markdown, tables)
    assert evidence["status"] == "partial" and evidence["verification_level"] == "L1"
    assert evidence["working_tree_dirty"] is False
    assert evidence["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    assert set(evidence["index"]["visibility"]) == {"public"}
    examples = {
        hashlib.sha256(json.dumps(asdict(doc), sort_keys=True, ensure_ascii=False).encode()).hexdigest(): doc
        for doc in knowledge_api.documents(ROOT, Document)
    }
    assert evidence["index"]["categories"]["api"] == len(examples) == len(knowledge_api.EXAMPLES)
    inputs = {entry["path"]: entry["sha256_lf"] for entry in evidence["index"]["build"]["input_source_identity"]}
    assert all(inputs[path] == digest for path, digest in knowledge_api.SOURCES.items())
    assert len(inputs) == len(evidence["index"]["build"]["input_source_identity"])
    assert len(knowledge_commands.IMPORT_SOURCES) == 6 and len(knowledge_commands.IMPORT_CALLS) == 9
    for name, digest in knowledge_commands.IMPORT_SOURCES.items():
        relative = "src/ls_prepost_mcp/" + name
        raw = (ROOT / relative).read_bytes().replace(b"\r\n", b"\n")
        assert inputs[relative] == digest == hashlib.sha256(raw).hexdigest()
    assert {"tests/test_knowledge_engineering_terms.py", "tests/test_knowledge_import_commands.py"} <= {
        item["path"] for item in evidence["test_source_identity"]
    }
    for record in evidence["sets"].values():
        categories = record["category_totals"]
        for category, total in categories.items():
            rows = [row for row in record["run"]["results"] if row["category"] == category]
            assert total == dict(queries=len(rows), hits_at_3=sum(row["hit_at_3"] for row in rows))
        assert categories["api"]["queries"] > 0
        for row in record["run"]["results"]:
            if row["category"] == "api":
                for hit in row["returned"]:
                    doc = examples[hit["id"]]
                    assert hit["evidence_level"] == "source_example" and hit["source_id"] == doc.source_id
                    assert hit["version"] == doc.version
                    assert hit["text_sha256"] == hashlib.sha256(doc.text.encode()).hexdigest()
                    assert hit["reference"] == dict(source_id=doc.source_id, title=doc.title,
                                                    category="api", locator=doc.locator)
    text = json.dumps(evidence, ensure_ascii=False)
    assert "F:\\" not in text and "C:\\" not in text and "D:\\" not in text
    assert "private_supplement" not in text


def test_evidence_checker_catches_stale_summary_and_reference_tables():
    evidence, markdown, tables = artifacts()
    record = evidence["sets"]["holdout_24"]
    record["run"]["hits_at_3"] += 1
    with pytest.raises(ValueError, match="total"):
        validate_suite(evidence, markdown, tables)
    evidence, markdown, tables = artifacts()
    with pytest.raises(ValueError, match="Summary Markdown"):
        validate_suite(evidence, markdown + "stale", tables)
    stale = deepcopy(tables)
    stale["legacy_20"] += "stale"
    with pytest.raises(ValueError, match="Markdown"):
        validate_suite(evidence, markdown, stale)


@pytest.mark.parametrize("modified", [PRODUCT_PATHS[0], PLANS, MATERIALS, DECK])
def test_active_product_binding_rejects_source_drift_even_with_valid_historical_records(tmp_path, modified):
    identities = []
    for relative in PRODUCT_PATHS:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"public product fixture\r\n")
        identities.append(dict(path=relative, sha256_lf=hashlib.sha256(b"public product fixture\n").hexdigest()))
    evidence = dict(product_source_identity=identities)
    check_active_product_sources(evidence, tmp_path)
    with pytest.raises(ValueError, match="every retrieval product source"):
        check_active_product_sources(dict(product_source_identity=[*identities, identities[-1]]), tmp_path)
    (tmp_path / modified).write_bytes(b"changed retrieval implementation\n")
    with pytest.raises(ValueError, match="stale after product source change"):
        check_active_product_sources(evidence, tmp_path)


@pytest.mark.parametrize("missing", ["src/ls_prepost_mcp/domain/model/controls.py", PLANS, MATERIALS, DECK])
def test_active_product_binding_rejects_omitted_product(tmp_path, missing):
    identities = []
    for relative in PRODUCT_PATHS:
        if relative == missing:
            continue
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"public product fixture\n")
        identities.append(dict(path=relative, sha256_lf=hashlib.sha256(path.read_bytes()).hexdigest()))
    with pytest.raises(ValueError, match="every retrieval product source"):
        check_active_product_sources(dict(product_source_identity=identities), tmp_path)


def test_index_input_declarations_cover_each_actual_model_pin_source(tmp_path):
    from ls_prepost_mcp.model_recipes import load_registry
    from tools.refresh_knowledge_evidence import MODEL_RECIPE_INPUT_PATHS, index_input_paths

    _, _, _, identity = load_registry()
    pin_sources = {row["locator"].removeprefix("repo://") for row in identity.values()}
    assert "src/ls_prepost_mcp/domain/model/controls.py" in pin_sources
    assert DECK in pin_sources and "src/ls_prepost_mcp/model_target_tools.py" in pin_sources
    assert len(pin_sources) == len(MODEL_RECIPE_INPUT_PATHS) == 25 and pin_sources == set(MODEL_RECIPE_INPUT_PATHS)
    assert len(PRODUCT_PATHS) == len(set(PRODUCT_PATHS)) == 33 and pin_sources <= set(PRODUCT_PATHS)
    assert {"src/ls_prepost_mcp/knowledge_api.py", "src/ls_prepost_mcp/knowledge_commands.py"} <= set(PRODUCT_PATHS)
    assert PLANS in PRODUCT_PATHS and PLANS not in pin_sources
    declared = index_input_paths(tmp_path)
    assert len(declared) == len(set(declared)) and pin_sources <= set(declared)


def test_evidence_has_product_runner_query_and_corpus_blob_identities():
    evidence, _, _ = artifacts()
    shallow = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT,
                             capture_output=True, text=True, timeout=15)
    if shallow.returncode or shallow.stdout.strip() == "true":
        pytest.skip("Historical A10 source identity needs complete Git history")
    groups = [(evidence["actual_git_revision"], records) for records in (
        evidence["product_source_identity"], evidence["runner_source_identity"], evidence["test_source_identity"],
        [record["questions"] for record in evidence["sets"].values()])]
    build = evidence["index"]["build"]
    groups.append((build["actual_git_revision"], build["input_source_identity"]))
    for revision, records in groups:
        for identity in records:
            ref = revision + ":" + identity["path"]
            blob = subprocess.check_output(["git", "rev-parse", ref], cwd=ROOT, text=True, timeout=15).strip()
            data = subprocess.check_output(["git", "show", ref], cwd=ROOT, timeout=15)
            assert blob == identity["git_blob"]
            assert hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest() == identity["sha256_lf"]
            if identity in evidence["product_source_identity"]:
                current_blob = subprocess.check_output(["git", "rev-parse", "HEAD:" + identity["path"]],
                                                       cwd=ROOT, text=True, timeout=15).strip()
                assert current_blob == blob, "Active A10 evidence needs replay after product source changes"
