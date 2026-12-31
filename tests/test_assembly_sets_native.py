"""Exercise four transformed assembly set outputs via real MCP save/reopen calls."""
import asyncio
import json
import os
from pathlib import Path

import pytest

from examples.workflows import assembly_sets as flow
from ls_prepost_mcp.engine.environment import locate_config
from tests.test_assembly_sets import fixture
from tests.test_transform_roundtrip_native import expected_topology, sha


@pytest.mark.native
@pytest.mark.parametrize(("kind", "profile", "selector", "members", "card"), [
    ("shell", "full", flow.DEFAULT, [201], "*SET_SHELL_LIST 902 201"),
    ("segment", "compact", dict(entity_type="shell", predicate=dict(kind="ids", ids=[401])),
     [[201, 202, 203, 204]], "*SET_SEGMENT 902 201 202 203 204"),
    ("part", "full", dict(entity_type="part", predicate=dict(kind="ids", ids=[601])),
     [601], "*SET_PART_LIST 902 601"),
    ("solid", "compact", dict(entity_type="solid", predicate=dict(
        kind="box", minimum=[10, -2, 3], maximum=[11, -1, 4])), [201], "*SET_SOLID 902 201"),
], ids=["shell", "segment", "part", "solid"])
def test_native_instance_card(pytestconfig, record_property, tmp_path, kind, profile, selector, members, card):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Requires an explicitly selected native installation")
    executable = pytestconfig.getoption("--native-executable")
    if not executable:
        pytest.fail("Set --native-executable")
    exe = Path(executable)
    config = locate_config(exe, os.environ)
    assert config
    baseline = sha(config)
    topology = expected_topology()
    model = flow.MODEL
    if kind == "solid":
        model, _, digests = fixture(tmp_path / "cells", solid=True)
        topology = {key: digests[key] for key in topology}
    inputs = {p.name: sha(p) for p in model.parent.iterdir()}
    root = pytestconfig._native_root / ("instance-" + kind)
    record_property("native_evidence", str(root / "selection.json"))
    try:
        task = flow.run(root, profile, exe, model, selector, 902, kind)
        result = asyncio.run(asyncio.wait_for(task, timeout=900))
        assert result == json.loads((root / "selection.json").read_bytes())
        assert result["members"] == members and result["inputs"] == inputs
        assert result["inventory"] == dict(counts=dict(nodes=16 if kind == "solid" else 8, elements=2),
                                           part_ids=[301, 601])
        assert {k: result["identity"][k] for k in topology} == topology
        assert Path(result["include"]).read_text(encoding="ascii").split() == card.split()
        assert sha(Path(result["main"]).with_name("plate.k")) == inputs["plate.k"]
        assert [x["status"] for x in result["calls"]] == [
            "succeeded", "succeeded", "partial", "succeeded", "succeeded", "partial"]
        jobs = [uid for row in result["calls"] for uid in row.get("native", [])]
        jobs.append(result["calls"][1]["job_id"])
        assert len(jobs) == len(set(jobs)) == 5
        for uid in jobs:
            record = json.loads((root / "jobs" / uid / "job.json").read_bytes())
            assert record["status"] == "succeeded" and record["backend"] == "lsprepost"
            assert record["process"]["returncode"] == 0 and not record["process"]["graphics"]
    finally:
        assert {p.name: sha(p) for p in model.parent.iterdir()} == inputs
        assert sha(config) == baseline
