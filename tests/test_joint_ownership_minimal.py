"""A missing optional reader must leave unsupported joint ownership explicitly unchecked."""

import pytest

from ls_prepost_mcp.domain.model import KeywordDeck, joint_checks, schema
from ls_prepost_mcp.domain.model.operations import check_deck

CNRB = "*CONSTRAINED_NODAL_RIGID_BODY"


def mechanism(tmp_path, monkeypatch, rows, *, name=CNRB, missing="ansys.dyna.core"):
    original = schema._pydyna_class

    def unavailable(keyword):
        if keyword.startswith((CNRB, "*CONSTRAINED_JOINT")):
            raise schema.Unsupported("missing optional layout") from ModuleNotFoundError(name=missing)
        return original(keyword)

    monkeypatch.setattr(schema, "_pydyna_class", unavailable)
    source = tmp_path / "pair.k"
    source.write_text(
        "*KEYWORD\n*NODE\n1,0,0,0\n2,0,0,0\n*SET_NODE_LIST\n10\n1\n*SET_NODE_LIST\n11\n2\n"
        f"{name}\n{rows}\n*CONSTRAINED_JOINT_SPHERICAL\n1,2\n*END\n", encoding="ascii"
    )
    return source


@pytest.mark.parametrize("rows", [
    "101,0,10\n102,,11",
    f"{101:>10}{0:>10}{10:>10}\n$ next owner\n{102:>10}{0:>10}{11:>10}",
    f"101,0,10\n{CNRB}\n102,0,11",
])
def test_three_column_nodal_bodies_are_readable_without_authorizing_writes(tmp_path, monkeypatch, rows):
    source = mechanism(tmp_path, monkeypatch, rows)
    before = source.read_bytes()
    result = check_deck(str(source), include_mesh=False)
    item, = result["joints"]["summary"]
    assert item["body_a"] == ("cnrb", 101) and item["body_b"] == ("cnrb", 102)
    assert result["ok"] and not result["complete"] and not result["mesh_checked"]
    assert any("References not read:" in line and CNRB in line for line in result["unchecked"])
    deck = KeywordDeck.load(source)
    assert not joint_checks.rigid_bodies(deck).owner  # Ordinary editing retains the named-field requirement.
    deck.insert("*TITLE\nChanged\n")
    report = joint_checks.check_joints(deck)
    assert not report["joints"] and report["unverified"]
    assert source.read_bytes() == before


@pytest.mark.parametrize("rows,options", [
    ("101,0,10\n102,0,11", {"name": CNRB + "_TITLE"}),
    ("101,0,10\n102,0,11", {"name": CNRB + "+"}),
    ("101,0,10\n102,0,11", {"name": CNRB + "%"}),
    ("101,0,10\n102,0,11", {"missing": "unrelated_package"}),
    ("101,0,10\n102,0,11\n101,0,11", {}),
    (f"101,0,10\n102,0,11\n{CNRB}\n102,0,10", {}),
    ("101,0,10\n102,0,11\n0,0,11", {}),
    ("101,0,10\n-1,0,11", {}),
    ("101,0,10\n10000000000,0,11", {}),
    ("101,0,10\n102,1,11", {}),
    ("101,0,10\n102,0,99", {}),
    ("101,0,10\n102,0,12\n*SET_NODE_LIST\n12\n0", {}),
    ("101,0,10\n102,0,12\n*SET_NODE_LIST\n12\n-2", {}),
    ("101,0,10\n102,0,11\n*PART\nCollision\n102,1,1", {}),
    ("101,0,10\n102,0,11,3", {}),
    ("101,0,10\n102.0,0,11", {}),
    ("101,0,10\n102,0,11\n", {}),
])
def test_ambiguous_ownership_keeps_a_reason_and_never_reports_a_partial_pair(tmp_path, monkeypatch, rows, options):
    source = mechanism(tmp_path, monkeypatch, rows, **options)
    before = source.read_bytes()
    report = joint_checks.check_joints(KeywordDeck.load(source))
    assert not report["joints"] and not report["errors"]
    assert report["unverified"] and all(item["reason"] for item in report["unverified"])
    assert any("cannot determine rigid-body ownership" in item["reason"] for item in report["unverified"])
    checked = check_deck(str(source), include_mesh=False)
    assert not checked["complete"] and not checked["joints"]["checked"]
    assert any("cannot determine rigid-body ownership" in row for row in checked["unchecked"])
    assert source.read_bytes() == before


def test_verified_missing_ownership_stays_an_error():
    _, _, finding = joint_checks._sides(joint_checks.RigidBodies(), [1], [2], {})
    level, defect = finding
    assert level == "errors" and defect["kind"] == "joint_node_not_on_rigid_body"
    assert defect["nodes"] == [1, 2] and "belong to no rigid" in defect["message"]
