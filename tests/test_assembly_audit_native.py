"""P09 opt-in checks for a nested assembly in both MCP tool profiles."""

import asyncio
import hashlib
import json
from pathlib import Path

import pytest

from examples.workflows.engineering_request import call, connect
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.jobs import atomic_json
from tests.test_include_model_audit import LIMITS, OPTIONS, assembly


async def exercise(work, profile, dirty, executable):
    main, payload, originals = assembly(work, dirty)
    async with connect(work, profile, executable) as session:
        opts = dict(model=str(main), thresholds=LIMITS if dirty else None, **OPTIONS)
        if executable is None:
            # A deliberately absent executable must never result in a successful native check.
            reply = await call(session, profile, "check_model", **opts)
            assert reply["status"] == "failed" and reply["data"]["complete"] is False
            assert all(p.read_bytes() == raw for p, raw in originals.items())
            return
        result = await call(session, profile, "check_model", **opts)
        atomic_json(work / "result.json", result)
        job = JobResult.model_validate(result)
        assert job.execution_accepted, job.error
        assert job.check_status == ("failed" if dirty else "passed")
        data = job.data
        assert data["complete"] and data["read_only"] and data["ok"] is (not dirty)
        info = data["assembly"]
        assert len(info["files"]) == 3 and len(info["references"]) == 2
        assert info["snapshot_sha256"] == hashlib.sha256(payload).hexdigest() == data["keyword_check"]["model_sha256"]
        assert info["snapshot_sha256"] == data["model_audit"]["model_sha256"]
        assert Path(info["snapshot"]).read_bytes() == payload
        assert (work / "jobs" / job.job_id / "input_data").read_bytes() == payload
        assert all(p.read_bytes() == raw for p, raw in originals.items())
        assert {Path(item["path"]): item["sha256"] for item in info["files"]} == {
            p: hashlib.sha256(b).hexdigest() for p, b in originals.items()}
        quality = data["quality"]
        assert quality["nodes"] == (86 if dirty else 85)
        assert quality["solids"]["hexahedra"]["count"] == 24
        assert quality["solids"]["tetrahedra"]["count"] == quality["shells"]["count"] == 1
        if dirty:
            assert {301, 501, 601, 901} <= {row["entity_id"] for row in data["model_audit"]["issues"]}
            assert quality["coincident_nodes"]["pairs"] == [dict(a=301, b=701, distance=0.)]
        else:
            assert data["model_audit"]["issues"] == []
        report = json.loads((work / "jobs" / job.job_id / "recipe-result.json").read_bytes())
        assert report["data"]["keyword_check"] == data["keyword_check"]


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_assembly_check_via_mcp_requires_explicit_native_binary(tmp_path, profile):
    asyncio.run(exercise(tmp_path, profile, False, None))


@pytest.mark.native
def test_native_assembly_models(pytestconfig):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("P09 requires --run-native")
    executable = pytestconfig.getoption("--native-executable")
    if not executable:
        unavailable = pytest.fail if pytestconfig.getoption("--native-strict") else pytest.skip
        unavailable("Use --native-executable")
    for profile in ("full", "compact"):
        for label, dirty in (("clean", False), ("defects", True)):
            folder = pytestconfig._native_root / ("assembly-" + profile + "-" + label)
            folder.mkdir()
            asyncio.run(exercise(folder, profile, dirty, Path(executable)))
