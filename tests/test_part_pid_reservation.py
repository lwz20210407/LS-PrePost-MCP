"""The same PID reservation applies when a part is created after a CNRB."""

import pytest

from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.domain.model import FieldError, KeywordDeck, materials
from tests.test_load_atomicity import state
from tests.test_load_pid_boundary import BODY, CNRB, files, model, reject

PART = dict(op="add_part", title="Reserved PID check", secid=1, mid=1)


def test_creating_a_part_after_a_body_uses_the_next_available_pid(tmp_path):
    path, service = model(tmp_path)
    before = files(path)
    args = dict(model=str(path), entities=[CNRB, PART, dict(CNRB, target={"nodes": [5, 6]})])
    for result in (service.create_entities(**args), CompactTools(service).lspp_run_operation(
            "create_entities", args, "direct")):
        assert result["status"] == "succeeded", result.get("error")
        assert [item["pid"] for item in result["data"]["summaries"]] == [2, 3, 4]
        assert files(path) == before
    reject(service, path, [CNRB, dict(PART, pid="2")], "2")


def test_part_allocation_respects_child_bodies_without_fabricating_parts(tmp_path):
    path, service = model(tmp_path, child=BODY + "7,0,1\n")
    deck = KeywordDeck.load(path)
    before = state(deck)
    with pytest.raises(FieldError):
        materials.add_part(deck, title="conflict", secid=1, mid=1, pid=7)
    assert state(deck) == before
    reject(service, path, [dict(PART, pid=7)], "7")
    added = materials.add_part(deck, title="available", secid=1, mid=1)
    assert added["pid"] == 8
    refs = deck.references()
    assert refs.defined["part"] == {1, 8} and refs.reserved_pids() == {1, 7, 8}
    assert not refs.duplicates()


@pytest.mark.parametrize("pid", [None, 10**10])
def test_part_allocation_refuses_field_overflow_without_writing(tmp_path, pid):
    path, service = model(tmp_path, child=BODY + "9999999999,0,1\n")
    deck = KeywordDeck.load(path)
    before = state(deck)
    with pytest.raises(FieldError, match="PID"):
        materials.add_part(deck, title="overflow", secid=1, mid=1, pid=pid)
    assert state(deck) == before
    reject(service, path, [dict(PART, pid=pid)], "PID")
