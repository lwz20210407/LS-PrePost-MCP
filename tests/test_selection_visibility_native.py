"""G03 regression. Every native request uses its own child desktop and owned session."""

import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from examples.workflows import selection_visibility as probe
from examples.workflows.engineering_request import ROOT, call, connect
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.engine.desktop import private_desktop
from ls_prepost_mcp.engine.environment import locate_config
from ls_prepost_mcp.engine.processes import OwnedProcess
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.native.versions import require_capability


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_disk_fixture_and_gui_request_schemas(tmp_path, profile):
    pytest.importorskip("ansys.dyna.core", reason="The disk selector reads *ELEMENT_SHELL named fields")

    async def inspect():
        work = tmp_path / "w"
        work.mkdir()
        model = work / "panels.k"
        model.write_bytes(probe.fixture())
        async with connect(work, profile) as session:
            result = await call(session, profile, "query_entities", path=str(model), source_kind="keyword",
                                selector=probe.SELECTOR)
            job = JobResult.model_validate(result)
            assert job.execution_accepted and job.data["read_only"]
            tip = [r["entity_id"] for r in job.data["entities"]]
            assert tip == [4, 8, 12]
            tools = {t.name: t.inputSchema for t in (await session.list_tools()).tools}
            for _, name, params, _ in probe.plan(tip):
                args = dict(params, session_id="a" * 32)
                if profile == "compact":
                    preview = await call(session, profile, "lspp_run_operation", operation=name, arguments=args,
                                         execution="direct", preview=True)
                    assert preview["arguments_valid"] and not preview["executed"]
                else:
                    assert set(tools[name]["required"]) <= args.keys() <= tools[name]["properties"].keys()
        assert model.read_bytes() == probe.fixture()

    probe.asyncio.run(inspect())


def test_selection_request_forwards_boolean_operation(tmp_path, monkeypatch):
    calls = []

    async def record(session, profile, operation, /, **params):
        calls.append((operation, params))
        return {"status": "succeeded"}

    monkeypatch.setattr(probe, "call", record)
    label, op, args, _ = next(row for row in probe.plan(probe.TIP) if row[0] == "intersection")
    probe.asyncio.run(probe._invoke(None, "full", "sid", tmp_path, label, op, **args))
    assert calls == [("combine_gui_selections", dict(args, session_id="sid"))]
    assert calls[0][1]["operation"] == "intersection"


def test_count_does_not_mask_a_changed_blank_or_hidden_part():
    def state(active):
        raw = b"".join(struct.pack("!BqB", 2, eid, int(eid in active)) for eid in probe.ALL)
        metadata = dict(format="native_display_active_v1", record_format="!BqB", file="visibility.bin",
                        count=6, byte_count=60, active_count=3, inactive_in_visible_parts=1, sha256=probe.digest(raw))
        return dict(part_visibility=probe.PARTS, visibility_binary=metadata), raw

    original, flags = state(probe.VISIBLE)
    assert probe.check_display(original, flags, probe.VISIBLE, probe.PARTS) == probe.digest(flags)
    swapped, other = state([102, 104, 105])
    with pytest.raises(ValueError, match="Blank"):
        probe.check_display(swapped, other, probe.VISIBLE, probe.PARTS)
    with pytest.raises(ValueError, match="Part visibility drift"):
        probe.check_display(dict(original, part_visibility={"11": True, "22": True}), flags, probe.VISIBLE, probe.PARTS)


@pytest.mark.parametrize("bad", ["pall", "   PALL ", "edge; pall", "blank selection", "unblank all 10"])
def test_reject_any_visibility_reset_in_selection(bad):
    with pytest.raises(ValueError, match="Selection touched"):
        probe.check_commands([bad])


@pytest.mark.native
@pytest.mark.gui
@pytest.mark.parametrize("profile", ["full", "compact"])
def test_selection_keeps_blank_and_hidden_part_in_private_gui(pytestconfig, profile):
    if not pytestconfig.getoption("--run-native") or not pytestconfig.getoption("--native-gui"):
        pytest.skip("G03 requires --run-native and --native-gui")
    executable = pytestconfig.getoption("--native-executable")
    if not executable or os.name != "nt":
        pytest.fail("Use an explicit Windows LS-PrePost executable")
    exe = Path(executable).resolve(strict=True)
    version = require_capability(exe, "visible_graphics")
    config = locate_config(exe, os.environ)
    assert config and config.is_file()
    folder = pytestconfig._native_root / ("visibility-" + profile)
    folder.mkdir()
    before = probe.digest(config.read_bytes())
    env = dict(os.environ, LSPP_CONFIG_SOURCE=str(config), PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))),
               PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", TEMP=str(folder), TMP=str(folder))
    with private_desktop() as desktop:
        args = [sys.executable, "-B", "-m", "examples.workflows.selection_visibility",
                str(folder), profile, str(exe), desktop]
        atomic_json(folder / "launch.json", dict(file_version=version, private_desktop=desktop, profile=profile,
                                                 executable_sha256=probe.digest(exe.read_bytes()), config_sha256=before))
        try:
            with (folder / "worker.log").open("xb") as log:
                with OwnedProcess(args, cwd=ROOT, env=env, desktop=desktop, stdin=subprocess.DEVNULL,
                                  stdout=log, stderr=subprocess.STDOUT) as child:
                    code = child.process.wait(timeout=pytestconfig.getoption("--native-timeout"))
        finally:
            assert probe.digest(config.read_bytes()) == before
    assert code == 0, (folder / "worker.log").read_text(encoding="utf8", errors="replace")[-3000:]
    data = probe.read(folder / "observations.json")
    assert data["profile"] == profile and data["model_sha256"] == probe.digest(probe.fixture())
    assert len(data["selections"]) == len(probe.plan(probe.TIP)) + 1
    assert len({step["visibility_sha256"] for step in data["selections"][:-1]}) == 1
    assert data["selections"][0]["visibility_sha256"] != data["selections"][-1]["visibility_sha256"]
