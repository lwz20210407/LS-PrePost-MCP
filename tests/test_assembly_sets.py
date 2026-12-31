"""Real set query/create/save services with a simulated native assembly observer."""
import asyncio
from hashlib import sha256
from pathlib import Path
from struct import pack

import pytest

from examples.workflows import assembly_sets as flow
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.test_transform_roundtrip import plate_model


def fixture(folder, solid=False):
    model = plate_model(folder, fixed=solid)
    corners = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
    if solid:
        corners += [(x, y, 1) for x, y, _ in corners]
        template = model.with_name("plate.k")
        lines = ["*NODE", *[f"{i},{x},{y},{z}" for i, (x, y, z) in enumerate(corners, 1)],
                 "*ELEMENT_SOLID", "".join(str(i).rjust(8) for i in [1, 1, *range(1, 9)]), "*PART",
                 "cell", "1,1,1", "*SECTION_SOLID", "1,1", "*MAT_ELASTIC", "1,1,100,0.3"]
        template.write_bytes(("\n".join(lines) + "\n").encode("ascii"))
    xyz = [[100 + i, x + 10., y - 2., z + 3.] for i, (x, y, z) in enumerate(corners, 1)]
    xyz += [[200 + i, float(-y), float(x), float(z)] for i, (x, y, z) in enumerate(corners, 1)]
    width = len(corners)
    first, second = list(range(101, 101 + width)), list(range(201, 201 + width))
    values = [2, 201, width, *first, 401, width, *second]
    populated = pack(f"!{len(values)}q", *values)
    empty = pack("!q", 0)
    connectivity = b"shell" + (empty if solid else populated) + b"solid" + (populated if solid else empty) + b"beam" + empty
    identity = dict(node_ids=sha256(pack(f"!{len(xyz)}q", *(row[0] for row in xyz))).hexdigest(),
                    coordinates=sha256(pack(f"!{3*len(xyz)}d", *(row[i] for i in (1, 2, 3) for row in xyz))).hexdigest(),
                    connectivity=sha256(connectivity).hexdigest(),
                    part_membership=sha256(pack("!6q", 301, 1, 201, 601, 1, 401)).hexdigest())
    return model, xyz, identity


def invoke(tmp_path, monkeypatch, kind="shell", selector=flow.DEFAULT, fault=None):
    pytest.importorskip("ansys.dyna.core")
    source, rows, digests = fixture(tmp_path / "source", kind == "solid")
    work = tmp_path / "scratch"
    work.mkdir()
    originals = {p.name: p.read_bytes() for p in source.parent.iterdir()}
    service = Service(Settings(work))
    calls = []

    def observe(action, parameters, model, raw_keyword_tree):
        assert action == "inspect_model" and parameters == {"verify_transformed_mesh": True}
        assert raw_keyword_tree == (len(calls) % 2 == 1)
        calls.append(model)
        state = digests.copy()
        if fault == "owner":
            state["part_membership"] = sha256(pack("!6q", 301, 1, 401, 601, 1, 201)).hexdigest()
        if fault in ("node_ids", "coordinates", "connectivity", "part_membership") and len(calls) >= 3:
            state[fault] = "a"*64
        return dict(status="succeeded", job_id=f"{len(calls):032x}",
                    data=dict(counts=dict(nodes=len(rows), elements=2), part_ids=[301, 601], mesh_digest=state,
                              input_open=dict(normalized=fault == "normalized", resolved_main=model)))

    async def actual(session, profile, operation, **params):
        if operation == "list_nodes":
            assert params["limit"] == len(rows)
            if fault == "unselected":
                rows[-1][1] += 1
            return dict(status="succeeded", job_id="d" * 32, data=dict(
                coordinate_configuration="reference", total=len(rows), columns=["node_id", "x", "y", "z"], rows=rows))
        assert operation in ("query_entities", "save_model", "create_entities")
        reply = getattr(service, operation)(**params)
        if operation == "query_entities" and fault == "omitted":
            reply["warnings"].append("Unexpected omitted connectivity")
        if operation == "query_entities" and params["selector"]["predicate"]["kind"] == "sets":
            if fault == "wrong":
                reply["data"]["entities"][0]["part_id"] = 601
            elif fault == "late":
                Path(calls[-1]).with_name("plate.k").write_bytes(b"changed during final query")
        if operation == "save_model" and len(calls) == 4 and fault == "include":
            Path(reply["data"]["main"]).with_name(flow.SET_FILE).write_bytes(b"*SET_SHELL_LIST\n902\n401\n")
        return reply

    monkeypatch.setattr(service, "_native", observe)
    monkeypatch.setattr(flow, "call", actual)
    try:
        result = asyncio.run(flow.select(None, "full", work, source, selector, 902, kind))
    finally:
        assert originals == {p.name: p.read_bytes() for p in source.parent.iterdir()}
    assert len(calls) == 4
    assert Path(result["main"]).with_name("plate.k").read_bytes() == originals["plate.k"]
    assert result["identity"] == digests and result["geometry_only"]
    assert [v["status"] for v in result["calls"]] == ["succeeded", "succeeded", "partial", "succeeded",
                                                        "succeeded", "partial"]
    return result


@pytest.mark.parametrize(("kind", "selector", "ids", "header", "members"), [
    ("shell", flow.DEFAULT, [201], "*SET_SHELL_LIST", [201]),
    ("part", dict(entity_type="part", predicate=dict(kind="ids", ids=[601])), [601], "*SET_PART_LIST", [601]),
    ("segment", dict(entity_type="shell", predicate=dict(kind="ids", ids=[401])), [401], "*SET_SEGMENT",
     [201, 202, 203, 204]),
    ("solid", dict(entity_type="solid", predicate=dict(kind="box", minimum=[10, -2, 3], maximum=[11, -1, 4])),
     [201], "*SET_SOLID", [201]),
])
def test_non_node_instances(tmp_path, monkeypatch, kind, selector, ids, header, members):
    result = invoke(tmp_path, monkeypatch, kind, selector)
    assert result["selected"] == ids
    assert Path(result["include"]).read_text().split() == [header, "902", *map(str, members)]


@pytest.mark.parametrize(("fault", "reason"), [
    ("unselected", "IDs or coordinates"), ("owner", "Part ownership"), ("wrong", "Unexpected element geometry"),
    ("include", "Assembly files changed"), ("late", "Assembly files changed"),
    ("omitted", "Only omitted material"), ("normalized", "identity differs"),
    *[(key, "Adding the set changed") for key in flow.GEOMETRY_KEYS],
])
def test_invalid_mapping_or_late_change(tmp_path, monkeypatch, fault, reason):
    with pytest.raises(ValueError, match=reason):
        invoke(tmp_path, monkeypatch, fault=fault)


def test_zero_repeated_unknown_and_mixed_corners(tmp_path):
    model, rows, identity = fixture(tmp_path / "assembly")
    child = model.with_name("plate.k")
    original = child.read_bytes()
    inventory = dict(counts=dict(nodes=8, elements=2), part_ids=[301, 601])
    nodes = {row[0]: row[1:] for row in rows}
    for bad in (b"1,1,1,2,3,0", b"1,1,1,2,3,3", b"1,1,1,2,3,4,5", b"1,1,1,2,3,4\n*ELEMENT_SOLID\n2,1,1,2,3,4,5,6,7,8"):
        child.write_bytes(original.replace(b"1,1,1,2,3,4", bad))
        with pytest.raises(ValueError):
            flow.candidates(model, {model.name: model.read_bytes(), child.name: child.read_bytes()})
    child.write_bytes(original)
    family, elements = flow.candidates(model, {model.name: model.read_bytes(), child.name: original})
    elements[401][1].reverse()
    with pytest.raises(ValueError, match="connectivity"):
        flow.verified_projection(family, elements, nodes, inventory, identity)
    elements[401][1][0] = 1234
    with pytest.raises(ValueError, match="absent"):
        flow.verified_projection(family, elements, nodes, inventory, identity)
