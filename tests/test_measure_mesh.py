"""A08 recipe discovery and independent geometry checks without a native executable."""
import asyncio
import math

import pytest

from examples.workflows import measure_mesh as client
from examples.workflows.engineering_request import connect

PLATE = client.ROOT / "examples/native/macro_pick/plate.k"
PARAMS = dict(mesh_bounds={}, node_distance=dict(start_id=137, end_id=11))


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_measure_discovery_over_stdio(tmp_path, profile):
    async def check():
        async with connect(tmp_path / "work", profile) as session:
            identities = await client.discover(session, profile, PARAMS)
            assert set(identities) == set(PARAMS)

    asyncio.run(check())


@pytest.mark.parametrize("body", [
    "*INCLUDE\nother.k", "*NODE\n11,1,2,3", "*NODE_LONG\n33,1,2,3", "*NODE\n33,nan,1,2",
])
def test_only_flat_complete_geometry(tmp_path, body):
    path = tmp_path / "deck.k"
    path.write_bytes(PLATE.read_bytes().replace(b"*END", body.encode() + b"\n*END"))
    with pytest.raises(ValueError):
        client.reference(path, 137, 11)


@pytest.mark.parametrize("ids", [(1, 2), (137, 137), (True, 11)])
def test_requires_distinct_stored_user_ids(ids):
    with pytest.raises(ValueError, match="node user ID"):
        client.reference(PLATE, *ids)


def test_planar_model_and_signed_distance():
    ref = client.reference(PLATE, 137, 11)
    assert ref["bounds"] == {"min": [0, 2, 3], "max": [1, 3, 3]}
    assert ref["delta"] == [-1, -1, 0] and ref["distance"] == math.sqrt(2)
    for name, row in [("mesh_bounds", "4,0,2,3,1,3,3"), ("node_distance", "137,11,-1,-1,0,1.414213538")]:
        client.check_csv(name, (client.HEADERS[name] + "\n" + row).encode(), ref)


@pytest.mark.parametrize("row", [
    "11,137,-1,-1,0,1.414213538", "137,11,1,1,0,1.414213538", "137,11,-1,-1,0,NaN",
    "137,11,-1,-1,0,1.414213538\n137,11,-1,-1,0,1.414213538", "137,11,-1,-1,0,1.414213538,",
])
def test_rejects_misleading_csv(row):
    raw = (client.HEADERS["node_distance"] + "\n" + row).encode()
    with pytest.raises(ValueError):
        client.check_csv("node_distance", raw, client.reference(PLATE, 137, 11))


def test_bound_csv_and_input_hashes(tmp_path):
    ref = client.reference(PLATE, 137, 11)
    folder = tmp_path / "jobs" / ("a" * 32)
    folder.mkdir(parents=True)
    source, path = folder / "input_data", folder / "bounds.csv"
    source.write_bytes(PLATE.read_bytes())
    path.write_bytes((client.HEADERS["mesh_bounds"] + "\n4,0,2,3,1,3,3").encode())
    recipe = dict(id="mesh_bounds", origin="bundled", parameters={}, source={"sha256": "a"},
                  template_sha256="b", installed_profile={"file_version": "test"})
    artifact = dict(path=str(path), kind="csv", verification="verified", sha256=client.digest(path),
                    size_bytes=path.stat().st_size)
    job = dict(status="succeeded", operation="run_recipe", backend="lsprepost", job_id=folder.name,
               data=dict(recipe=recipe, language="scl", context="batch", counts={"nodes": 4}),
               artifacts=[artifact])
    inputs = (job, "mesh_bounds", {}, {"definition": recipe["source"], "template": {"sha256": "b"}},
              tmp_path, ref)
    assert client.verify(*inputs)["row"]["node_count"] == 4
    path.write_bytes(path.read_bytes().replace(b"4,", b"3,"))
    with pytest.raises(ValueError, match="hash"):
        client.verify(*inputs)
    source.write_bytes(b"*KEYWORD\n*END\n")
    with pytest.raises(ValueError, match="Staged"):
        client.verify(*inputs)
