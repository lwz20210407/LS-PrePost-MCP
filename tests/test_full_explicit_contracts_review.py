"""Regression tests ensuring full-profile canonical tools match compact's explicit contract."""

import asyncio
import json
from pathlib import Path

import pytest

from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.operation_registry import OPERATIONS
from ls_prepost_mcp.server import build_server
from ls_prepost_mcp.service import Service


def _payload(result):
    data = result[1] if isinstance(result, tuple) else json.loads(result[0].text)
    if isinstance(data, dict) and set(data) == {"result"} and isinstance(data["result"], dict):
        return data["result"]
    return data


def _glstat(folder: Path) -> Path:
    source = folder / "glstat"
    source.write_text(
        "time.... 0\ntotal energy.... 100\ninternal energy.... 100\nexternal work.... 0\n"
        "time.... 1\ntotal energy.... 100\ninternal energy.... 100\nexternal work.... 0\n",
        encoding="ascii",
    )
    return source


def _deck(folder: Path) -> Path:
    source = folder / "model.k"
    source.write_text("*KEYWORD\n*END\n", encoding="ascii")
    return source


def _rejects_in_both(full_server, compact_server, operation: str, arguments: dict) -> None:
    with pytest.raises(Exception):
        asyncio.run(full_server.call_tool(operation, arguments))
    with pytest.raises(Exception):
        asyncio.run(
            compact_server.call_tool(
                "lspp_run_operation",
                {"operation": operation, "arguments": arguments, "execution": "direct"},
            )
        )


def test_canonical_full_tools_match_compact_schemas_while_legacy_aliases_keep_compat(tmp_path):
    settings = Settings(tmp_path / "work")
    full = build_server(settings, "full")
    compact = CompactTools(Service(settings))
    for record in OPERATIONS:
        tool = full._tool_manager.get_tool(record.name)
        model = tool.fn_metadata.arg_model
        if record.legacy_until is None:
            compact_schema = compact.lspp_describe_operation(record.name)["input_schema"]
            assert model.model_config.get("extra") == "forbid", record.name
            assert model.model_config.get("strict") is True, record.name
            assert tool.parameters.get("additionalProperties") is False, record.name
            full_norm = {k: v for k, v in tool.parameters.items() if k != "title"}
            compact_norm = {k: v for k, v in compact_schema.items() if k != "title"}
            assert full_norm == compact_norm, record.name
        else:
            assert model.model_config.get("extra") != "forbid", record.name
    assert not (tmp_path / "work").exists()


@pytest.mark.parametrize(
    "bad_extra",
    [
        {"native_checks": True},
        {"residual_limit": 0.01},
        {"session_id": "existing"},
        {"residual_ratio_limit": "null"},
        {"kinetic_ratio_limit": "null"},
        {"include_parts": "false"},
        {"include_parts": 0},
        {"kinetic_ratio_limit": True},
        {"kinetic_ratio_limit": "0.1"},
        {"ratio_floor": True},
    ],
)
def test_check_energy_full_and_compact_reject_invalid_explicit_contracts(tmp_path, bad_extra):
    source = _glstat(tmp_path)
    settings = Settings(tmp_path / "work", allowed_roots=(tmp_path,))
    full = build_server(settings, "full")
    compact = build_server(settings, "compact")
    base = {"path": str(source), "units": "J", "include_parts": False}
    _rejects_in_both(full, compact, "check_energy", {**base, **bad_extra})
    assert not (tmp_path / "work").exists()


def test_check_energy_preserves_literal_null_string_and_accepts_valid_explicit_args(tmp_path):
    source = _glstat(tmp_path)
    settings = Settings(tmp_path / "work", allowed_roots=(tmp_path,))
    full = build_server(settings, "full")
    compact = build_server(settings, "compact")

    null_args = {"path": str(source), "units": "J", "include_parts": False, "matsum_path": "null"}
    full_null = _payload(asyncio.run(full.call_tool("check_energy", null_args)))
    compact_null = _payload(
        asyncio.run(
            compact.call_tool(
                "lspp_run_operation",
                {"operation": "check_energy", "arguments": null_args, "execution": "direct"},
            )
        )
    )
    assert full_null["status"] == compact_null["status"] == "failed"
    assert full_null["error"] == compact_null["error"]
    assert "matsum_path requires include_parts=True" in full_null["error"]["message"]
    assert not (tmp_path / "work" / "jobs").exists()

    valid_args = {
        "path": str(source),
        "units": "J",
        "include_parts": False,
        "matsum_path": None,
        "residual_ratio_limit": 0,
    }
    full_ok = _payload(asyncio.run(full.call_tool("check_energy", valid_args)))
    compact_ok = _payload(
        asyncio.run(
            compact.call_tool(
                "lspp_run_operation",
                {"operation": "check_energy", "arguments": valid_args, "execution": "direct"},
            )
        )
    )
    assert full_ok["status"] == compact_ok["status"] == "succeeded"
    assert full_ok["data"]["verdict"] == compact_ok["data"]["verdict"] == "passed"


@pytest.mark.parametrize(
    "bad_extra",
    [
        {"layer": "mid"},
        {"part_id": 1},
        {"native_checks": True},
        {"session_id": "existing"},
        {"part_ids": "null"},
        {"stored_point": "null"},
        {"part_ids": "[1]"},
        {"state": True},
        {"state": 1.0},
        {"native_check": "false"},
        {"native_check": 0},
    ],
)
def test_extract_field_full_and_compact_reject_invalid_explicit_contracts(tmp_path, bad_extra):
    settings = Settings(tmp_path / "work", allowed_roots=(tmp_path,))
    full = build_server(settings, "full")
    compact = build_server(settings, "compact")
    base = {"path": str(tmp_path / "missing.d3plot"), "family": "solid", "quantity": "von_mises"}
    _rejects_in_both(full, compact, "extract_field", {**base, **bad_extra})
    assert not (tmp_path / "work").exists()


def test_extract_field_preserves_literal_null_string_for_units(tmp_path):
    settings = Settings(tmp_path / "work", allowed_roots=(tmp_path,))
    full = build_server(settings, "full")
    tool = full._tool_manager.get_tool("extract_field")
    args = {"path": "d3plot", "family": "solid", "quantity": "von_mises", "units": "null"}
    parsed = tool.fn_metadata.arg_model.model_validate(tool.fn_metadata.pre_parse_json(args))
    assert parsed.units == "null"


@pytest.mark.parametrize(
    "bad_extra",
    [
        {"ids": [1]},
        {"native_checks": True},
        {"layer": "mid"},
        {"session_id": "existing"},
        {"entity_ids": "null"},
        {"stored_point": "null"},
        {"entity_ids": "[1]"},
        {"entity_ids": [True]},
        {"native_check": "false"},
        {"native_check": 0},
    ],
)
def test_extract_history_full_and_compact_reject_invalid_explicit_contracts(tmp_path, bad_extra):
    settings = Settings(tmp_path / "work", allowed_roots=(tmp_path,))
    full = build_server(settings, "full")
    compact = build_server(settings, "compact")
    base = {
        "path": str(tmp_path / "missing.d3plot"),
        "domain": "node",
        "quantity": "displacement",
        "units": "mm",
        "time_units": "ms",
    }
    _rejects_in_both(full, compact, "extract_history", {**base, **bad_extra})
    assert not (tmp_path / "work").exists()


@pytest.mark.parametrize(
    "bad_extra",
    [
        {"native_check": True},
        {"contact_geometery": {}},
        {"session_id": "existing"},
        {"contact_geometry": "null"},
        {"contact_geometry": "{}"},
        {"thresholds": "null"},
        {"thresholds": "{}"},
        {"coincident_tolerance": "null"},
        {"include_mesh": "false"},
        {"include_mesh": 0},
        {"coincident_tolerance": True},
        {"coincident_tolerance": "0.01"},
        {"native_contact": "false"},
        {"native_contact": 0},
    ],
)
def test_check_model_full_and_compact_reject_invalid_explicit_contracts(tmp_path, bad_extra):
    source = _deck(tmp_path)
    settings = Settings(tmp_path / "work", allowed_roots=(tmp_path,))
    full = build_server(settings, "full")
    compact = build_server(settings, "compact")
    base = {"model": str(source)}
    _rejects_in_both(full, compact, "check_model", {**base, **bad_extra})
    assert not (tmp_path / "work").exists()


def test_check_model_valid_explicit_none_and_int_tolerance_match_between_profiles(tmp_path):
    source = _deck(tmp_path)
    settings = Settings(tmp_path / "work", allowed_roots=(tmp_path,))
    full = build_server(settings, "full")
    compact = build_server(settings, "compact")
    args = {
        "model": str(source),
        "include_mesh": False,
        "contact_geometry": None,
        "coincident_tolerance": 0,
        "native_contact": False,
    }
    full_res = _payload(asyncio.run(full.call_tool("check_model", args)))
    compact_res = _payload(
        asyncio.run(
            compact.call_tool(
                "lspp_run_operation",
                {"operation": "check_model", "arguments": args, "execution": "direct"},
            )
        )
    )
    assert full_res == compact_res
    assert full_res["status"] == "succeeded"
    assert not (tmp_path / "work").exists()


@pytest.mark.parametrize(
    "operation,arguments",
    [
        ("extract_database", {"path": "glstat", "database": "glstat", "component": "total_energy", "units": "J", "native_checks": True}),
        ("extract_database", {"path": "glstat", "database": "glstat", "component": "total_energy", "units": "J", "entity_ids": "null"}),
        ("extract_database", {"path": "glstat", "database": "glstat", "component": "total_energy", "units": "J", "entity_ids": [True]}),
        ("result_info", {"path": "d3plot", "native_checks": True}),
        ("result_info", {"path": "d3plot", "native_check": "true"}),
        ("search_docs", {"query": "keyword", "bogus": True}),
        ("search_docs", {"query": "keyword", "include_private": "true"}),
        ("search_docs", {"query": "keyword", "limit": True}),
    ],
)
def test_other_canonical_tools_share_explicit_contract_between_full_and_compact(tmp_path, operation, arguments):
    settings = Settings(tmp_path / "work", allowed_roots=(tmp_path,))
    full = build_server(settings, "full")
    compact = build_server(settings, "compact")
    _rejects_in_both(full, compact, operation, arguments)
    assert not (tmp_path / "work").exists()
