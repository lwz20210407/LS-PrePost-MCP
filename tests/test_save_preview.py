"""The save_model contract must reject invalid comparisons even in a dry run."""

import pytest
from pydantic import ValidationError

from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.server import build_server
from ls_prepost_mcp.service import Service


@pytest.fixture(scope="module")
def clients(tmp_path_factory):
    work = tmp_path_factory.mktemp("save_validation")
    settings = Settings(work)
    full = build_server(settings, "full")._tool_manager.get_tool("save_model")
    compact = CompactTools(Service(settings))
    yield full, compact
    assert not list(work.iterdir())


@pytest.mark.parametrize(
    "bad",
    [
        {"expected_counts": {}},
        {"expected_counts": {"node": -1}, "expected_part_ids": [0, 1, 1]},
        {"expected_counts": {"node": 1}},
        {"expected_counts": {"states": 2, "elements": 1}},
        {"expected_counts": {"nodes": -1}},
        {"expected_counts": {"elements": -2}},
        {"expected_counts": {"nodes": False}},
        {"expected_counts": {"nodes": "2"}},
        {"expected_part_ids": [0]},
        {"expected_part_ids": [-2]},
        {"expected_part_ids": [1, 10, 1]},
        {"expected_part_ids": [True]},
    ],
)
def test_preview_and_full_schema_reject_invalid_comparisons(clients, bad):
    full, compact = clients
    values = dict(model="main.k", **bad)
    for name in ("save_model", "model.save_model"):
        with pytest.raises(ValidationError):
            compact.lspp_run_operation(name, values, execution="direct", preview=True)
    with pytest.raises(ValidationError):
        full.fn_metadata.arg_model.model_validate(values)


@pytest.mark.parametrize(
    "expected",
    [
        {},
        {"expected_counts": None, "expected_part_ids": None},
        {"expected_counts": {"nodes": 0}, "expected_part_ids": []},
        {"expected_counts": {"elements": 0}, "expected_part_ids": [20, 10]},
        {"expected_counts": {"nodes": 1946, "elements": 1341}, "expected_part_ids": [10, 20, 100]},
    ],
)
def test_preview_preserves_explicit_zero_or_empty_comparisons(clients, expected):
    full, compact = clients
    values = dict(model="main.k", **expected)
    args = full.fn_metadata.arg_model.model_validate(values)
    assert args.model_dump(exclude_unset=True) == values
    plan = compact.lspp_run_operation("save_model", values, execution="direct", preview=True)
    assert plan["status"] == "planned" and plan["arguments_valid"] and not plan["executed"]


def test_save_model_publishes_comparison_constraints_in_both_profiles(clients):
    full, compact = clients
    described = compact.lspp_describe_operation("save_model", execution="direct")
    for schema in (full.parameters, described["input_schema"]):
        props = schema["properties"]
        (counts,) = [s for s in props["expected_counts"]["anyOf"] if s["type"] == "object"]
        assert counts["minProperties"] == 1
        assert set(counts["propertyNames"]["enum"]) == {"nodes", "elements"}
        assert counts["additionalProperties"] == {"type": "integer", "minimum": 0}
        (parts,) = [s for s in props["expected_part_ids"]["anyOf"] if s["type"] == "array"]
        assert parts["uniqueItems"] is True
        assert parts["items"] == {"type": "integer", "minimum": 1}
