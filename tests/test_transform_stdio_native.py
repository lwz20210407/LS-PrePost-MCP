"""Exercise the public two-instance example through a real MCP stdio server."""
import asyncio
import json
import os
import shutil
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.engine.environment import locate_config
from tests.test_transform_roundtrip_native import sha

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.native
@pytest.mark.parametrize("mode", ["full", "compact"])
def test_transform_stdio_example(pytestconfig, mode):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Select a real LS-PrePost batch installation explicitly")
    exe = pytestconfig.getoption("--native-executable")
    if not exe:
        pytest.fail("Set --native-executable")
    config = locate_config(Path(exe), os.environ)
    assert config
    config_before = sha(config)
    root = pytestconfig._native_root / ("stdio-" + mode)
    source = root / "input"
    shutil.copytree(ROOT / "examples/native/include_transform", source)
    files = {p.name: sha(p) for p in source.glob("*.k")}

    async def scenario():
        env = dict(os.environ, LSPP_WORKSPACE=str(root / "work"), LSPP_TOOL_PROFILE=mode,
                   LSPP_EXECUTABLE=str(exe), LSPP_ALLOWED_ROOTS=str(source), LSPP_TIMEOUT="90",
                   PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))), PYTHONDONTWRITEBYTECODE="1")
        host = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                     cwd=str(root), env=env)
        async with stdio_client(host) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()

                async def invoke(name, arguments):
                    if mode == "compact":
                        arguments = dict(operation=name, arguments=arguments, execution="direct")
                        name = "lspp_run_operation"
                    response = await session.call_tool(name, arguments)
                    assert not response.isError, response.content
                    return response.structuredContent or json.loads(response.content[0].text)

                args = dict(model=str(source / "main.k"), expected_counts={"nodes": 8, "elements": 2},
                            expected_part_ids=[301, 601])
                saved = await invoke("save_model", args)
                verified = JobResult.model_validate(saved)
                assert verified.status == "succeeded" and verified.check_status == "passed", verified.error
                assert any(c.name == "native_transform_geometry" for c in verified.checks)
                dest = Path(saved["data"]["main"])
                assert dest.is_relative_to(root / "work") and dest.name == "main.k"
                assert {p.name: sha(p) for p in dest.parent.iterdir()} == files
                rows = await invoke("list_nodes", {"model": str(dest)})
                assert rows["status"] == "succeeded", rows.get("error")
                coords = {row[0]: row[1:] for row in rows["data"]["rows"]}
                assert len(coords) == 8 and coords[101] == [10., -2., 3.]
                assert coords[203] == pytest.approx([-1., 1., 0.], abs=1e-6)
                bad = await invoke("save_model", dict(args, expected_part_ids=[301, 600]))
                assert bad["status"] == "failed" and not bad["artifacts"]
                assert bad["data"]["differences"][0]["field"] == "part_ids"
                (root / "results.json").write_text(json.dumps(dict(
                    saved=saved, nodes=rows, rejected=bad), indent=2), encoding="utf8")

    try:
        asyncio.run(asyncio.wait_for(scenario(), timeout=450))
    finally:
        assert {p.name: sha(p) for p in source.iterdir()} == files
        assert sha(config) == config_before
