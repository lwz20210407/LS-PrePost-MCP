"""Direct MCP validation and archive checks after adding the explicit script session route."""

import subprocess
from functools import wraps
from pathlib import Path
from typing import get_type_hints

import pytest
from pydantic import ValidationError

from ls_prepost_mcp import compact_server
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.compact_policy_evidence import (
    BEFORE,
    CATALOG,
    MEASURED,
    MODULE,
    REGISTRY,
    UPDATED,
    _verify_direct_code,
    assert_compact_direct_extension,
)

ROOT = Path(__file__).resolve().parents[1]


def test_script_session_delta_preserves_the_direct_dispatch():
    assert_compact_direct_extension(ROOT / MODULE, MEASURED)
    with pytest.raises(AssertionError):
        assert_compact_direct_extension(ROOT / MODULE, UPDATED[MODULE])


@pytest.mark.parametrize(("name", "prefix"), [
    (MODULE, b"# unexpected statement\n"), (REGISTRY, b"\n"), (CATALOG, b" "),
])
def test_any_unexpected_bytes_in_the_three_sources_are_rejected(tmp_path, name, prefix):
    for entry in UPDATED:
        file = tmp_path / entry
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes((prefix if entry == name else b"") + (ROOT / entry).read_bytes())
    with pytest.raises(AssertionError, match=name):
        assert_compact_direct_extension(tmp_path / MODULE, MEASURED)


@pytest.mark.parametrize(("before", "after"), [
    (b"return function(**arguments)", b"return function()"),
    (b"strict=True", b"strict=False"),
    (b"route, function = None,", b"route, function = True,"),
])
def test_ast_comparison_rejects_dispatched_arguments_or_validation_changes(before, after):
    original = subprocess.check_output(["git", "show", BEFORE + ":" + MODULE], cwd=ROOT, timeout=30)
    current = (ROOT / MODULE).read_bytes()
    assert before in current
    with pytest.raises(AssertionError):
        _verify_direct_code(original, current.replace(before, after))


@pytest.mark.parametrize(("name", "request_args"), [
    ("check_energy", dict(path="glstat", include_parts=False, input_format="ascii", native_check=True)),
    ("render_fringe", dict(path="d3plot", family="solid", quantity="stress_x", state=22, time_units="as_stored")),
    ("extract_database", dict(path="binout", database="deforc", component="x_force", time_units="as_stored")),
    ("save_model", dict(model="main.k", expected_counts={"nodes": 0, "elements": 0}, expected_part_ids=[])),
    ("curve_ops", dict(
        inputs=[dict(name="load", path="data.csv", time_unit="s", value_unit="N", value_column="load")],
        operations=[dict(op="cross_plot", x="extension", y="load", output="load_extension")],
    )),
    ("run_script", dict(language="scl", code="exit", context="batch")),
    ("extract_field", dict(path="d3plot", family="shell", quantity="syy", state=102)),
    ("extract_history", dict(path="d3plot", domain="node", quantity="disp_z", time_units="as_stored")),
])
def test_direct_post_calls_preserve_arguments_and_never_acquire_gui_state(tmp_path, monkeypatch, name, request_args):
    service = Service(Settings(tmp_path))
    calls = []
    operation = getattr(service, name)

    @wraps(operation)
    def invoke(**kwargs):
        calls.append(kwargs)
        return {"operation": name}

    invoke.__annotations__ = get_type_hints(operation, include_extras=True)
    monkeypatch.setattr(service, name, invoke)
    monkeypatch.setattr(compact_server, "operation_route", lambda *args: pytest.fail("GUI lookup"))
    monkeypatch.setattr(service, "_session_manager", lambda: pytest.fail("session lookup"))
    tools = compact_server.CompactTools(service)
    args = request_args.copy() if name in {"run_script", "save_model", "curve_ops"} else dict(request_args, units="as_stored")
    assert tools.lspp_describe_operation(name, "direct")["method"] == name
    assert tools.lspp_run_operation(name, args, "direct", preview=True)["executed"] is False
    with pytest.raises(ValidationError):
        tools.lspp_run_operation(name, dict(args, extra_field=1), "direct")
    with pytest.raises(ValueError, match="direct does not consume"):
        tools.lspp_run_operation(name, args, "direct", session_id="unexpected")
    assert calls == []
    assert tools.lspp_run_operation(name, args, "direct") == {"operation": name}
    assert calls == [args]
