"""P03.1/2 find_recipe discoverability: explicit candidate lookup with honest L1 level."""

import re
import warnings

import pytest

from ls_prepost_mcp import model_recipes
from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.server import build_server
from ls_prepost_mcp.service import Service

P03_MATERIAL_IDS = {
    "model:mat-001-elastic",
    "model:mat-003-plastic-kinematic",
    "model:mat-015-johnson-cook",
    "model:mat-020-rigid",
    "model:mat-024-piecewise-linear-plasticity",
    "model:mat-098-simplified-johnson-cook",
}
P03_EOS_IDS = {
    "model:eos-linear-polynomial",
    "model:eos-gruneisen",
}
P03_ASSEMBLY_ID = "model:johnson-cook-solid-part"
P03_IDS = P03_MATERIAL_IDS | P03_EOS_IDS | {P03_ASSEMBLY_ID}
P10_IDS = {
    "model:control-termination",
    "model:control-timestep",
    "model:control-hourglass",
    "model:control-energy",
    "model:output-d3plot",
    "model:output-ascii",
    "model:control-output",
}
ALL_MODEL_IDS = P03_IDS | P10_IDS


def _assert_honest_l1_candidate(row, expected_task_id):
    assert row["tier"] == "candidate"
    assert row["verification_level"] == "L1"
    assert row["channel"] == "keyword"
    assert row["backend"] == "keyword"
    assert row["task_id"] == expected_task_id
    assert row["versions_verified"] == []
    assert row["l2_case"] is None
    assert row["native_executed"] is False
    assert row["reference_policy"] == "pinned"
    assert re.fullmatch(re.escape(row["id"]) + r"@[0-9a-f]{64}", row["reference"])

    def _no_defaults(node):
        if isinstance(node, dict):
            assert "default" not in node
            for child in node.values():
                _no_defaults(child)
        elif isinstance(node, list):
            for child in node:
                _no_defaults(child)

    _no_defaults(row["parameters"])


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.delenv("LSPP_TEMPLATE_ROOT", raising=False)
    instance = Service(Settings(tmp_path))
    monkeypatch.setattr(instance, "run_script", lambda *a, **kw: pytest.fail("Discovery must stay offline"))
    return instance


def test_default_find_recipe_preserves_verified_tier_and_never_forges_candidates(service):
    default_rows = service.find_recipe(limit=50)
    assert default_rows
    assert all(row["tier"] == "T2" and not row["id"].startswith("model:") for row in default_rows)
    assert all(row["versions_verified"] and row["l2_case"] for row in default_rows)

    for kwargs in (
        dict(task_id="P03"),
        dict(task_id="P10"),
        dict(channel="keyword"),
        dict(query="MAT_015"),
        dict(query="Johnson-Cook"),
        dict(query="EOS"),
        dict(query="model:mat-015-johnson-cook"),
        dict(query="model:johnson-cook-solid-part"),
        dict(query="model:control-output"),
        dict(query="model:nonexistent"),
    ):
        assert service.find_recipe(**kwargs) == [], kwargs


def test_explicit_task_and_channel_discovery_keeps_l1_candidate_metadata(service):
    p03_rows = service.find_recipe(task_id="P03", channel="keyword", include_candidates=True)
    assert {row["id"] for row in p03_rows} == P03_IDS
    for row in p03_rows:
        _assert_honest_l1_candidate(row, "P03")

    p10_rows = service.find_recipe(task_id="P10", channel="keyword", include_candidates=True)
    assert {row["id"] for row in p10_rows} == P10_IDS
    for row in p10_rows:
        _assert_honest_l1_candidate(row, "P10")

    all_keyword = service.find_recipe(channel="keyword", include_candidates=True, limit=50)
    assert {row["id"] for row in all_keyword if row["id"].startswith("model:")} == ALL_MODEL_IDS
    assert {row["id"] for row in all_keyword} == ALL_MODEL_IDS | {
        "mesh:detach_shells", "mesh:smooth_shells", "mesh:offset_shells", "mesh:array_elements",
        "contact:automatic_surface_to_surface", "contact:automatic_single_surface",
        "contact:automatic_nodes_to_surface", "contact:eroding_surface_to_surface",
        "contact:tied_surface_to_surface_offset",
    }
    assert len(all_keyword) == len(ALL_MODEL_IDS) + 9


@pytest.mark.parametrize("recipe_id", sorted(ALL_MODEL_IDS))
def test_exact_model_id_lookup_returns_only_requested_candidate(service, recipe_id):
    expected_task = "P03" if recipe_id in P03_IDS else "P10"
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        found_limit_1 = service.find_recipe(recipe_id, include_candidates=True, limit=1)
        found_default_limit = service.find_recipe(f"  {recipe_id.upper()}  ", include_candidates=True)
    assert not caught
    assert len(found_limit_1) == 1 and len(found_default_limit) == 1
    assert found_limit_1[0]["id"] == recipe_id
    assert found_default_limit[0] == found_limit_1[0]
    _assert_honest_l1_candidate(found_limit_1[0], expected_task)


def test_exact_pinned_reference_lookup_accepts_current_and_rejects_stale_or_invalid(service):
    (target,) = service.find_recipe("model:mat-015-johnson-cook", include_candidates=True, limit=1)
    pinned = target["reference"]

    (exact_hit,) = service.find_recipe(pinned, include_candidates=True, limit=1)
    assert exact_hit == target
    (upper_hit,) = service.find_recipe(f" {pinned.upper()} ", include_candidates=True)
    assert upper_hit == target

    for bad_query in (
        "model:mat-015-johnson-cook@" + "0" * 64,
        "model:mat-015-johnson-cook@short",
        "model:mat-015-johnson-cook@" + "g" * 64,
        "model:nonexistent",
        "model:",
        "model: mat-015-johnson-cook",
    ):
        assert service.find_recipe(bad_query, include_candidates=True) == [], bad_query
        assert service.find_recipe(bad_query, include_candidates=False) == [], bad_query


def test_exact_model_id_respects_task_and_channel_filters(service):
    assert service.find_recipe("model:mat-015-johnson-cook", task_id="P10", include_candidates=True) == []
    assert service.find_recipe("model:mat-015-johnson-cook", channel="cfile", include_candidates=True) == []
    assert service.find_recipe("model:mat-015-johnson-cook", channel="python", include_candidates=True) == []
    assert service.find_recipe("model:control-output", task_id="P03", include_candidates=True) == []

    (p03_hit,) = service.find_recipe(
        "model:mat-015-johnson-cook", task_id="P03", channel="keyword", include_candidates=True, limit=1
    )
    assert p03_hit["id"] == "model:mat-015-johnson-cook"

    (p10_hit,) = service.find_recipe(
        "model:control-output", task_id="P10", channel="keyword", include_candidates=True, limit=1
    )
    assert p10_hit["id"] == "model:control-output"


def test_direct_model_candidates_helper_keeps_positional_compatibility():
    positional_hits = model_recipes.candidates({"mat", "015"}, "P03", "keyword")
    assert any(row["id"] == "model:mat-015-johnson-cook" for _, row in positional_hits)

    exact_hits = model_recipes.candidates(
        {"model", "mat", "015", "johnson", "cook"},
        "P03",
        "keyword",
        exact_query="  MODEL:MAT-015-JOHNSON-COOK  ",
    )
    assert [row["id"] for _, row in exact_hits] == ["model:mat-015-johnson-cook"]


@pytest.mark.parametrize(
    "query,expected_id",
    [
        ("MAT_001", "model:mat-001-elastic"),
        ("MAT_003", "model:mat-003-plastic-kinematic"),
        ("MAT_015", "model:mat-015-johnson-cook"),
        ("MAT_020", "model:mat-020-rigid"),
        ("MAT_024", "model:mat-024-piecewise-linear-plasticity"),
        ("MAT_098", "model:mat-098-simplified-johnson-cook"),
        ("EOS_LINEAR_POLYNOMIAL", "model:eos-linear-polynomial"),
        ("EOS_GRUNEISEN", "model:eos-gruneisen"),
        ("section", P03_ASSEMBLY_ID),
        ("SECTION_SOLID", P03_ASSEMBLY_ID),
        ("EOS", P03_ASSEMBLY_ID),
        ("Part", P03_ASSEMBLY_ID),
        ("Johnson-Cook", P03_ASSEMBLY_ID),
        ("实体截面", P03_ASSEMBLY_ID),
    ],
)
def test_p03_1_and_p03_2_families_are_discoverable_by_explicit_keyword_query(service, query, expected_id):
    rows = service.find_recipe(query, task_id="P03", include_candidates=True, limit=20)
    ids = [row["id"] for row in rows]
    assert expected_id in ids
    matched = next(row for row in rows if row["id"] == expected_id)
    _assert_honest_l1_candidate(matched, "P03")


def test_unfiltered_prose_queries_find_assembly_and_preserve_bundled_model_word(service):
    section_rows = service.find_recipe("section", include_candidates=True)
    # The P08 shell patch explicitly supports SECTION_SHELL. Keep the solid
    # assembly first and prevent an unverified shell candidate leaking into P03.
    assert [row["id"] for row in section_rows] == [P03_ASSEMBLY_ID, "shell_patch"]
    shell = section_rows[1]
    assert shell["task_id"] == "P08" and shell["tier"] == "candidate"
    assert shell["versions_verified"] == []
    only_p03 = service.find_recipe("section", task_id="P03", include_candidates=True)
    assert [row["id"] for row in only_p03] == [P03_ASSEMBLY_ID]
    _assert_honest_l1_candidate(section_rows[0], "P03")

    solid_section_rows = service.find_recipe("SECTION_SOLID", include_candidates=True)
    assert solid_section_rows[0]["id"] == P03_ASSEMBLY_ID

    d3plot_rows = service.find_recipe("d3plot", task_id="P10", include_candidates=True)
    assert {"model:output-d3plot", "model:control-output"} <= {row["id"] for row in d3plot_rows}
    ascii_rows = service.find_recipe("ascii", task_id="P10", include_candidates=True)
    assert {"model:output-ascii", "model:control-output"} <= {row["id"] for row in ascii_rows}

    bundled_default = service.find_recipe("model")
    assert any(row["id"] == "model_audit" and row["tier"] == "T2" for row in bundled_default)
    assert all(not row["id"].startswith("model:") for row in bundled_default)


def test_full_and_compact_mcp_find_recipe_parity_and_honesty(tmp_path, service):
    full_tool = build_server(Settings(tmp_path), "full")._tool_manager.get_tool("find_recipe")
    compact = CompactTools(service)
    compact_schema = compact.lspp_describe_operation("find_recipe")["input_schema"]
    full_schema = full_tool.parameters

    expected_keys = {"query", "task_id", "channel", "limit", "include_candidates"}
    assert set(full_schema["properties"]) == set(compact_schema["properties"]) == expected_keys
    assert full_schema["properties"]["include_candidates"]["default"] is False
    assert compact_schema["properties"]["include_candidates"]["default"] is False
    assert not full_schema.get("required") and not compact_schema.get("required")

    def call_both(arguments):
        full_tool.fn_metadata.arg_model.model_validate(arguments)
        full_result = full_tool.fn(**arguments)
        compact_result = compact.lspp_run_operation("find_recipe", arguments, "direct")
        assert full_result == compact_result
        return full_result

    assert call_both(dict(task_id="P03")) == []
    assert call_both(dict(query="model:mat-015-johnson-cook")) == []

    (jc_mat,) = call_both(dict(query="model:mat-015-johnson-cook", include_candidates=True, limit=1))
    assert jc_mat["id"] == "model:mat-015-johnson-cook"
    _assert_honest_l1_candidate(jc_mat, "P03")

    (jc_assembly,) = call_both(dict(query="section", task_id="P03", include_candidates=True))
    assert jc_assembly["id"] == P03_ASSEMBLY_ID
    _assert_honest_l1_candidate(jc_assembly, "P03")

    all_p03 = call_both(dict(task_id="P03", channel="keyword", include_candidates=True))
    assert {row["id"] for row in all_p03} == P03_IDS
    for row in all_p03:
        _assert_honest_l1_candidate(row, "P03")

    with pytest.raises(ValueError):
        compact.lspp_run_operation("find_recipe", dict(include_candidates="true"), "direct")
