"""P05 must reserve CNRB PIDs across includes without creating fictitious mesh parts."""

import pytest

from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import FieldError, KeywordDeck, loads
from ls_prepost_mcp.domain.model.operations import edit_deck
from ls_prepost_mcp.service import Service
from tests.test_load_atomicity import state
from tests.test_load_identity_inputs import source_model

BODY = "*CONSTRAINED_NODAL_RIGID_BODY\n"
SPC = dict(op="add_boundary", kind="spc", units="mm-ms-kg", target={"nodes": [1, 2]}, dofs="all")
CNRB = dict(op="add_boundary", kind="cnrb", units="mm-ms-kg", target={"nodes": [3, 4]})


def model(tmp_path, main="", child=""):
    path = source_model(tmp_path / "source")
    if child:
        (path.parent / "child.k").write_text(child, encoding="ascii")
        main += "*INCLUDE\nchild.k\n"
    path.write_text(path.read_text(encoding="ascii").replace("*END", main + "*END"), encoding="ascii")
    return path, Service(Settings(tmp_path / "work", allowed_roots=(path.parent,)))


def files(path):
    return {p.name: p.read_bytes() for p in path.parent.iterdir()}


def reject(service, path, operations, expected):
    before = files(path)
    args = dict(model=str(path), entities=operations)
    for reply in (service.create_entities(**args), CompactTools(service).lspp_run_operation(
            "create_entities", args, "direct")):
        assert reply["status"] == "failed" and not reply["artifacts"]
        assert expected in reply["error"]["message"], reply["error"]
        assert files(path) == before


@pytest.mark.parametrize("pid", [0, -1, "0", -2.0, 10**10, 1, 4, 7])
def test_reserved_or_unrepresentable_pids_rejected_before_adding_node_set(tmp_path, pid):
    path, service = model(tmp_path, child="*PART_CONTACT\nIncluded\n4,1,1\n" + BODY + "7,0,1\n")
    deck = KeywordDeck.load(path)
    before = state(deck)
    with pytest.raises(FieldError, match="PID|Part ID"):
        loads.add_nodal_rigid_body(deck, CNRB["target"], pid)
    assert state(deck) == before
    reject(service, path, [dict(CNRB, pid=pid)], "ID")


def test_repeat_creation_reserves_include_and_prior_bodies_without_masking_a_missing_part(tmp_path):
    path, service = model(tmp_path, child=BODY + "3,0,1\n7,0,1\n")
    deck = KeywordDeck.load(path)
    first = loads.add_nodal_rigid_body(deck, CNRB["target"])
    second = loads.add_nodal_rigid_body(deck, {"nodes": [5, 6]})
    assert [first["pid"], second["pid"]] == [8, 9]
    before = state(deck)
    with pytest.raises(FieldError):
        loads.add_nodal_rigid_body(deck, {"nodes": [7, 8]}, 8)
    assert state(deck) == before
    report = deck.references()
    assert not report.duplicates() and report.defined["part"] == {1}
    deck.insert("*SET_PART_LIST\n12\n7\n")
    assert ("part", 7) in deck.references().dangling_counts
    reject(service, path, [dict(CNRB, pid=8), dict(CNRB, pid=8)], "ID")


@pytest.mark.parametrize("main,child,pid", [
    (BODY + "1,0,1\n", "", 1),
    (BODY + "2,0,1\n2,0,1\n", "", 2),
    (BODY + "3,0,1\n", BODY + "3,0,1\n", 3),
    (BODY + "4,0,1\n", "*PART\nChild\n4,1,1\n", 4),
])
def test_duplicate_pids_keep_both_sites_in_checker(tmp_path, main, child, pid):
    path, service = model(tmp_path, main, child)
    before = files(path)
    item, = KeywordDeck.load(path).references(False).duplicates()
    assert item["id"] == pid and len(item["sites"]) == 2
    assert len({(s["file"], s["line"]) for s in item["sites"]}) == 2
    for reply in (service.check_model(str(path)), CompactTools(service).lspp_run_operation(
            "check_model", {"model": str(path)}, "direct")):
        assert reply["status"] == "succeeded" and reply["data"]["ok"] is False
        assert {check["name"]: check["status"] for check in reply["checks"]}["defect:duplicate_ids"] == "failed"
    assert files(path) == before


@pytest.mark.parametrize("cid", ["-1", -2.0, 2, 10**10])
def test_spc_rejects_negative_or_unresolved_cid_without_a_partial_set(tmp_path, cid):
    path, service = model(tmp_path)
    deck = KeywordDeck.load(path)
    before = state(deck)
    with pytest.raises(FieldError):
        loads.add_spc(deck, SPC["target"], "all", cid)
    assert state(deck) == before
    reject(service, path, [dict(SPC, cid=cid)], "CID")


@pytest.mark.parametrize("dofs", [[1], [True], ["x", None]])
def test_non_string_dofs_are_field_errors(tmp_path, dofs):
    path, service = model(tmp_path)
    deck = KeywordDeck.load(path)
    before = state(deck)
    with pytest.raises(FieldError, match="dofs"):
        loads.add_spc(deck, SPC["target"], dofs)
    assert state(deck) == before
    reject(service, path, [dict(SPC, dofs=dofs)], "dofs")


@pytest.mark.parametrize("units", ["  ", "\t\n", "mm-ms-kg\n*END", "mm\x00s", True, 1, ["mm"], {"value": "s"}])
def test_invalid_units_discard_prior_operations(tmp_path, units):
    path, service = model(tmp_path)
    batch = [CNRB, dict(SPC, units=units)]
    output = tmp_path / "output"
    result = edit_deck(str(path), batch, output_dir=str(output))
    assert result["status"] == "failed" and not result["written"] and not output.exists()
    reject(service, path, batch, "units")


def test_global_and_included_local_coordinate_systems_and_declarations_work(tmp_path):
    path, service = model(tmp_path, child="*DEFINE_COORDINATE_SYSTEM\n4,0,0,0,1,0,0\n0,1,0\n")
    reply = service.create_entities(str(path), [dict(SPC, cid="0"), dict(SPC, cid=4, target={"nodes": [3, 4]})])
    assert reply["status"] == "succeeded", reply.get("error")
    assert [s["units"] for s in reply["data"]["summaries"]] == [SPC["units"]] * 2
