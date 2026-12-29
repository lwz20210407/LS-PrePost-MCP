"""Validate the opt-in native order guard without invoking an external executable."""
import asyncio
import json
from pathlib import Path

import pytest

from examples.workflows import native_node_order as flow

SOURCE = Path(__file__).resolve().parents[1] / "examples/native/node_order.k"
NODES = [11, 37, 89, 121, 200, 260]
FIRST = [121, 37, 11, 89]


def capture():
    return dict(registry=NODES[:], mapping=[[uid, i, uid] for i, uid in enumerate(NODES)],
                sets=[[501, [6, 1, 4, 5, 2, 3]], [303, [1, 2, 3, 4]]])


def contract():
    return dict(nodes=NODES, sid=303, witness_sid=501, witness=[260, 11, 121, 200, 37, 89],
                members=FIRST, storage="ADD", operands=[101, 202])


def test_order_is_checked_against_the_source_card_kind():
    pytest.importorskip("ansys.dyna.core")
    assert flow.definition(SOURCE, 303, 501) == contract()
    assert flow.definition(SOURCE, 304, 501) == dict(contract(), sid=304, members=sorted(FIRST), operands=[202, 101])
    assert flow.definition(SOURCE, 305, 501) == dict(contract(), sid=305, storage="LIST", operands=FIRST)
    with pytest.raises(ValueError, match="first occurrence"):
        flow.definition(SOURCE, 303, 501, sorted(FIRST))
    with pytest.raises(ValueError, match="witness"):
        flow.definition(SOURCE, 303, 304)
    with pytest.raises(ValueError, match="witness"):
        flow.definition(SOURCE, 303, 101)
    with pytest.raises(ValueError, match="distinct"):
        flow.definition(SOURCE, 303, 303)


@pytest.mark.parametrize("failure", ["inverse", "roundtrip", "registry", "order", "duplicate", "wrong_sid",
                                     "partial", "unknown", "boolean", "wrong_member"])
def test_a_mismatch_is_never_read_as_a_valid_order(failure):
    raw = capture()
    assert flow.read_order(raw, contract()) == sorted(FIRST)
    if failure == "inverse":
        raw["mapping"][5][1] = 4
    if failure == "roundtrip":
        raw["mapping"][2][2] = 37
    if failure == "registry":
        raw["registry"].pop()
    if failure == "order":
        raw["sets"][0][1].reverse()
    if failure == "duplicate":
        raw["sets"][1][1][-1] = 2
    if failure == "wrong_sid":
        raw["sets"][1][0] = 304
    if failure == "partial":
        raw["sets"].pop()
    if failure == "unknown":
        raw["sets"][1][1][-1] = 7
    if failure == "boolean":
        raw["sets"][1][1][0] = True
    if failure == "wrong_member":
        raw["sets"][1][1][-1] = 6
    with pytest.raises(ValueError):
        flow.read_order(raw, contract())


def test_unsatisfied_order_is_retained_as_a_rejection_before_save(tmp_path, monkeypatch):
    original = SOURCE.read_bytes()

    async def observe(*args):
        return dict(members=flow.read_order(capture(), contract()), input_sha256=flow.digest(SOURCE))

    async def forbidden(*args, **kwargs):
        pytest.fail("Must not issue save_model when the first observation already differs")

    monkeypatch.setattr(flow, "observe", observe)
    monkeypatch.setattr(flow, "call", forbidden)
    with pytest.raises(flow.OrderMismatch, match="ADD 303"):
        asyncio.run(flow.verify(None, "full", None, SOURCE, tmp_path, contract(), {}))
    row = json.loads((tmp_path / "rejected.json").read_bytes())
    assert row["phase"] == "before_save" and row["definition"] == contract()
    assert row["before_save"]["members"] == sorted(FIRST) and "save" not in row
    assert not (tmp_path / "summary.json").exists() and SOURCE.read_bytes() == original


@pytest.mark.parametrize("profile", ("full", "compact"))
def test_prepare_reader_does_not_launch_native_processes(tmp_path, profile):
    work = tmp_path / profile
    work.mkdir()

    async def stage():
        async with flow.connect(work, profile) as session:
            return await flow.prepare(session, profile, contract())

    job = asyncio.run(stage())
    assert job["counts"] == dict(nodes=6, elements=0) and not list(work.rglob("commands.cfile"))


@pytest.mark.parametrize("profile", ("full", "compact"))
def test_domain_rejection_survives_real_mcp_session_shutdown(tmp_path, monkeypatch, profile):
    work = tmp_path / profile
    work.mkdir()

    async def observed(*args):
        return dict(members=sorted(FIRST), input_sha256=flow.digest(SOURCE))

    monkeypatch.setattr(flow, "observe", observed)
    with pytest.raises(flow.OrderMismatch, match="ADD 303"):
        asyncio.run(flow.checked_session(work, profile, None, None, SOURCE, tmp_path, contract()))
    assert json.loads((tmp_path / "rejected.json").read_bytes())["phase"] == "before_save"
    assert not (tmp_path / "summary.json").exists() and not list(work.rglob("commands.cfile"))
