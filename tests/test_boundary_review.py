"""P05 independent review regressions for public boundary operations and raw decks."""
import asyncio
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import FieldError, KeywordDeck, loads
from ls_prepost_mcp.domain.model.operations import check_deck, edit_deck
from ls_prepost_mcp.service import Service
from tests.test_load_identity_inputs import source_model

pytest.importorskip("ansys.dyna.core")


def with_card(tmp_path, card):
    source = source_model(tmp_path / "src")
    source.write_bytes(source.read_bytes().replace(b"*END\n", card.encode() + b"\n*END\n"))
    return source


@pytest.mark.parametrize(("keyword", "fields", "field"), [
    ("*LOAD_SEGMENT_SET", "1,0,1", "lcid"),
    ("*LOAD_SEGMENT_SET", "0,1,1", "ssid"),
    ("*LOAD_NODE_SET", "1,3,-999,1", "lcid"),
    ("*LOAD_BODY_Z", "-5,1", "lcid"),
    ("*BOUNDARY_NON_REFLECTING", "0", "ssid"),
    ("*INITIAL_VELOCITY_GENERATION", "88,0,0,1,0,0", "styp"),
    ("*INITIAL_VELOCITY_GENERATION", "88,9,0,1,0,0", "styp"),
    ("*INITIAL_VELOCITY_GENERATION", "0,2,0,1,0,0", "id"),
    ("*BOUNDARY_PRESCRIBED_MOTION_SET", "1,1,1,0,1", "lcid"),
])
def test_required_reference_not_silently_ignored(tmp_path, keyword, fields, field):
    source = with_card(tmp_path, keyword + "\n" + fields)
    before = source.read_bytes()
    result = check_deck(str(source), include_mesh=False)
    assert not result["complete"], result
    record, = result["references"]["load_issues"]["sample"]
    assert record["keyword"] == keyword and record["field"] == field and record["line"] > 0
    assert source.read_bytes() == before


@pytest.mark.parametrize("data", ["", "0,1\n", "0,0\nNOT_A_NUMBER,&MISSING\n", "0,0\n1,&MISSING\n"])
def test_unreadable_curve_points_not_certified_or_reused(tmp_path, data):
    source = with_card(tmp_path, "*DEFINE_CURVE\n2\n" + data)
    check = check_deck(str(source))
    assert not check["complete"] and check["references"]["load_issues"]["sample"][0]["field"] == "points"
    deck = KeywordDeck.load(source)
    with pytest.raises(FieldError):
        loads.ensure_curve(deck, {"lcid": 2})
    assert not deck.changes


@pytest.mark.parametrize("fields", [
    dict(kind="non_reflecting", target={"segments": [[0, -1, -2, -3]]}),
    dict(kind="non_reflecting", target={"segments": [[1, 2, 2, 4]]}),
    dict(kind="pressure", target={"segments": [[1, 2, 3, 0]]}, curve={"lcid": 1}),
    dict(kind="gravity", direction=3, curve={"lcid": 1}),
    dict(kind="gravity", direction="z", curve={"lcid": 1}, sf=True),
    dict(kind="nodal_load", target={"node_set": 1}, dof=3, curve={"lcid": 1}),
    dict(kind="prescribed_motion", target={"node_set": 1}, dof="z", motion=1, curve={"lcid": 1}),
    dict(kind="prescribed_motion", target={"rigid_part": 1}, dof="z", motion="velocity", curve={"lcid": 1}),
    dict(kind="rigid_wall", point=[0, 0, 0], normal=[0, 0, 1, 2]),
    dict(kind="initial_velocity", target={"part": 1}, velocity=[True, 1., 2.]),
    dict(kind="gravity", direction="z", curve={"points": [[1., 0.], [0., 1.]]}),
    dict(kind="gravity", direction="z", curve={"points": [[1., 0.], [1., 1.]]}),
    dict(kind="gravity", direction="z", curve={"points": [[True, 0.], [2., 1.]]}),
    dict(kind="gravity", direction="z", curve={"points": None}),
])
def test_bad_boundary_input_rejected_without_artifacts(tmp_path, fields):
    source = source_model(tmp_path / "src")
    before = source.read_bytes()
    operation = dict(op="add_boundary", units="mm-ms-kg", **fields)
    reply = edit_deck(str(source), [operation], output_dir=str(tmp_path / "dest"))
    assert reply["status"] == "failed" and not reply["written"] and not (tmp_path / "dest").exists()
    service = Service(Settings(tmp_path / "work", allowed_roots=(source.parent,)))
    result = service.create_entities(str(source), [operation])
    assert result["status"] == "failed" and not result["artifacts"] and source.read_bytes() == before


def test_positive_and_missing_references_preserve_existing_semantics(tmp_path):
    source = with_card(tmp_path, "*LOAD_BODY_Z\n555,1\n*BOUNDARY_NON_REFLECTING\n1\n*LOAD_NODE_SET\n1,3,1")
    check = check_deck(str(source), include_mesh=False)
    assert check["complete"] and not check["ok"]
    assert check["references"]["dangling"] == 1 and "load_issues" not in check["references"]


def test_parameterized_curve_and_rigid_material_are_valid(tmp_path):
    source = source_model(tmp_path / "src", rigid=True)
    source.write_bytes(source.read_bytes().replace(b"*END\n", b"*PARAMETER\nRscale,1.0\n*DEFINE_CURVE\n2\n0,0\n1,&scale\n*END\n"))
    deck = KeywordDeck.load(source)
    assert deck.points(deck.blocks("*DEFINE_CURVE")[1]) == [(0., 0.), (1., 1.)]
    loads.add_prescribed_motion(deck, {"rigid_part": 1}, "Z", "velocity", {"lcid": 2})
    result = deck.references(False).summary()
    assert not result["dangling"] and "load_issues" not in result


def test_unsupported_title_option_stays_incomplete(tmp_path):
    path = with_card(tmp_path, "*LOAD_SEGMENT_SET_TITLE\npatch\n0,1,1")
    result = check_deck(str(path), include_mesh=False)
    assert not result["complete"] and result["references"]["unchecked_blocks"]["*LOAD_SEGMENT_SET_TITLE"]


@pytest.mark.parametrize("kind", ["gravity", "nodal_load"])
def test_created_curve_ids_and_references_roundtrip(tmp_path, kind):
    path = source_model(tmp_path / "src")
    load = dict(op="add_boundary", kind=kind, units="mm-ms-kg", curve={"points": [[0, 0], [1, 2]]})
    load.update(dict(direction="Y") if kind == "gravity" else dict(dof="Z", target={"node_set": 1}))
    reply = edit_deck(str(path), [load], output_dir=str(tmp_path / "out"))
    assert reply["status"] == "succeeded" and reply["written"], reply
    saved = reply["save"]["main"]
    deck = KeywordDeck.load(saved)
    assert deck.points(deck.blocks("*DEFINE_CURVE")[-1]) == [(0., 0.), (1., 2.)]
    keyword = "*LOAD_BODY_Y" if kind == "gravity" else "*LOAD_NODE_SET"
    assert deck.get(deck.blocks(keyword)[0], "lcid").value == 2
    result = check_deck(saved, include_mesh=False)
    assert result["complete"] and result["ok"]


def test_curve_id_overflow_prevents_mutation(tmp_path):
    source = with_card(tmp_path, "*DEFINE_CURVE\n9999999999\n0,0\n1,1")
    deck = KeywordDeck.load(source)
    with pytest.raises(FieldError, match="ten-digit"):
        loads.ensure_curve(deck, {"points": [[0, 0], [1, 1]]})
    assert not deck.changes and len(deck.blocks("*DEFINE_CURVE")) == 2


@pytest.mark.parametrize("edit", [
    {"op": "insert", "text": "*LOAD_SEGMENT_SET\n1,1,3\n"},
    {"op": "insert", "card": {"keyword": "*LOAD_SEGMENT_SET", "fields": {"ssid": 1, "lcid": 1, "sf": 3.}}},
])
def test_public_raw_load_requires_unit_label(tmp_path, edit):
    path = source_model(tmp_path / "src")
    before = path.read_bytes()
    service = Service(Settings(tmp_path / "work", allowed_roots=(path.parent,)))
    reject = service.edit_keywords(str(path), [edit])
    assert reject["status"] == "failed" and "units" in reject["error"]["message"]
    assert not reject["artifacts"] and path.read_bytes() == before
    accept = service.edit_keywords(str(path), [dict(edit, units="mm-ms-kg")])
    assert accept["status"] == "succeeded", accept


def test_mixed_boundary_unit_labels_rejected_atomically(tmp_path):
    path = source_model(tmp_path / "src")
    before = path.read_bytes()
    first = dict(op="add_boundary", kind="gravity", direction="z", units="mm-ms-kg", curve={"lcid": 1})
    other = dict(first, direction="x", units="in-s-lbf")
    result = edit_deck(str(path), [first, other], output_dir=str(tmp_path / "out"))
    assert result["status"] == "failed" and "units" in result["error"]
    assert path.read_bytes() == before and not (tmp_path / "out").exists()


@pytest.mark.parametrize("fields", [
    dict(kind="gravity", direction="z", curve={"lcid": 1}, file="input.k"),
    dict(kind="gravity", direction="z"),
    dict(kind=["gravity"], direction="z", curve={"lcid": 1}),
    dict(kind="pressure", target={"exterior": {"misspelled": [1]}}, curve={"lcid": 1}),
    dict(kind="spc", dofs="xyz", target={"node_set": 1}),
])
def test_unknown_or_missing_boundary_fields_are_reported(tmp_path, fields):
    path = source_model(tmp_path / "src")
    before = path.read_bytes()
    operation = dict(op="add_boundary", units="mm-ms-kg", **fields)
    reply = edit_deck(str(path), [operation], output_dir=str(tmp_path / "dest"))
    assert reply["status"] == "failed" and not reply["written"]
    assert path.read_bytes() == before and not (tmp_path / "dest").exists()


@pytest.mark.parametrize("dofs", ["ALL", "rx", ["X", "Y", "Z"]])
def test_spc_string_and_list_are_unambiguous(tmp_path, dofs):
    path = source_model(tmp_path / "src")
    deck = KeywordDeck.load(path)
    loads.add_spc(deck, {"node_set": 1}, dofs)
    block, = deck.blocks("*BOUNDARY_SPC_SET")
    enabled = {d for d in loads.DOFS if deck.get(block, "dof" + d).value}
    expected = set(loads.DOFS) if dofs == "ALL" else {"rx"} if dofs == "rx" else {"x", "y", "z"}
    assert enabled == expected


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_all_nine_kinds_and_invalid_references_over_stdio(tmp_path, profile):
    pytest.importorskip("mcp")
    from examples.workflows.engineering_request import call, connect
    from tools import verify_p05_boundary_roundtrip as fixture

    async def run():
        spec = fixture.fixture()
        source = fixture.build_source(tmp_path / "input", spec)
        before = source.read_bytes()
        assert len(spec["operations"]) == len(spec["expected"]["boundaries"]) == 9
        invalid = with_card(tmp_path, "*LOAD_BODY_Z\n-5,1")
        async with connect(tmp_path, profile) as client:
            created = await call(client, profile, "create_entities", model=str(source), entities=spec["operations"])
            assert created["status"] == "succeeded", created.get("error")
            saved = Path(created["data"]["main"])
            assert saved != source and fixture.compare(saved, spec) == []
            check = await call(client, profile, "check_model", model=str(saved))
            assert check["status"] == "succeeded" and not check["data"]["errors"]
            assert "load_issues" not in check["data"]["references"]
            check = await call(client, profile, "check_model", model=str(invalid))
            assert not check["data"]["complete"]
            assert check["data"]["references"]["load_issues"]["sample"][0]["field"] == "lcid"
            bad = dict(op="add_boundary", kind="gravity", direction=3, curve={"lcid": 1}, units="SI")
            rejected = await call(client, profile, "create_entities", model=str(source), entities=[bad])
            assert rejected["status"] == "failed" and not rejected["artifacts"]
        assert source.read_bytes() == before and not list(tmp_path.rglob("engine-result.json"))

    asyncio.run(run())


def test_invalid_fields_retain_individual_diagnostics_without_overcounting_blocks(tmp_path):
    source = with_card(tmp_path, "*LOAD_SEGMENT_SET\n0,-1,1")
    check = check_deck(str(source), include_mesh=False)
    refs = check["references"]
    assert not check["complete"] and refs["unchecked_blocks"]["*LOAD_SEGMENT_SET"] == 1
    assert refs["load_issues"]["count"] == 2 and {r["field"] for r in refs["load_issues"]["sample"]} == {"ssid", "lcid"}


def test_load_referencing_invalid_stored_segment_is_rejected(tmp_path):
    path = source_model(tmp_path / "src")
    before = path.read_bytes().replace(b"         1         2         3         4\n", b"0,-1,-2,-3\n")
    path.write_bytes(before)
    operation = dict(op="add_boundary", kind="non_reflecting", units="mm-ms-kg", target={"segment_set": 1})
    reply = edit_deck(str(path), [operation], output_dir=str(tmp_path / "out"))
    assert reply["status"] == "failed" and not reply["written"] and "positive" in reply["error"]
    assert not (tmp_path / "out").exists() and path.read_bytes() == before


def test_long_format_cnrb_and_load_curve_keep_exact_ids(tmp_path):
    from tests.test_set_review_width_and_direction import write_mesh

    source = write_mesh(tmp_path / "long.k", long=True)
    actions = [
        dict(op="add_boundary", kind="cnrb", units="SI", target={"nodes": [1, 2, 3]}, pid=903),
        dict(op="add_boundary", kind="gravity", units="SI", direction="z", curve={"points": [[0, 0], [1, 2]]}),
    ]
    result = edit_deck(str(source), actions, output_dir=str(tmp_path / "dest"))
    assert result["status"] == "succeeded", result
    saved = KeywordDeck.load(result["save"]["main"])
    cnrb, = saved.blocks("*CONSTRAINED_NODAL_RIGID_BODY")
    assert saved.get(cnrb, "nsid", row=903).value == 1
    assert cnrb.text().splitlines()[1] == f"{903:20}{0:20}{1:20}"
    assert saved.get(saved.blocks("*LOAD_BODY_Z")[0], "lcid").value == 1
    assert saved.points(saved.blocks("*DEFINE_CURVE")[0]) == [(0., 0.), (1., 2.)]
