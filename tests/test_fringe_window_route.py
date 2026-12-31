"""Version-specific opt-in and native process identity for Q02."""

import json
import sys
from types import SimpleNamespace

import pytest

from ls_prepost_mcp import fringe_tools
from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.fringe_validation import make_program, verify_batch
from ls_prepost_mcp.native import versions
from ls_prepost_mcp.service import Service

PRIVATE = "private_desktop"
BUILD = "4.14.0.1"


@pytest.fixture
def service(tmp_path, monkeypatch):
    exe = tmp_path / "lspp.exe"
    exe.write_bytes(b"host fixture")
    (tmp_path / "d3plot").write_bytes(b"main")
    service = Service(Settings(tmp_path, exe))
    monkeypatch.setattr(fringe_tools, "_require_dependencies", lambda: None)
    monkeypatch.setattr(fringe_tools, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(versions, "read_version_resource", lambda _: dict(
        file_version=BUILD, product_version=BUILD, fixed_file_version=BUILD))
    monkeypatch.setitem(sys.modules, "ls_prepost_mcp.fringe_render", SimpleNamespace(
        render=lambda *a: pytest.fail("unexpected render")))
    return service


ARGS = dict(path="d3plot", family="solid", state=16, quantity="von_mises", units="Pa", time_units="s")


@pytest.mark.parametrize("reason", ["default", "headless", "linux", "unknown", "mixed", "older"])
def test_no_silent_graphics_or_inherited_support(tmp_path, monkeypatch, service, reason):
    params = dict(ARGS, render_mode=PRIVATE)
    if reason == "default":
        params.pop("render_mode")
    if reason == "headless":
        params["render_mode"] = reason
    if reason == "linux":
        monkeypatch.setattr(fringe_tools.sys, "platform", "linux")
    if reason in ("older", "unknown", "mixed"):
        version = {"older": "4.13.0.1", "unknown": "4.14.0.2", "mixed": BUILD}[reason]
        monkeypatch.setattr(versions, "read_version_resource", lambda _: dict(
            file_version=version, product_version=version, fixed_file_version="4.13.0.1" if reason == "mixed" else version))
    result = JobResult.model_validate(service.render_fringe(**params))
    assert result.status == "failed" and result.stage == "preparation"
    if reason in ("default", "headless"):
        assert PRIVATE in result.error["message"]
    assert not result.artifacts and not (tmp_path / "jobs").exists()


@pytest.mark.parametrize("kw,zoom", [
    (dict(view="right"), .65), (dict(view="right", zoom=1.33), 1.33), ({}, 1.),
    (dict(family="shell", layer="mid", stored_point="auto"), 1.),
    (dict(family="shell", part_id=20, layer="mid", stored_point="auto"), 1.2),
    (dict(quantity="pressure"), 1.),
    (dict(family="node", quantity="disp_x", part_id=10, units="m"), 1.2),
    (dict(family="node", quantity="velo_y", part_id=10, units="m/s"), 1.2),
    (dict(family="shell", quantity="thickness", part_id=20, units="m"), 1.2),
])
def test_compact_preserves_native_render_mode(service, monkeypatch, kw, zoom):
    seen = []

    def render(bound, request):
        assert bound is service
        seen.append(request)
        return JobResult(operation="render_fringe", status="failed", error={"message": "test stop"})

    monkeypatch.setattr(sys.modules["ls_prepost_mcp.fringe_render"], "render", render)
    response = CompactTools(service).lspp_run_operation(
        "presentation.render_fringe", dict(ARGS, render_mode=PRIVATE, **kw), "direct")
    assert response["error"]["message"] == "test stop"
    request, = seen
    assert (request.file_version, request.render_mode, request.zoom) == (BUILD, PRIVATE, zoom)


@pytest.mark.parametrize("changes", [
    {"private_desktop": False}, {"private_desktop": 1}, {"graphics": False},
    {"process_isolation": "none"}, {"capabilities": {"file_version": "4.13.0.1"}},
    {"launch_mode": "runc"}, {"timed_out": True}, {"returncode": 1}, {"diagnostics": ["invalid"]},
])
def test_desktop_receipt_requires_isolated_windows_job_and_exact_command(tmp_path, changes):
    folder = tmp_path.resolve()
    cfile = folder / "commands.cfile"
    script, program = make_program(2, .5, 20, 1., 2., "right", zoom=.65)
    (folder / "field.scl").write_text(script, encoding="utf8")
    (folder / "program.cfile").write_text(program, encoding="utf8")
    lines = ["new", 'openc d3plot "d3plot"', *program.splitlines(), 'runscript "complete.scl"', "exit"]
    cfile.write_text("\n".join(lines), encoding="utf8")
    pos = lines.index('runscript "field.scl"') + 1
    lines[pos:pos] = ["state 2;fringe 5100;pfringe;", "range avgfrng none"]
    (folder / "lspost.msg").write_text("\n".join([f'openc command "{cfile}" nodialog', *lines]), encoding="utf8")
    process = dict(private_desktop=True, graphics=True, launch_mode="c", returncode=0, diagnostics=[],
                   process_isolation="windows_job", timed_out=False, cwd=str(folder),
                   argv=["a.exe", f"c={cfile}", "w=1024x768"], capabilities=dict(file_version=BUILD))

    def record(data):
        (folder / "job.json").write_text(json.dumps(dict(job_id=folder.name, process=data, status="succeeded")))

    record(process)
    assert verify_batch(folder, script, program, private_desktop=True) == BUILD
    with pytest.raises(ValueError):
        verify_batch(folder, script, program)
    record(dict(process, argv=["a.exe", f"c={cfile}", "-nographics"]))
    with pytest.raises(ValueError):
        verify_batch(folder, script, program, private_desktop=True)
    record(process | changes)
    with pytest.raises(ValueError):
        verify_batch(folder, script, program, private_desktop=True)
