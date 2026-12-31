"""G03.4 applies one selector to identification, P04 membership and P08 coordinates."""

import asyncio

import pytest

from examples.workflows.engineering_request import call, connect
from ls_prepost_mcp.domain.model import KeywordDeck
from tests.test_entity_endpoint_owners import SOURCE


def coordinates(deck):
    return {nid: tuple(deck.get(block, axis, row=nid).value for axis in "xyz")
            for block in deck.blocks("*NODE") for nid in deck.layout(block).rows}


def candidates():
    beam = dict(kind="parts", ids=[7])
    discrete = dict(kind="parts", ids=[8])
    group = dict(kind="sets", set_type="part", ids=[99])
    yield beam, [11, 22]
    yield group, [11, 22, 33]
    yield dict(kind="boolean", operator="intersection", operands=[beam, discrete]), [22]
    yield dict(kind="boolean", operator="difference", operands=[group, dict(kind="parts", ids=[9])]), [11, 33]
    yield dict(kind="boolean", operator="union", operands=[beam, dict(kind="ids", ids=[44])]), [11, 22, 44]
    yield dict(kind="sets", set_type="beam", ids=[99]), [11, 22]
    yield dict(kind="sets", set_type="node", ids=[99]), [55]


def edits(path, selector):
    make = dict(op="create_set", sid=79, kind="node", selector=selector)
    move = dict(op="transform_nodes", translate=[0, 1, 0], selector=selector)
    return (("create_entities", dict(model=str(path), entities=[make])),
            ("mesh_ops", dict(model=str(path), operations=[move])))


async def exercise(root, profile):
    path = root / "owned.k"
    # 55 is both an orientation node and a discrete vector ID. The three SIDs intentionally coincide.
    raw = SOURCE.replace("*END", "*SET_BEAM_LIST\n99\n61\n*SET_NODE_LIST\n99\n55\n*END").encode()
    path.write_bytes(raw)
    before = coordinates(KeywordDeck.load(path))
    async with connect(root, profile) as client:
        for predicate, expected in candidates():
            selector = dict(entity_type="node", predicate=predicate)
            query = await call(client, profile, "query_entities", path=str(path), selector=selector)
            assert query["status"] == "succeeded"
            assert [row["entity_id"] for row in query["data"]["entities"]] == expected
            for method, arguments in edits(path, selector):
                result = await call(client, profile, method, **arguments)
                assert path.read_bytes() == raw
                assert result["status"] == "succeeded", result["error"]
                out = KeywordDeck.load(result["data"]["main"])
                if method == "create_entities":
                    groups = {out.get(b, "sid").value: out.members(b) for b in out.blocks("*SET_NODE_LIST")}
                    assert groups == {79: expected, 99: [55]}
                    assert coordinates(out) == before
                else:
                    assert coordinates(out) == {n: (x, y + (n in expected), z) for n, (x, y, z) in before.items()}
    assert not list(root.rglob("engine-result.json"))


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_same_selector_reaches_both_keyword_edit_routes(tmp_path, profile):
    pytest.importorskip("ansys.dyna.core")
    asyncio.run(exercise(tmp_path, profile))


@pytest.mark.parametrize("before,after", [
    ("71,8,22,33,55", "71,8,22,999,55"),
    ("71,8,22,33,55", "72,8,22,33,55"),
    ("61,7,11,22,55", "61,77,11,22,55"),
    ("61,7,11,22,55", "61,7,11,0,55"),
    ("*SECTION_DISCRETE\n38", "*SECTION_DISCRETE\n39"),
    ("*SECTION_BEAM\n37", "*SECTION_BEAM\n38"),
    ("*ELEMENT_BEAM", "*ELEMENT_BEAM_THICKNESS"),
])
def test_unverified_connectivity_cannot_reduce_an_edit_to_an_explicit_operand(tmp_path, before, after):
    pytest.importorskip("ansys.dyna.core")
    from ls_prepost_mcp.config import Settings
    from ls_prepost_mcp.service import Service

    path = tmp_path / "broken.k"
    raw = SOURCE.replace(before, after).encode()
    path.write_bytes(raw)
    service = Service(Settings(tmp_path))
    selector = dict(entity_type="node", predicate=dict(kind="boolean", operator="union", operands=[
        dict(kind="parts", ids=[7, 8]), dict(kind="ids", ids=[44])]))
    for method, arguments in edits(path, selector):
        result = getattr(service, method)(**arguments)
        assert path.read_bytes() == raw
        assert result["status"] == "failed" and result["error"]["message"]
        assert not result["artifacts"] and "main" not in result["data"]
