"""Opt-in P04/G03 round trip against an actual transformed shell assembly via MCP."""
import asyncio
import json
import os
from hashlib import sha256
from pathlib import Path

import pytest

from examples.workflows import assembly_nodes as flow
from ls_prepost_mcp.engine.environment import locate_config
from tests.test_transform_roundtrip_native import expected_topology, sha


@pytest.mark.native
@pytest.mark.parametrize(("profile", "selector", "members", "points"), [
    ("full", flow.DEFAULT_BOX, [101, 102, 103, 104], [[10, -2, 3], [11, -2, 3], [11, -1, 3], [10, -1, 3]]),
    ("compact", dict(entity_type="node", predicate=dict(kind="ids", ids=[204, 202])),
     [202, 204], [[0, 1, 0], [-1, 0, 0]]),
])
def test_native_assembly_set(pytestconfig, record_property, profile, selector, members, points):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Requires an explicitly selected native installation")
    path = pytestconfig.getoption("--native-executable")
    if not path:
        pytest.fail("Set --native-executable")
    exe = Path(path)
    config = locate_config(exe, os.environ)
    assert config
    baseline = sha(config)
    source = flow.MODEL.parent
    inputs = {p.name: sha(p) for p in source.iterdir()}
    root = pytestconfig._native_root / ("instance-" + profile)
    record_property("native_evidence", str(root / "selection.json"))
    try:
        result = asyncio.run(asyncio.wait_for(flow.run(root, profile, exe, flow.MODEL, selector, 901), timeout=900))
        assert result == json.loads((root / "selection.json").read_bytes())
        assert result["selected"] == members and result["inputs"] == inputs
        assert result["inventory"] == dict(counts=dict(nodes=8, elements=2), part_ids=[301, 601])
        for actual, expected in zip(result["coordinates"], points, strict=True):
            assert actual == pytest.approx(expected, abs=1e-7)
        for name, expected in expected_topology().items():
            assert result["identity"][name] == expected
        main = Path(result["main"])
        assert main.is_relative_to(root / "jobs") and main.name == "main.k"
        assert main.read_bytes().count(b"*INCLUDE_TRANSFORM") == 2
        assert sha(main.with_name("plate.k")) == inputs["plate.k"]
        card = Path(result["include"])
        assert card == main.with_name(flow.SET_FILE)
        assert card.read_text("ascii").split() == ["*SET_NODE_LIST", "901", *map(str, members)]
        assert sha256(card.read_bytes()).hexdigest() == result["set_sha256"]
        jobs = [jid for row in result["calls"] for jid in row.get("native", [])]
        node_call, = [row for row in result["calls"] if row["operation"] == "list_nodes"]
        jobs.append(node_call["job_id"])
        assert len(set(jobs)) == len(jobs) == 5
        for job in jobs:
            raw = json.loads((root / "jobs" / job / "job.json").read_bytes())
            assert raw["status"] == "succeeded"
    finally:
        assert {p.name: sha(p) for p in source.iterdir()} == inputs
        assert sha(config) == baseline
