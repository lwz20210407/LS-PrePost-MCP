"""Opt-in real MCP extraction from unmodified CC BY-NC-SA 4.0 honeycomb-crushing data.

Set LSPP_HONEYCOMB_RESULTS to ls-dyna-model in the revision pinned by
test_ascii_force_motion_corpus. No solver, LS-PrePost or network access is used.
"""
import asyncio
import csv
import hashlib
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from ls_prepost_mcp.core.contracts import JobResult
from tests.test_ascii_force_motion_corpus import SHA, original

ROOT = Path(__file__).resolve().parents[1]


def oracle(nodfor, rbdout):
    """Inspect the original fixed-layout samples without importing a database parser."""
    nodes, totals, selection = [], [], []
    with nodfor.open("rb") as f:
        for line in f:
            if b"n o d a l" in line:
                clock = float(line.split()[-1])
            elif b"nd#" in line:
                fields = line.split()
                node, group = int(fields[1]), int(fields[-1])
                row = (clock, node, group, float(fields[7]))
                nodes.append(row)
                if node == 6335:
                    selection.append(row)
            elif b"xtotal=" in line:
                totals.append((clock, group, float(line.split()[5])))
    assert len(nodes) == 316131 and len(totals) == 1503 and len(selection) == 1002
    assert {row[2] for row in selection} == {6, 7}
    rows = rbdout.read_bytes().splitlines()[2:]
    blocks = [rows[i:i + 22] for i in range(0, len(rows), 22)]
    assert len(blocks) == 101
    return [
        (nodfor, "z_force", None, nodes),
        (nodfor, "z_force", [6335], selection),
        (nodfor, "z_total", [6, 7, 5], totals),
        (rbdout, "z_velocity", [3], [(float(b[2].split()[-1]), 3, float(b[8].split()[3])) for b in blocks]),
        (rbdout, "c_rotation_acceleration", [3],
         [(float(b[2].split()[-1]), 3, float(b[21].split()[6])) for b in blocks]),
    ]


def check(work, result, request, expected):
    JobResult.model_validate(result)
    assert result["status"] == "succeeded", result.get("error")
    data = result["data"]
    assert data["backend"] == "ls-dyna-ascii" and data["source_kind"] == "ascii"
    assert data["source_sha256"] == SHA[request["database"]]
    assert data["row_count"] == len(expected) and data["units"] == data["time_units"] == "as_stored"
    assert data["source_column_names"]["value"] and "native_comparison" not in data
    assert data["state_count"] == len({r[0] for r in expected})
    artifact, = result["artifacts"]
    path = Path(artifact["path"]).resolve(strict=True)
    assert path.is_relative_to(work) and path.parent.name == result["job_id"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == artifact["sha256"]
    job = json.loads((path.parent / "job.json").read_bytes())
    assert job["inputs"] == [{"path": request["path"], "sha256": data["source_sha256"]}]
    assert job["status"] == "succeeded" and artifact["verification"] == "verified"
    keys = ["entity_id"]
    if len(expected[0]) == 4:
        keys.append("set_id")
        assert data["entity_metadata"]["selected_set_ids"] == [r[2] for r in expected[:data["entity_count"]]]
    assert data["column_key"] == keys and data["ids"] == [r[1] for r in expected[:data["entity_count"]]]
    with path.open(encoding="utf-8", newline="") as f:
        rows = csv.reader(f)
        assert next(rows) == ["time", *keys, request["component"]]
        for observed, target in zip(rows, expected, strict=True):
            assert tuple(map(float, observed)) == target
    return dict(job_id=result["job_id"], database=request["database"], component=request["component"],
                selection=request.get("entity_ids"), states=data["state_count"], checked=len(expected),
                entities=data["entity_count"], source_sha256=data["source_sha256"], csv_sha256=artifact["sha256"])


async def run_profile(work, profile, cases):
    work.mkdir()
    env = {key: value for key, value in os.environ.items() if not key.startswith("LSPP_")}
    env.update(LSPP_WORKSPACE=str(work), LSPP_ALLOWED_ROOTS=str(cases[0][0].parent), LSPP_TOOL_PROFILE=profile,
               PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    params = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                   cwd=str(work), env=env)
    records = []
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        names = {tool.name for tool in (await session.list_tools()).tools}
        assert ("extract_database" if profile == "full" else "lspp_run_operation") in names
        for source, component, ids, expected in cases:
            arguments = dict(path=str(source), database=source.name, component=component,
                             units="as_stored", time_units="as_stored", native_check=False)
            if ids:
                arguments["entity_ids"] = ids
            if profile == "full":
                response = await session.call_tool("extract_database", arguments)
            else:
                response = await session.call_tool("lspp_run_operation", dict(
                    operation="extract_database", arguments=arguments, execution="direct"
                ))
            assert not response.isError, str(response.content)[:500]
            result = response.structuredContent or json.loads(response.content[0].text)
            records.append(check(work, result.get("result", result), arguments, expected))
    return records


def test_unmodified_honeycomb_mcp_both_profiles(tmp_path):
    sources = [original(name) for name in ("nodfor", "rbdout")]
    cases = oracle(*sources)
    records = {p: asyncio.run(run_profile(tmp_path / p, p, cases)) for p in ("full", "compact")}
    assert len({r["job_id"] for results in records.values() for r in results}) == 10
    for a, b in zip(records["full"], records["compact"], strict=True):
        assert a["csv_sha256"] == b["csv_sha256"]
    assert [original(name) for name in ("nodfor", "rbdout")] == sources
    (tmp_path / "ascii-force-motion.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
