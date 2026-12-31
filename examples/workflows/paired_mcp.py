"""Run an explicit d3plot comparison in a fresh MCP workspace, with optional pinned native resources."""

import os
import sys
from contextlib import asynccontextmanager

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows.engineering_request import ROOT, require
from ls_prepost_mcp.native_plot_receipts import installation


@asynccontextmanager
async def opened(inputs, output, profile, native_executable):
    """The caller explicitly selects the model files. Only an opt-in path enables native requests."""
    require(profile in ("compact", "full"), "Unknown MCP profile")
    parents = list(dict.fromkeys(path.parent for path in inputs))
    require(all(path.resolve(strict=True) == path and path.is_file() for path in inputs)
            and output.resolve() == output
            and all(not output.is_relative_to(parent) and os.pathsep not in str(parent) for parent in parents),
            "Use regular inputs and a fresh output directory outside all input directories")
    env = dict(os.environ, LSPP_WORKSPACE=str(output / "work"), LSPP_TOOL_PROFILE=profile,
               LSPP_ALLOWED_ROOTS=os.pathsep.join(map(str, parents)),
               PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    for key in ("LSPP_EXECUTABLE", "LSPP_EXECUTABLES"):
        env.pop(key, None)
    native = installation(native_executable, env) if native_executable is not None else None
    if native:
        env.update(LSPP_EXECUTABLE=str(native.executable), LSPP_CONFIG_SOURCE=str(native.config))
    output.mkdir(parents=True, exist_ok=False)
    server = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                   cwd=str(output), env=env)
    try:
        async with stdio_client(server) as (rx, tx), ClientSession(rx, tx) as session:
            await session.initialize()
            yield session, native
    finally:
        if native:
            native.verify()
