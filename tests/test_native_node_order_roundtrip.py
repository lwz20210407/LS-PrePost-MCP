"""Self-owned six-node ADD and explicit LIST observations on a verified 4.13 build."""
import asyncio
import json
import os
from pathlib import Path

import pytest

from examples.workflows import native_node_order as flow
from ls_prepost_mcp.engine.environment import locate_config
from tests.test_native_node_order import FIRST, SOURCE


@pytest.mark.native
@pytest.mark.parametrize(("sid", "profile", "expected", "storage"), [
    (303, "full", FIRST, "ADD"), (304, "compact", sorted(FIRST), "ADD"), (305, "full", FIRST, "LIST"),
], ids=["rejected", "ordered", "explicit"])
def test_owned_native_node_order(pytestconfig, record_property, sid, profile, expected, storage):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Requires a pinned native installation")
    path = pytestconfig.getoption("--native-executable")
    if not path:
        pytest.fail("Set --native-executable")
    exe = Path(path).resolve(strict=True)
    if flow.digest(exe) != flow.BUILD:
        pytest.skip("Order validation is scoped to the verified 4.13 build")
    config = locate_config(exe, os.environ)
    assert config
    before = flow.digest(config), flow.digest(SOURCE)
    folder = pytestconfig._native_root / f"order-{sid}"
    name = "rejected.json" if sid == 303 else "summary.json"
    record_property("native_evidence", str(folder / name))
    try:
        operation = flow.run(model=SOURCE, sid=sid, witness_sid=501, expected=expected, output=folder,
                             executable=exe, profile=profile)
        if sid == 303:
            with pytest.raises(flow.OrderMismatch, match="ADD 303"):
                asyncio.run(operation)
        else:
            asyncio.run(operation)
        result = json.loads((folder / name).read_bytes())
        definition = result["definition"]
        assert definition["storage"] == storage and definition["sid"] == sid and definition["members"] == expected
        observed = result["before_save"]
        assert observed["input_sha256"] == before[1]
        jobs = [observed["job"]]
        if sid == 303:
            assert result["phase"] == "before_save" and "save" not in result
            assert not (folder / "summary.json").exists()
            assert observed["members"] == sorted(FIRST) != expected
            actions = [json.loads(f.read_bytes())["action"] for f in folder.glob("work/jobs/*/job.json")]
            assert sorted(actions) == ["execute_native_program", "prepare_native_program"]
        else:
            jobs.extend([*result["save"]["native_jobs"], result["after_reopen"]["job"]])
            assert result["save"]["raw_reopen"] and (folder / result["main"]).read_bytes() == SOURCE.read_bytes()
            assert result["after_reopen"]["members"] == observed["members"] == expected
            assert result["after_reopen"]["slots"] == observed["slots"]
            assert len(jobs) == len(set(jobs)) == 4
        for jid in jobs:
            job = json.loads((folder / "work" / "jobs" / jid / "job.json").read_bytes())
            proc = job["process"]
            assert job["status"] == "succeeded" and Path(proc["argv"][0]).resolve() == exe
            assert "-nographics" in proc["argv"] and proc["returncode"] == 0
            assert proc["graphics"] is proc["timed_out"] is proc["configuration"]["source_modified"] is False
    finally:
        assert before == (flow.digest(config), flow.digest(SOURCE))
