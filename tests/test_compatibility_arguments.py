"""Legacy input conversion must never silently drop an unsupported option."""

import asyncio

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.operation_registry import OPERATIONS
from ls_prepost_mcp.server import build_server
from ls_prepost_mcp.service import Service


def test_both_profiles_reject_a_contact_check_flag_on_the_legacy_reference_tool(tmp_path, monkeypatch):
    calls = []

    def capture(self, model: str) -> dict:
        calls.append(model)
        return {"ok": True}

    monkeypatch.setattr(Service, "validate_model_references", capture)
    operation = "validate_model_references"
    settings = Settings(tmp_path / "work")
    arguments = {"model": "deck.k", "native_contact": True}
    full = build_server(settings, "full")
    compact = build_server(settings, "compact")
    with pytest.raises(Exception, match="native_contact"):
        asyncio.run(full.call_tool(operation, arguments))
    with pytest.raises(Exception, match="native_contact"):
        asyncio.run(compact.call_tool(
            "lspp_run_operation", dict(operation=operation, arguments=arguments, execution="direct"),
        ))
    assert not calls
    asyncio.run(full.call_tool(operation, {"model": "deck.k"}))
    assert calls == ["deck.k"] and not (tmp_path / "work").exists()


def test_all_compatibility_names_reject_unknown_arguments_before_dispatch(tmp_path):
    full = build_server(Settings(tmp_path / "work"), "full")
    aliases = {op.name for op in OPERATIONS if op.name != op.target}
    assert "validate_model_references" in aliases
    for name in aliases:
        metadata = full._tool_manager.get_tool(name).fn_metadata
        with pytest.raises(ValueError, match="ignored_option"):
            metadata.pre_parse_json({"ignored_option": None})
        fields = full._tool_manager.get_tool(name).parameters["properties"]
        metadata.pre_parse_json(dict.fromkeys(fields))
    assert not (tmp_path / "work").exists()


def test_legacy_encoded_list_conversion_is_preserved_without_executing_native_work(tmp_path):
    full = build_server(Settings(tmp_path / "work"), "full")
    metadata = full._tool_manager.get_tool("translate_mesh_nodes").fn_metadata
    params = dict(model="fixture.k", node_ids="[3, 7]", offset="[1, 0, -1]", units="mm")
    decoded = metadata.arg_model.model_validate(metadata.pre_parse_json(params))
    assert decoded.node_ids == [3, 7] and decoded.offset == [1., 0., -1.]
    with pytest.raises(ValueError, match="dry_run"):
        metadata.pre_parse_json({**params, "dry_run": True})
    assert params["offset"] == "[1, 0, -1]" and not (tmp_path / "work").exists()
