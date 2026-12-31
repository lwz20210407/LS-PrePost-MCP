"""Public P04 / P05 checks for face direction, units, dependencies and saved keyword fields."""
import asyncio
from pathlib import Path

import numpy as np
import pytest

from examples.workflows.engineering_request import call, connect
from ls_prepost_mcp.domain.model import KeywordDeck
from tests.test_load_identity_inputs import source_model
from tests.test_selector_segment import TOP, operation
from tests.test_set_review_width_and_direction import write_mesh
from tests.test_transform_roundtrip import plate_model
from tools import verify_p05_boundary_roundtrip as boundary

BAD_CARDS = {
    "segment-curve": ("*LOAD_SEGMENT_SET\n1,0,1", "lcid"),
    "segment-set": ("*LOAD_SEGMENT_SET\n0,1,1", "ssid"),
    "node-curve": ("*LOAD_NODE_SET\n1,3,-999,1", "lcid"),
    "body-curve": ("*LOAD_BODY_Z\n-5,1", "lcid"),
    "reflecting": ("*BOUNDARY_NON_REFLECTING\n0", "ssid"),
    "initial-zero": ("*INITIAL_VELOCITY_GENERATION\n88,0,0,1,0,0", "styp"),
    "initial-nine": ("*INITIAL_VELOCITY_GENERATION\n88,9,0,1,0,0", "styp"),
    "prescribed": ("*BOUNDARY_PRESCRIBED_MOTION_SET\n1,1,1,0,1", "lcid"),
    "missing-value": ("*DEFINE_CURVE\n2\n0,0\n1,&MISSING", "points"),
    "single-point": ("*DEFINE_CURVE\n2\n0,0", "points"),
}
GRAVITY = dict(op="add_boundary", kind="gravity", direction="z", curve=dict(lcid=1), units="mm-ms-kg")
NEGATIVE = dict(segments=[[0, -1, -2, -3]])
BAD_CREATIONS = {
    "mixed-units": [GRAVITY, dict(GRAVITY, units="in-s-lbf", direction="x")],
    "omitted-units": [{k: v for k, v in GRAVITY.items() if k != "units"}],
    "dof-number": [dict(op="add_boundary", kind="nodal_load", target=dict(node_set=1), curve=dict(lcid=1),
                        units="mm-ms-kg", dof=3)],
    "negative-pressure": [dict(op="add_boundary", kind="pressure", target=NEGATIVE, curve=dict(lcid=1), units="mm-ms-kg")],
    "negative-non-reflecting": [dict(op="add_boundary", kind="non_reflecting", target=NEGATIVE, units="mm-ms-kg")],
    "missing-segment-set": [dict(op="add_boundary", kind="non_reflecting", target=dict(segment_set=98), units="mm-ms-kg")],
    "direction-number": [dict(GRAVITY, direction=3)],
    "missing-curve": [dict(GRAVITY, curve=dict(lcid=99))],
    "descending": [dict(GRAVITY, curve=dict(points=[[1, 1], [0, 0]]))],
    "duplicate-time": [dict(GRAVITY, curve=dict(points=[[0, 1], [0, 2]]))],
}


def refused(reply):
    assert reply["status"] == "failed" and reply["error"]["message"]
    assert not reply["artifacts"] and "main" not in reply["data"]


async def check_sets(root, request):
    mesh = write_mesh(root / "mesh.k", cubes=25)
    before = mesh.read_bytes()
    faces = [list(range(i * 8 + 5, i * 8 + 9)) for i in range(25)]
    seed = 726
    report = {}
    for name, domain in [
        ("explicit", dict(ids=faces)),
        ("box", dict(select=dict(box=[0, 0, .99, 60, 1, 1.01]))),
        ("plane", dict(selector=operation(TOP)["selector"])),
    ]:
        item = dict(op="create_set", kind="segment", sid=99, direction=[0, 0, -1], angle=1, **domain)
        made = await request(name, mesh, entities=[item])
        assert made["status"] == "succeeded"
        saved = KeywordDeck.load(made["data"]["main"])
        block, = saved.blocks("*SET_SEGMENT")
        rows = list(saved.layout(block).rows)
        assert len(rows) == 25 and saved.get(block, "sid").value == 99
        members = [[saved.get(block, f"n{k}", row=row).value for k in range(1, 5)] for row in rows]
        assert sorted(sorted(ids) for ids in members) == faces
        samples = np.random.default_rng(seed).choice(len(members), size=20, replace=False).tolist()
        for i in samples:
            points = np.array([[0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]])[(np.array(members[i]) - 1) % 4]
            assert np.cross(points[1] - points[0], points[2] - points[0]).tolist() == [0, 0, -1]
        report[name] = dict(members=members, indices=samples)
    for name, update in [
        ("zero-direction", dict(direction=[0, 0, 0])),
        ("wrong-angle", dict(direction=[1, 0, 0])),
        ("same-corner", dict(ids=[[5, 5, 7, 8]])),
    ]:
        item = dict(op="create_set", kind="segment", sid=99, ids=faces, direction=[0, 0, -1], angle=1)
        refused(await request(name, mesh, entities=[{**item, **update}]))
    assert mesh.read_bytes() == before
    large = write_mesh(root / "long.k", long=True, cubes=2)
    part = dict(op="create_set", kind="part", sid=83, ids=[2, 1])
    result = await request("long-sets", large, entities=[part, dict(part, kind="solid", sid=84)])
    assert result["status"] == "succeeded"
    saved = KeywordDeck.load(result["data"]["main"])
    for name, set_id in [("*SET_PART_LIST", 83), ("*SET_SOLID", 84)]:
        block, = saved.blocks(name)
        assert saved.members(block) == [2, 1]
        assert block.text().splitlines()[1:] == [f"{set_id:20}", f"{2:20}{1:20}"]
    transformed = plate_model(root / "transformed", repeat=False)
    refused(await request("offset", transformed, entities=[dict(part, ids=[1])]))
    return report


async def check_boundaries(root, request):
    fixture = boundary.fixture()
    model = boundary.build_source(root / "nine", fixture)
    reply = await request("nine-boundaries", model, entities=fixture["operations"])
    assert reply["status"] == "succeeded"
    file = Path(reply["data"]["main"])
    assert boundary.compare(file, fixture) == []
    checked = await request("nine-check", file)
    assert checked["data"]["complete"] and checked["data"]["ok"] and not checked["data"]["errors"]
    assert checked["data"]["references"]["dangling"] == 0
    source = source_model(root / "loads")
    for name, edits in BAD_CREATIONS.items():
        refused(await request(name, source, entities=edits))
    card = dict(op="insert", card=dict(keyword="*LOAD_SEGMENT_SET", fields=dict(ssid=1, lcid=1, sf=3.)))
    refused(await request("raw-unit", source, edits=[card]))
    result = await request("raw-declared", source, edits=[dict(card, units="mm-ms-kg")])
    assert result["status"] == "succeeded"
    deck = KeywordDeck.load(result["data"]["main"])
    load, = deck.blocks("*LOAD_SEGMENT_SET")
    assert [deck.get(load, key).value for key in ("ssid", "lcid", "sf")] == [1, 1, 3.]
    for name, (card, field) in BAD_CARDS.items():
        bad = root / (name + ".k")
        bad.write_bytes(source.read_bytes().replace(b"*END\n", card.encode() + b"\n*END\n"))
        result = await request(name, bad)
        assert not result["data"]["complete"]
        issues = result["data"]["references"]["load_issues"]
        assert field in {item["field"] for item in issues["sample"]}
    return boundary.snapshot(file)


async def scenario(tmp_path, profile, record=None):
    async with connect(tmp_path, profile) as session:
        async def request(name, path, **args):
            initial = path.read_bytes()
            op = "create_entities" if "entities" in args else ("edit_keywords" if "edits" in args else "check_model")
            params = dict(model=str(path), **args)
            result = await call(session, profile, op, **params)
            assert path.read_bytes() == initial
            if result["status"] == "failed" and result.get("job_id"):
                assert not (tmp_path / "jobs" / result["job_id"] / "deck").exists()
            if record:
                record(name, op, params, result)
            return result

        sets = await check_sets(tmp_path, request)
        loads = await check_boundaries(tmp_path, request)
    assert not list(tmp_path.rglob("engine-result.json"))
    return sets, loads


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_requested_normals_and_load_dependencies_through_stdio(tmp_path, profile):
    asyncio.run(scenario(tmp_path, profile))
