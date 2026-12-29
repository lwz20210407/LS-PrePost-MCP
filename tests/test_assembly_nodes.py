"""Exercise the real Include writer, selector and set editor with simulated DataCenter inputs."""
import asyncio
from hashlib import sha256
from pathlib import Path
from struct import pack

import pytest

from examples.workflows import assembly_nodes as flow
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.test_transform_roundtrip import plate_model

pytest.importorskip("ansys.dyna.core")

ROWS = [[101, 10., -2., 3.], [102, 11., -2., 3.], [103, 11., -1., 3.], [104, 10., -1., 3.],
        [201, 0., 0., 0.], [202, 6.123233995736766e-17, 1., 0.], [203, -1., 1., 0.], [204, -1., 0., 0.]]
ROTATED = dict(entity_type="node", predicate=dict(kind="ids", ids=[204, 202]))


def invoke(tmp_path, monkeypatch, *, selector=flow.DEFAULT_BOX, sid=901, fault=None):
    source = plate_model(tmp_path / "input")
    if fault == "existing":
        shared = source.with_name("plate.k")
        shared.write_bytes(shared.read_bytes() + b"*SET_NODE_LIST\n1\n1,2\n")
    before = {p.name: p.read_bytes() for p in source.parent.iterdir()}
    work = tmp_path / "work"
    work.mkdir()
    service = Service(Settings(work))
    calls = []
    digests = dict(node_ids=sha256(pack("!8q", *(r[0] for r in ROWS))).hexdigest(),
                   coordinates=sha256(pack("!24d", *(r[k] for k in (1, 2, 3) for r in ROWS))).hexdigest(),
                   connectivity="a" * 64, part_membership="b" * 64)

    def observe(action, parameters, model, raw_keyword_tree):
        assert action == "inspect_model" and parameters == {"verify_transformed_mesh": True}
        assert raw_keyword_tree == (len(calls) % 2 == 1)
        calls.append(model)
        values = digests.copy()
        if fault in digests and len(calls) >= 3:
            values[fault] = "c" * 64
        return dict(status="succeeded", job_id=f"{len(calls):032x}",
                    data=dict(counts=dict(nodes=8, elements=2), part_ids=[301, 601], mesh_digest=values,
                              input_open=dict(normalized=fault == "normalized", resolved_main=model)))

    async def actual(session, profile, operation, **params):
        if operation == "list_nodes":
            assert params["limit"] == 8
            rows = [row[:] for row in ROWS]
            if fault == "shift":
                rows[0][1] += 0.01
            if fault == "duplicate":
                rows[4][0] = 101
            if fault == "swap":
                rows[4][0], rows[0][0] = rows[0][0], rows[4][0]
            if fault == "missing":
                rows.pop()
            if fault == "nonfinite":
                rows[4][2] = float("nan")
            return dict(status="succeeded", job_id="d" * 32, data=dict(
                coordinate_configuration="reference", total=8, columns=["node_id", "x", "y", "z"], rows=rows))
        assert operation in {"query_entities", "save_model", "create_entities"}
        reply = getattr(service, operation)(**params)
        if operation == "query_entities" and params["selector"]["predicate"]["kind"] == "sets" and fault == "wrong":
            reply["data"]["entities"][0]["entity_id"] = 201
        if operation == "save_model" and len(calls) == 4 and fault == "file":
            Path(reply["data"]["main"]).with_name(flow.SET_FILE).write_bytes(b"*SET_NODE_LIST\n901\n201\n")
        if operation == "query_entities" and params["selector"]["predicate"]["kind"] == "sets" and fault == "late":
            Path(calls[-1]).with_name("plate.k").write_bytes(b"changed during final set query")
        return reply

    monkeypatch.setattr(service, "_native", observe)
    monkeypatch.setattr(flow, "call", actual)
    try:
        reply = asyncio.run(flow.select(None, "full", work, source, selector, sid))
    finally:
        assert before == {p.name: p.read_bytes() for p in source.parent.iterdir()}
        assert not (work / "selection.json").exists()
    assert Path(reply["main"]).with_name("plate.k").read_bytes() == before["plate.k"]
    assert len(calls) == 4
    return reply


@pytest.mark.parametrize(("selector", "ids"), [(flow.DEFAULT_BOX, [101, 102, 103, 104]), (ROTATED, [202, 204])])
def test_instance_aware_set_roundtrip(tmp_path, monkeypatch, selector, ids):
    result = invoke(tmp_path, monkeypatch, selector=selector)
    assert result["selected"] == ids
    assert result["coordinates"] == [row[1:] for row in ROWS if row[0] in ids]
    payload = Path(result["include"]).read_bytes()
    assert sha256(payload).hexdigest() == result["set_sha256"]
    assert payload.decode().split() == ["*SET_NODE_LIST", "901", *map(str, ids)]
    assert Path(result["main"]).read_bytes().count(b"*INCLUDE_TRANSFORM") == 2
    assert [c["operation"] for c in result["calls"]] == [
        "save_model", "list_nodes", "query_entities", "create_entities", "save_model", "query_entities"]


@pytest.mark.parametrize(("fault", "message"), [
    ("existing", "Existing set"), ("duplicate", "duplicate native node"), ("missing", "Incomplete native"),
    ("nonfinite", "Invalid or duplicate"), ("shift", "Native node IDs"), ("swap", "Native node IDs"),
    ("normalized", "exact saved main file"), ("late", "changed during verification"),
    ("wrong", "Selected IDs"), ("file", "Reopened assembly"),
    *((name, "Adding the set changed") for name in flow.GEOMETRY_KEYS),
])
def test_wrong_identity_partial_registry_or_wrong_readback_fails(tmp_path, monkeypatch, fault, message):
    with pytest.raises(ValueError, match=message):
        invoke(tmp_path, monkeypatch, fault=fault)


@pytest.mark.parametrize(("selector", "sid", "message"), [
    (dict(entity_type="node", predicate=dict(kind="ids", ids=[1])), 901, "instantiated node"),
    (dict(entity_type="node", predicate=dict(kind="parts", ids=[301])), 901, "reference node IDs"),
    (flow.DEFAULT_BOX, True, "positive short-format"),
])
def test_template_and_unsupported_requests_are_not_translated(tmp_path, monkeypatch, selector, sid, message):
    with pytest.raises(ValueError, match=message):
        invoke(tmp_path, monkeypatch, selector=selector, sid=sid)
