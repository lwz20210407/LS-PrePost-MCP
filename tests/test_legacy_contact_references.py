"""The compatibility reference check cannot pass unsupported or dangling contact sides."""
import asyncio

import pytest

from examples.workflows.engineering_request import call, connect
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.test_contact_target_identities import MODEL_TEXT

pytest.importorskip("ansys.dyna.core")

PAIR = "AUTOMATIC_SURFACE_TO_SURFACE"
SINGLE = "AUTOMATIC_SINGLE_SURFACE"


def _deck(fields, family=PAIR, source=MODEL_TEXT):
    return source.replace("*END", f"*CONTACT_{family}\n{fields}\n.2,.1\n\n*END").encode("ascii")


def _check(work, raw):
    service = Service(Settings(work))
    path = work / "contact.k"
    path.write_bytes(raw)
    result = service.validate_model_references(str(path))
    assert result["status"] == "succeeded"
    assert not result["solver_validated"] and not list((work / "jobs").glob("*"))
    assert path.read_bytes() == raw
    assert all(result[key] == value for key, value in result["data"].items())
    return result["data"]


@pytest.mark.parametrize(("family", "fields", "target"), [
    (PAIR, "99,2,3,3", "part"),
    (PAIR, "1,99,3,2", "part_set"),
    (PAIR, "99,1,0,2", "segment_set"),
    (PAIR, "1,99,3,6", "part_set"),
    (SINGLE, "99,,3,", "part"),
    ("TIED_SURFACE_TO_SURFACE_OFFSET", "1,99,3,0", "segment_set"),
    ("ERODING_SURFACE_TO_SURFACE", "1,99,3,1", "shell_set"),
    ("AUTOMATIC_NODES_TO_SURFACE", "99,2,4,3", "node_set"),
])
def test_missing_surface_uses_actual_contact_target_type(tmp_path, family, fields, target):
    row = _check(tmp_path, _deck(fields, family))
    assert row["valid_within_scope"] is False
    assert row["contact_references"]["complete"] is True
    assert row["error_count"] == 1
    item, = row["errors"]
    assert item["kind"] == "missing_reference" and item["entity"] == "contact"
    assert item["target"] == target and item["ids"] == [99]
    assert item["keyword"] == "*CONTACT_" + family and item["line"] > 0


@pytest.mark.parametrize(("original", "bad", "target"), [
    ("*SET_PART_LIST\n1\n1,2", "*SET_PART_LIST\n1\n1,99", "part"),
    ("*SET_SEGMENT\n1\n1,2,3,3", "*SET_SEGMENT\n1\n1,2,3,99", "node"),
])
def test_a_declared_set_with_a_missing_member_still_fails(tmp_path, original, bad, target):
    row = _check(tmp_path, _deck("1,1,2,0", source=MODEL_TEXT.replace(original, bad)))
    assert not row["valid_within_scope"]
    assert any(item["target"] == target and item["ids"] == [99] for item in row["errors"])


@pytest.mark.parametrize("fields", ["0,1,0,3", "1,1,3,4", "1,1,3,10"])
def test_invalid_contact_field_is_an_error(tmp_path, fields):
    row = _check(tmp_path, _deck(fields))
    assert not row["valid_within_scope"] and row["error_count"]
    assert any(item["kind"] == "invalid_contact_surface" for item in row["errors"])


def test_unresolved_tree_branch_is_not_a_confirmed_defect_or_a_pass(tmp_path):
    row = _check(tmp_path, _deck("1,1,7,3"))
    assert not row["valid_within_scope"] and row["error_count"] == 0
    assert row["contact_references"]["complete"] is False
    assert "*CONTACT_" + PAIR in row["contact_references"]["unchecked_blocks"]
    assert any("contact" in note.lower() and "incomplete" in note.lower() for note in row["warnings"])


@pytest.mark.parametrize(("family", "fields"), [
    (PAIR, "1,1,0,2"), (PAIR, "1,1,2,3"), (PAIR, "2,1,3,0"),
    (PAIR, "1,2,,3"), (SINGLE, "0,,5,"), (SINGLE, "1,,3,"),
])
def test_distinct_sides_implicit_segment_and_all_remain_legal(tmp_path, family, fields):
    row = _check(tmp_path, _deck(fields, family))
    assert row["valid_within_scope"] and row["error_count"] == 0
    assert row["contact_references"]["complete"] and row["contact_references"]["contacts"] == 1


def test_standalone_model_without_contact_keeps_legacy_scope(tmp_path):
    row = _check(tmp_path, MODEL_TEXT.encode("ascii"))
    assert row["valid_within_scope"] and "contact_references" not in row


@pytest.mark.parametrize("members", ["1,99", "        99         1"])
def test_a_missing_node_in_the_slave_set_cannot_be_lost_or_double_counted(tmp_path, members):
    source = MODEL_TEXT.replace("*SET_NODE_LIST\n1\n1,2", "*SET_NODE_LIST\n1\n" + members)
    row = _check(tmp_path, _deck("1,2,4,3", "AUTOMATIC_NODES_TO_SURFACE", source))
    assert not row["valid_within_scope"]
    assert len([e for e in row["errors"] if e.get("target") == "node" and 99 in e["ids"]]) == 1


def test_unresolved_locations_beyond_the_graph_sample_never_pass(tmp_path, monkeypatch):
    from ls_prepost_mcp.domain.model import references

    monkeypatch.setattr(references, "MAX_SITES", 0)
    row = _check(tmp_path, _deck("1,99,3,2"))
    assert not row["valid_within_scope"]
    assert row["contact_references"]["sites_truncated"] and not row["contact_references"]["complete"]


def test_ambiguous_segment_set_is_a_duplicate_id(tmp_path):
    source = MODEL_TEXT.replace("*END", "*SET_SEGMENT\n1\n2,3,4,4\n*END")
    row = _check(tmp_path, _deck("1,2,0,3", source=source))
    assert not row["valid_within_scope"]
    assert any(e["kind"] == "duplicate_id" and e["entity"] == "segment_set" for e in row["errors"])


def test_parameter_free_nested_set_cannot_hide_a_missing_set_reference(tmp_path):
    source = MODEL_TEXT.replace("*END", "*SET_PART_ADD\n7\n99\n*END")
    row = _check(tmp_path, _deck("7,2,2,3", source=source))
    assert not row["valid_within_scope"]
    assert any(e.get("target") == "part_set" and e["ids"] == [99] for e in row["errors"])


async def _probe(work, profile):
    work.mkdir()
    async with connect(work, profile) as session:
        for label, fields, valid in (("invalid", "1,99,0,2", False), ("valid", "1,1,0,2", True)):
            model = work / (label + ".k")
            raw = _deck(fields)
            model.write_bytes(raw)
            result = await call(session, profile, "validate_model_references", model=str(model))
            current = await call(session, profile, "check_model", model=str(model))
            assert result["status"] == current["status"] == "succeeded"
            assert result["valid_within_scope"] is current["data"]["ok"] is valid
            assert result["data"]["valid_within_scope"] is valid
            assert result["data"]["contact_references"]["complete"] is True
            assert model.read_bytes() == raw and not list((work / "jobs").glob("*"))


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_stdio_reports_the_same_missing_contact_set(tmp_path, profile):
    asyncio.run(_probe(tmp_path / profile, profile))
