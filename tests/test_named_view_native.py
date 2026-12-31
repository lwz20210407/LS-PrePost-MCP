"""G01 regression. Every native request uses its own child desktop and owned session."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from examples.workflows import named_view as probe
from examples.workflows.engineering_request import ROOT, call, connect
from ls_prepost_mcp.engine.desktop import private_desktop
from ls_prepost_mcp.engine.environment import locate_config
from ls_prepost_mcp.engine.processes import OwnedProcess
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.native.versions import require_capability


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_bookmark_schema_in_each_mcp_profile(tmp_path, profile):
    import asyncio

    async def inspect():
        async with connect(tmp_path, profile) as session:
            if profile == "compact":
                item = await call(session, profile, "lspp_describe_operation", operation="set_view", execution="direct")
                schema = item["input_schema"]
            else:
                schema, = [t.inputSchema for t in (await session.list_tools()).tools if t.name == "set_view"]
            assert {"save_native_view_name", "restore_native_view_name"} <= schema["properties"].keys()
            for _, arguments in probe.STEPS:
                assert arguments.keys() <= schema["properties"].keys()

    asyncio.run(inspect())


@pytest.mark.native
@pytest.mark.parametrize("profile", ["full", "compact"])
def test_native_orientation_recall_in_private_gui(pytestconfig, profile):
    if not pytestconfig.getoption("--run-native") or not pytestconfig.getoption("--native-gui"):
        pytest.skip("G01 requires --run-native and --native-gui")
    executable = pytestconfig.getoption("--native-executable")
    if not executable or os.name != "nt":
        pytest.fail("Use an explicit Windows LS-PrePost executable")
    exe = Path(executable).resolve(strict=True)
    version = require_capability(exe, "visible_graphics")
    if version["file_version"] != "4.13.0.1":
        pytest.skip("Native named view has only been qualified on 4.13.0.1")
    config = locate_config(exe, os.environ)
    assert config and config.is_file()
    folder = pytestconfig._native_root / ("view-" + profile)
    folder.mkdir()
    before = probe.digest(config.read_bytes())
    env = dict(os.environ, LSPP_CONFIG_SOURCE=str(config), PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))),
               PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", TEMP=str(folder), TMP=str(folder))
    with private_desktop() as desktop:
        args = [sys.executable, "-B", "-m", "examples.workflows.named_view",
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
    data = json.loads((folder / "observations.json").read_bytes())
    assert data["profile"] == profile and data["model_sha256"] == probe.digest(probe.fixture())
    assert data["comparisons"]["pose"]["differing_pixels"] == 0
    assert data["comparisons"]["move"]["differing_pixels"] > 0
    assert data["comparisons"]["return"]["differing_pixels"] == 0
