"""Host-only Q02 routing checks. No LS-PrePost executable or result SDK is required."""

import asyncio
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from ls_prepost_mcp import fringe_tools
from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.native import versions
from ls_prepost_mcp.operation_registry import MIGRATION_META_NAMESPACE, resolve_operation
from ls_prepost_mcp.server import build_server
from ls_prepost_mcp.service import Service

ROOT = Path(__file__).resolve().parents[1]
NAME = "render_fringe"
ID = "presentation.render_fringe"
ARGS = dict(path="d3plot", family="solid", quantity="von_mises", units="MPa", time_units="ms")
OLD = {"render_snapshot": "native", "render_gui_field": "session"}


def test_batch_discovery_never_routes_to_a_session(tmp_path):
    service = Service(Settings(tmp_path))
    compact = CompactTools(service)
    record = resolve_operation(ID)
    assert record.name == record.target == NAME and record.task_id == "Q02"
    assert not record.workflow and record.session_route is record.legacy_until is None
    for name, route in OLD.items():
        old = resolve_operation(name)
        assert (old.target, old.legacy_until, old.session_route) == (NAME, "v0.6", route)
        assert compact.lspp_describe_operation(name)["migration_target_registered"]
    for reference in (ID, NAME):
        with pytest.raises(ValueError):
            compact.lspp_describe_operation(reference, "gui", "session")
        assert compact.lspp_run_operation(reference, dict(ARGS, state=1), "direct", preview=True)["executed"] is False
        with pytest.raises(ValueError):
            compact.lspp_run_operation(reference, dict(ARGS, state=1), "direct", session_id="session")
    with service._native_context.using(object()), pytest.raises(ValueError, match="batch"):
        service.render_fringe(**ARGS, state=1)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("values", [
    {}, {"state": 1, "time": 0}, {"state": True}, {"state": 1.0}, {"state": "1"}, {"state": 0},
    {"time": True}, {"time": "1.5"}, {"time": float("inf")}, {"time": float("nan")},
    {"state": 1, "part_id": False}, {"state": 1, "part_id": 2_000_000_001}, {"state": 1, "part_id": "null"},
    {"state": 1, "layer": "outer"}, {"state": 1, "stored_point": 1},
    {"state": 1, "zoom": True}, {"state": 1, "zoom": .01}, {"state": 1, "zoom": 11},
    {"state": 1, "quantity": "effective_plastic_strain"}, {"state": 1, "units": "dimensionless"},
    {"state": 1, "family": "shell", "stored_point": 1, "layer": "mid", "part_id": 2, "view": "right"},
    {"state": 1, "family": "shell", "stored_point": 1, "layer": "mid", "part_id": 2, "zoom": 1.1},
    {"state": 1, "family": "shell", "stored_point": True, "layer": "mid"},
    {"state": 1, "family": "shell", "stored_point": "auto"},
    {"state": 1, "family": "shell", "stored_point": "AUTO", "layer": "mid"},
    {"state": 1, "family": "shell", "stored_point": "2", "layer": "mid"},
    {"state": 1, "family": "shell", "stored_point": "auto", "layer": "inner", "units": "1",
     "quantity": "effective_plastic_strain"},
    {"state": 1, "stored_point": "auto", "layer": "outer"},
    {"state": 1, "family": "shell", "stored_point": 1, "layer": "mid", "zoom": 1.1},
    {"state": 1, "family": "shell", "stored_point": 1, "layer": "mid", "view": "right"},
    {"state": 1, "family": "shell"}, {"state": 1, "quantity": "stress"}, {"state": 1, "view": "side"},
    {"state": 1, "averaging": "minmax"}, {"state": 1, "units": " "}, {"state": 1, "units": "N"},
    {"state": 1, "time_units": "MPa"}, {"state": 1, "time_units": "ms\nextra"},
])
def test_bad_requests_are_rejected_before_reading(tmp_path, monkeypatch, values):
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "_result_plan", lambda _: pytest.fail("unexpected file access"))
    with pytest.raises(ValueError):
        service.render_fringe(**{**ARGS, **values})


@pytest.fixture
def setup_case(tmp_path, monkeypatch):
    exe = tmp_path / "renamed.exe"
    exe.write_bytes(b"never executed")
    source = tmp_path / "d3plot"
    source.write_bytes(b"host routing fixture")
    service = Service(Settings(tmp_path, exe))
    monkeypatch.setattr(fringe_tools, "version", lambda _: "2.0.4")
    monkeypatch.setattr(fringe_tools, "import_module", lambda _: object())
    monkeypatch.setattr(versions, "read_version_resource", lambda _: None)
    monkeypatch.setitem(sys.modules, "ls_prepost_mcp.fringe_render",
                        SimpleNamespace(render=lambda *a: pytest.fail("unexpected execution")))
    return service


def test_no_fallback_on_unsupported_family_dependencies_or_version(tmp_path, setup_case, monkeypatch):
    def refusal(message, path="d3plot"):
        result = JobResult.model_validate(setup_case.render_fringe(**dict(ARGS, path=path), state=1))
        assert result.status == "failed" and result.stage == "preparation" and result.operation == NAME
        assert message in result.error["message"] and not result.artifacts and result.job_id is None

    refusal("outside", str(tmp_path.parent / "d3plot"))
    refusal("Network", "//remote/share/d3plot")
    refusal("file version")
    monkeypatch.setattr(versions, "read_version_resource", lambda _: {"file_version": "4.13.1.0"})
    refusal("file version")
    monkeypatch.setattr(fringe_tools, "version", lambda _: "2.0.3")
    refusal("2.0.4")
    monkeypatch.setattr(fringe_tools, "version", lambda _: "2.0.4")
    monkeypatch.setattr(fringe_tools, "import_module", missing)
    refusal("results extra")
    (tmp_path / "d3plotaa").write_bytes(b"another epoch")
    refusal("Adaptive")
    assert not (tmp_path / "jobs").exists()


def missing(_):
    raise ImportError("no SDK")


@pytest.mark.parametrize("build", ["4.10.0.1", "4.11.0.1", "4.12.0.1", "4.13.0.1"])
def test_exact_resource_and_user_scope_bound_once(tmp_path, setup_case, monkeypatch, build):
    fixed = "4.9.0.1" if build in ("4.10.0.1", "4.11.0.1") else build
    monkeypatch.setattr(versions, "read_version_resource", lambda _: dict(
        file_version=build, product_version=build, fixed_file_version=fixed, product_name="LS-PrePost"))
    (tmp_path / "d3plot01").write_bytes(b"continuation")
    captured = []

    def render(service, request):
        assert service is setup_case
        captured.append(request)
        return JobResult(operation=NAME, status="failed", error={"message": "mock stop"})

    monkeypatch.setattr(sys.modules["ls_prepost_mcp.fringe_render"], "render", render)
    result = CompactTools(setup_case).lspp_run_operation(
        ID, dict(ARGS, time=0.5, part_id=100028, view="right"), "direct")
    assert result["status"] == "failed" and result["error"]["message"] == "mock stop"
    request, = captured
    assert request.plan.paths == (request.path, tmp_path / "d3plot01")
    assert request.path == tmp_path / "d3plot" and request.file_version == build
    assert request.executable == tmp_path / "renamed.exe"
    assert (request.part_id, request.time, request.state, request.view) == (100028, 0.5, None, "right")
    assert (request.units, request.time_units, request.averaging) == ("MPa", "ms", "none")
    setup_case.render_fringe(**dict(ARGS, state=2, family="shell", quantity="stress_y", layer="mid", stored_point=1))
    sheet = captured[-1]
    assert (sheet.averaging, sheet.zoom, sheet.layer, sheet.stored_point) == ("minmax", 1.0, "mid", 1)
    setup_case.render_fringe(**dict(ARGS, state=2, family="shell", quantity="effective_plastic_strain",
                                   units="1", stored_point=5, layer="outer", averaging="none", part_id=3000))
    part = captured[-1]
    assert (part.averaging, part.part_id, part.layer, part.stored_point) == ("none", 3000, "outer", 5)
    assert part.zoom == 1.0
    selected = dict(ARGS, state=1, family="shell", stored_point=1, layer="mid", part_id=2)
    setup_case.render_fringe(**selected)
    shell = captured[-1]
    assert (shell.part_id, shell.averaging, shell.zoom) == (2, "minmax", 1.2)
    CompactTools(setup_case).lspp_run_operation(
        ID, dict(selected, averaging="nodal", stored_point="auto", zoom=1.), "direct")
    shell = captured[-1]
    assert (shell.part_id, shell.averaging, shell.zoom, shell.stored_point) == (2, "nodal", 1., "auto")
    CompactTools(setup_case).lspp_run_operation(
        ID, dict(ARGS, time=.25, family="shell", quantity="pressure", layer="inner",
                 stored_point="auto", averaging="none", part_id=20), "direct")
    auto = captured[-1]
    assert (auto.time, auto.layer, auto.stored_point, auto.part_id) == (.25, "inner", "auto", 20)


@pytest.mark.parametrize("quantity, family, units", [
    ("disp_z", "node", "mm"), ("disp_magnitude", "node", "m"), ("velo_z", "node", "mm/ms"),
    ("thickness", "shell", "mm"),
])
def test_part_channels_select_no_averaging(setup_case, monkeypatch, quantity, family, units):
    build = "4.13.0.1"
    monkeypatch.setattr(versions, "read_version_resource", lambda _: dict(
        file_version=build, product_version=build, fixed_file_version=build, product_name="LS-PrePost"))
    captured = []

    def render(service, request):
        captured.append(request)
        return JobResult(operation=NAME, status="failed", error={"message": "mock stop"})

    monkeypatch.setattr(sys.modules["ls_prepost_mcp.fringe_render"], "render", render)
    args = dict(ARGS, family=family, quantity=quantity, units=units, part_id=20, time=0.5)
    setup_case.render_fringe(**args)
    CompactTools(setup_case).lspp_run_operation(ID, dict(args, zoom=0.8), "direct")
    assert [r.zoom for r in captured] == [1.2, 0.8]
    for request in captured:
        assert (request.family, request.quantity, request.time, request.units) == (family, quantity, 0.5, units)
        assert request.part_id == 20 and request.averaging == "none"
        assert request.layer is request.stored_point is None


@pytest.mark.parametrize("channel", ["disp_z", "velo_z", "disp_magnitude", "thickness"])
@pytest.mark.parametrize("invalid", [
    dict(part_id=None), dict(view="right"), dict(stored_point=1), dict(stored_point="auto"), dict(layer="mid"),
    dict(family="solid"), dict(averaging="nodal"), dict(averaging="minmax"), dict(units="MPa"),
])
def test_part_channels_reject_ambiguous_requests_before_io(tmp_path, monkeypatch, channel, invalid):
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "_result_plan", lambda _: pytest.fail("unexpected file access"))
    args = dict(ARGS, state=2, family="shell" if channel == "thickness" else "node", part_id=20,
                quantity=channel, units="m/s" if channel == "velo_z" else "mm")
    with pytest.raises(ValueError):
        service.render_fringe(**(args | invalid))


@pytest.mark.parametrize("quantity, family, units", [
    ("disp_z", "shell", "mm"), ("thickness", "node", "mm"), ("von_mises", "node", "MPa"),
    ("thickness", "shell", "mm"), ("disp_z", "node", "m/s"), ("velo_z", "node", "mm"),
])
def test_inconsistent_part_or_first_thickness_frame(tmp_path, monkeypatch, quantity, family, units):
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "_result_plan", lambda _: pytest.fail("unexpected file access"))
    with pytest.raises(ValueError):
        service.render_fringe(**dict(ARGS, state=1, part_id=20, family=family, quantity=quantity, units=units))


def test_full_rejects_extra_arguments_only_on_render_fringe(tmp_path):
    server = build_server(Settings(tmp_path), "full")
    tool = server._tool_manager.get_tool
    new = tool(NAME)
    assert new.parameters["additionalProperties"] is False
    for name in OLD:
        assert tool(name).fn_metadata.arg_model.model_config.get("extra") != "forbid"
    for kwargs in (dict(session_id="existing"), dict(color_range=[0, 1500]), dict(integration_point=2),
                   dict(native_executable="untrusted"), dict(output="elsewhere"), dict(launch_mode="runc")):
        with pytest.raises(ValueError):
            new.fn_metadata.arg_model.model_validate(dict(ARGS, state=1, **kwargs))
    assert not list(tmp_path.iterdir())


def decoded(result):
    return result.structuredContent or json.loads(result.content[0].text)


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_real_stdio_discovery_rejection_and_preflight_without_execution(tmp_path, profile):
    async def check():
        env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))),
                   LSPP_TOOL_PROFILE=profile, LSPP_WORKSPACE=str(tmp_path), LSPP_ALLOWED_ROOTS="",
                   LSPP_EXECUTABLE="", LSPP_EXECUTABLES="{}")
        params = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"], env=env)
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            tools = {t.name: t for t in (await client.list_tools()).tools}
            if profile == "full":
                schema = tools[NAME].inputSchema
                for name in OLD:
                    meta = tools[name].model_dump(by_alias=True)["_meta"][MIGRATION_META_NAMESPACE]
                    assert meta["migration_target_registered"] and meta["migration_target"] == NAME
            else:
                assert set(tools) == {"lspp_find_operations", "lspp_describe_operation", "lspp_run_operation"}
                found = decoded(await client.call_tool("lspp_find_operations", {"query": NAME}))
                assert any(r["operation_id"] == ID for r in found["operations"])
                schema = decoded(await client.call_tool("lspp_describe_operation", {"operation": ID}))["input_schema"]
            assert schema["additionalProperties"] is False and set(schema["required"]) == set(ARGS)

            assert "node" in schema["properties"]["family"]["enum"]
            points = schema["properties"]["stored_point"]["anyOf"]
            assert any(p.get("const") == "auto" for p in points)
            assert any(p.get("type") == "integer" for p in points)
            quantities = schema["properties"]["quantity"]["enum"]
            assert {"disp_z", "disp_magnitude", "velo_z", "thickness"} <= set(quantities)

            async def call(**kwargs):
                args = dict(ARGS, state=1) | kwargs
                if profile == "full":
                    return await client.call_tool(NAME, args)
                return await client.call_tool("lspp_run_operation", dict(
                    operation=ID, arguments=args, execution="direct"))

            for bad in (dict(part_id="null"), dict(session_id="existing"), dict(color_range=[0, 1500]), dict(time=0)):
                assert (await call(**bad)).isError
            shell = dict(family="shell", stored_point="auto")
            assert (await call(**shell)).isError
            assert (await call(**shell, layer="outer", quantity="effective_plastic_strain", units="1")).isError
            auto = decoded(await call(**shell, layer="mid"))
            assert auto["status"] == "failed" and auto["stage"] == "preparation" and not auto["job_id"]
            bad_source = decoded(await call())
            assert bad_source["status"] == "failed" and bad_source["stage"] == "preparation"
            assert not bad_source["artifacts"] and not bad_source["job_id"]

    asyncio.run(asyncio.wait_for(check(), timeout=90))
    assert not list(tmp_path.iterdir())
