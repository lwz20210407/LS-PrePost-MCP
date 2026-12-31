"""P03/P04/P08 identity-bearing edits must target the requested entity exactly."""
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.service import Service

pytest.importorskip("ansys.dyna.core")


@pytest.fixture
def model(tmp_path):
    path = tmp_path / "plate.k"
    rows = ["*KEYWORD", "*PART", "first", "1,1,1", "*PART", "second", "2,1,1",
            "*SECTION_SHELL", "1,2", "0.1,0.1,0.1,0.1", "*MAT_ELASTIC", "1,1,1,0.25",
            "*MAT_ELASTIC", "2,1,3,0.25", "*NODE", "1,0,0,0", "2,1,0,0", "3,1,1,0",
            "4,0,1,0", "*ELEMENT_SHELL", "11,1,1,2,3,4", "*SET_PART_LIST", "50", "1", "*END"]
    path.write_bytes(("\n".join(rows) + "\n").encode())
    return path, Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,)))


def _refused(model, method, edit):
    path, service = model
    raw = path.read_bytes()
    result = getattr(service, method)(str(path), [edit])
    assert result["status"] == "failed", (edit, result["data"].get("summaries"))
    assert result["error"] and result["data"]["failed_edit"] == 0
    assert not result["artifacts"] and "main" not in result["data"]
    assert not (service.settings.workspace / "jobs" / result["job_id"] / "deck").exists()
    assert path.read_bytes() == raw


@pytest.mark.parametrize("edit", [
    dict(op="set_part", pid=True, mid=2),
    dict(op="set_part", pid=1.5, mid=2),
    dict(op="set_part", pid=1, mid=2.9),
    dict(op="set_part", pid=1, secid=True),
    dict(op="add_part", title="plate", pid=3.9, secid=1, mid=1),
    dict(op="add_part", title="plate", secid=1, mid=1.1),
    dict(op="add_part", title="plate", secid=1, mid=1, hgid=0.5),
    dict(op="add_material", units="mm-ms-kg", mid=3.2, recipe="elastic", params=dict(ro=1, e=1, pr=.25)),
    dict(op="add_section", units="mm-ms-kg", secid=3.2, recipe="solid", params=dict(elform=1)),
    dict(op="add_hourglass", units="mm-ms-kg", hgid=True, params=dict(ihq=1)),
    dict(op="add_eos", units="mm-ms-kg", eosid=1.8, recipe="gruneisen", params=dict(c=1, s1=1, gamao=1)),
])
def test_property_ids_cannot_redirect_edits(model, edit):
    _refused(model, "edit_keywords", edit)


@pytest.mark.parametrize("edit", [
    dict(op="create_set", kind="part", ids=[1.9]),
    dict(op="create_set", kind="part", ids=[True]),
    dict(op="create_set", kind="part", ids=[1], sid="50"),  # existing integer SID
    dict(op="create_set", kind="part", ids=[1], sid=0),
    dict(op="create_set", kind="node", ids="12"),
    dict(op="create_set", kind="shell", ids=[11.5]),
    dict(op="create_set", kind="segment", ids=[[1, 2.75, 3, 4]]),
    dict(op="create_set", kind="segment", ids=["1234"]),
    dict(op="create_set", kind="node", select=dict(parts=[True])),
])
def test_create_set_does_not_coerce_ambiguous_identities(model, edit):
    _refused(model, "create_entities", edit)


@pytest.mark.parametrize("members", [[True], [2.8], "12"])
def test_replacing_list_members_rejects_non_identities(model, members):
    _refused(model, "edit_keywords", dict(op="set_members", keyword="*SET_PART_LIST",
                                          match=dict(sid=50), members=members))


@pytest.mark.parametrize("edit", [
    dict(op="transform_nodes", ids=[1.8], translate=[3, 0, 0]),
    dict(op="transform_nodes", ids=[True], translate=[3, 0, 0]),
    dict(op="transform_nodes", ids="12", translate=[3, 0, 0]),
    dict(op="transform_nodes", select=dict(parts=[True]), translate=[3, 0, 0]),
    dict(op="delete_elements", keyword="*ELEMENT_SHELL", ids=[11.9]),
    dict(op="reverse_elements", keyword="*ELEMENT_SHELL", ids=[11.1]),
    dict(op="copy_elements", keyword="*ELEMENT_SHELL", ids=[11], part_id=True),
    dict(op="renumber", kind="node", mapping={"1": 8.8}),
    dict(op="renumber", kind="node", mapping={"1": 8, "01": 9}),
    dict(op="renumber", kind="node", first=True, last=2, start=8),
    dict(op="renumber", kind="node", first=1.5, last=2, start=8),
    dict(op="renumber", kind="node", first=1, last=2, start=8.1),
])
def test_mesh_edits_cannot_select_a_neighboring_id(model, edit):
    _refused(model, "mesh_ops", edit)


def test_integral_values_and_json_int_string_keys_still_work(model):
    path, service = model
    raw = path.read_bytes()
    edits = [
        dict(op="set_part", pid="1", mid=2.0),
        dict(op="create_set", kind="part", ids=["1", 2.0], sid="51"),
        dict(op="create_set", kind="node", ids=["1", 2.0], sid="1"),
        dict(op="transform_nodes", ids=["1", 2.0], translate=[5, 0, 0]),
        dict(op="renumber", kind="node", mapping={"1": 8.0}),
    ]
    result = service.edit_keywords(str(path), edits)
    assert result["status"] == "succeeded", result.get("error")
    deck = KeywordDeck.load(Path(result["data"]["main"]))
    assert deck.get(deck.blocks("*PART")[0], "mid", row=1).value == 2
    assert deck.members(deck.blocks("*SET_PART_LIST")[-1]) == [1, 2]
    assert deck.members(deck.blocks("*SET_NODE_LIST")[0]) == [8, 2]
    nodes = deck.blocks("*NODE")[0]
    assert [deck.get(nodes, "x", row=i).value for i in (8, 2, 3, 4)] == [5, 6, 1, 0]
    assert deck.references(True).dangling_count == 0
    assert path.read_bytes() == raw


def test_late_invalid_id_aborts_the_whole_batch(model):
    path, service = model
    raw = path.read_bytes()
    result = service.edit_keywords(str(path), [dict(op="set_part", pid=2, mid=2),
                                                dict(op="transform_nodes", ids=[1.9], translate=[5, 0, 0])])
    assert result["status"] == "failed" and result["data"]["failed_edit"] == 1
    assert result["data"]["applied_before_failure"] == 1
    assert not result["artifacts"] and path.read_bytes() == raw
