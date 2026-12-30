"""P12 translational motor direction node, LS-DYNA R17 Vol I, Figure 10-23."""
import numpy as np
import pytest

from ls_prepost_mcp.domain.model import KeywordDeck, joint_checks
from ls_prepost_mcp.domain.model.operations import check_deck


def motor(tmp_path, owner, *, n1="0", n3="40"):
    cards = [
        "*KEYWORD", "*NODE", f"209,0,{n1},0", "210,0,0,0", f"211,0,{n3},0", "212,1,0,0",
        "*SET_NODE_LIST", "10", "209,211" if owner == 1 else "209",
        "*SET_NODE_LIST", "20", "210,211" if owner == 2 else "210",
        "*SET_NODE_LIST", "30", "212,211" if owner == 3 else "212",
        "*CONSTRAINED_NODAL_RIGID_BODY", "101,0,10", "102,0,20", "103,0,30",
        "*DEFINE_CURVE", "1", "0,1", "1,1",
        "*CONSTRAINED_JOINT_TRANSLATIONAL_MOTOR_ID", f"{5:10}drive",
        f"{209:10}{210:10}{211:10}", f"{'':10}{1:10}{0:10}", "*END",
    ]
    model = tmp_path / "motor.k"
    model.write_bytes(("\n".join(cards) + "\n").encode("ascii"))
    return model


@pytest.mark.parametrize("owner", [1, 2])
def test_direction_node_can_belong_to_either_motor_body(tmp_path, owner):
    model = motor(tmp_path, owner)
    original = model.read_bytes()
    result = joint_checks.check_joints(KeywordDeck.load(model))
    assert not result["errors"] and not result["unverified"]
    joint, = result["joints"]
    assert joint["body_a"] == ("cnrb", 101) and joint["body_b"] == ("cnrb", 102)
    assert joint["nodes"] == {"n1": 209, "n2": 210, "n3": 211}
    assert model.read_bytes() == original


@pytest.mark.parametrize("owner, reason", [(None, "joint_node_not_on_rigid_body"), (3, "joint_side_split")])
def test_dangling_or_third_body_direction_is_not_a_checked_motor(tmp_path, owner, reason):
    model = motor(tmp_path, owner)
    original = model.read_bytes()
    report = check_deck(str(model), include_mesh=False)
    assert report["joints"]["checked"] == 0
    error, = (e for e in report["errors"] if e["kind"] == reason)
    finding, = error["sample"]
    assert finding["jid"] == 5 and 211 in finding["nodes"] and "211" in finding["message"]
    assert model.read_bytes() == original


def test_direction_is_measured_from_n2_not_n1(tmp_path):
    result = joint_checks.check_joints(KeywordDeck.load(motor(tmp_path, 2, n1="0.001", n3="0")))
    error, = result["errors"]
    assert error["kind"] == "joint_zero_axis" and "N2" in error["message"]
    assert not result["joints"]


def test_unknown_ownership_remains_unverified():
    bodies = joint_checks.RigidBodies(owner={209: {("part", 1)}, 210: {("part", 2)}},
                                      unverified=["unreadable extra nodes"])
    out = {key: [] for key in ("errors", "unverified", "warnings", "joints")}
    positions = {209: np.zeros(3), 210: np.zeros(3), 211: np.ones(3)}
    joint_checks._check_one("TRANSLATIONAL_MOTOR", {"jid": 5}, {1: 209, 2: 210, 3: 211},
                            bodies, positions, 10, out, {})
    assert not out["errors"] and not out["joints"]
    detail, = out["unverified"]
    assert 211 in detail["nodes"] and "unreadable" in detail["reason"]


@pytest.mark.parametrize("slot,other", [(1, 3), (2, 3), (3, 3), (3, 1)])
def test_distinct_owners_cannot_share_motor_nodes(tmp_path, slot, other):
    model = motor(tmp_path, 2)
    node = 208 + slot
    before = b"30\n212\n" if other == 3 else b"10\n209\n"
    assert model.read_bytes().count(before) == 1
    raw = model.read_bytes().replace(before, before[:-1] + f",{node}\n".encode())
    model.write_bytes(raw)
    result = joint_checks.check_joints(KeywordDeck.load(model))
    error, = result["errors"]
    assert error["kind"] == "joint_node_multiple_bodies" and error["nodes"] == [node]
    assert error["owners"][node] == sorted([("cnrb", 101 if slot == 1 else 102), ("cnrb", 100 + other)])
    assert not result["joints"] and not result["unverified"] and model.read_bytes() == raw


@pytest.mark.parametrize("merged", [False, True])
def test_repeated_and_merged_extra_nodes_have_one_effective_owner(tmp_path, merged):
    pytest.importorskip("ansys.dyna.core")
    from tests.test_keyword_engine_joints import _deck

    extra = """*NODE
209,0,0,0
210,0,0,0
211,0,40,0
*SET_NODE_LIST
10
209,211
*CONSTRAINED_EXTRA_NODES_SET
1,10
*CONSTRAINED_EXTRA_NODES_NODE
2,210
"""
    extra += "3,211\n*CONSTRAINED_RIGID_BODIES\n1,3\n" if merged else "1,211\n"
    extra += ("*DEFINE_CURVE\n1\n0,1\n1,1\n*CONSTRAINED_JOINT_TRANSLATIONAL_MOTOR\n"
              f"{209:10}{210:10}{211:10}\n{'':10}{1:10}{0:10}\n")
    deck = KeywordDeck.load(_deck(tmp_path, extra))
    assert joint_checks.rigid_bodies(deck, read_only=True).of(211) == {("part", 1)}
    result = joint_checks.check_joints(deck)
    assert not result["errors"] and not result["unverified"] and len(result["joints"]) == 1
