"""Both contact sides must be resolved before allocating either dependent set."""
import asyncio
from pathlib import Path

import pytest

from examples.workflows.engineering_request import call, connect
from examples.workflows.fixture_roundtrip import fixture
from ls_prepost_mcp.domain.model import KeywordDeck, contacts
from ls_prepost_mcp.domain.model.fields import FieldError

KEY = "automatic_surface_to_surface"
ABSENT = [
    ("", dict(part_set=1)), ("*SET_PART_LIST\n4\n990\n", dict(part_set=4)),
    ("*SET_PART_LIST\n4\n", dict(part_set=4)),
    ("*SET_SEGMENT\n5\n1,2,3,999\n", dict(segment_set=5)),
    ("*SET_SEGMENT\n5\n", dict(segment_set=5)),
    ("*SET_SHELL_LIST\n6\n990\n", dict(shell_set=6)),
    ("*SET_PART_LIST\n4\n1\n*SET_PART_LIST\n4\n2\n", dict(part_set=4)),
    ("*SET_PART_ADD\n4\n5\n*SET_PART_ADD\n5\n4\n", dict(part_set=4)),
    ("*SET_PART_ADD\n4\n5\n*SET_PART_LIST\n5\n990\n", dict(part_set=4)),
    ("*SET_PART_ADD\n4\n5\n", dict(part_set=4)),
]
COUNTERPART = dict(parts=[2])


def original(extra):
    return fixture().replace(b"*END\n", extra.encode("ascii") + b"*END\n")


@pytest.mark.parametrize("source,side", ABSENT)
@pytest.mark.parametrize("reverse", [True, False])
def test_existing_contact_side_must_resolve_without_pending_allocations(tmp_path, source, side, reverse):
    pytest.importorskip("ansys.dyna.core")
    path = tmp_path / "source.k"
    path.write_bytes(original(source))
    deck = KeywordDeck.load(path)
    a, b = (side, COUNTERPART) if reverse else (COUNTERPART, side)
    with pytest.raises(FieldError):
        contacts.add_contact(deck, KEY, a, b, params={"fs": .15})
    assert not deck.changes and not deck.blocks("*CONTACT_*")
    assert path.read_bytes() == original(source)


@pytest.mark.parametrize("source,side,expected", [
    ("*SET_PART_ADD\n4\n5\n*SET_PART_LIST\n5\n1\n", dict(part_set=4), [4, 2]),
    ("*SET_PART_LIST_COLLECT\n4\n1\n*SET_PART_LIST_COLLECT\n4\n2\n", dict(part_set=4), [4, 2]),
    ("*SET_PART_LIST_GENERATE\n4\n1,2\n", dict(part_set=4), [4, 2]),
    ("*SET_SEGMENT\n5\n1,2,3,0\n", dict(segment_set=5), [5, 0]),
    ("*SET_SEGMENT\n5\n1,2,3,3\n", dict(segment_set=5), [5, 0]),
    ("*SET_SEGMENT_ADD\n5\n6\n*SET_SEGMENT\n6\n1,2,3,4\n", dict(segment_set=5), [5, 0]),
    ("*ELEMENT_SHELL\n2000,2,1,2,3,4\n*SET_SHELL_LIST\n6\n2000\n", dict(shell_set=6), [6, 1]),
])
def test_existing_sets_keep_kind_number_and_side(tmp_path, source, side, expected):
    pytest.importorskip("ansys.dyna.core")
    path = tmp_path / "source.k"
    path.write_bytes(original(source))
    deck = KeywordDeck.load(path)
    outcome = contacts.add_contact(deck, KEY, COUNTERPART, side, params={"fs": .15})
    assert outcome["sides"]["b"] == expected
    assert outcome["created_sets"] == [dict(kind="part_set", side="A", id=outcome["sides"]["a"][0])]
    assert path.read_bytes() == original(source)


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_mcp_does_not_create_a_dangling_or_accidentally_self_bound_contact(tmp_path, profile):
    pytest.importorskip("ansys.dyna.core")

    async def run():
        async with connect(tmp_path, profile) as session:
            row, = await call(session, profile, "find_recipe", query="contact:" + KEY, include_candidates=True)
            for i, (extra, b) in enumerate(ABSENT[:4]):
                path = tmp_path / f"case-{i}.k"
                path.write_bytes(original(extra))
                edit = dict(a=COUNTERPART, b=b, params={"fs": .15})
                for op, args in (
                    ("run_recipe", dict(recipe=row["reference"], parameters=dict(**edit, units="mm"))),
                    ("create_entities", dict(entities=[dict(op="add_contact", recipe=KEY, **edit)])),
                ):
                    result = await call(session, profile, op, model=str(path), **args)
                    assert result["status"] == "failed" and result["error"]
                    job = tmp_path / "jobs" / result["job_id"]
                    assert "main" not in result["data"] and not list(job.rglob("*.k"))
                    assert path.read_bytes() == original(extra)
            args = dict(a=dict(parts=[2]), b=dict(parts=[1]), params={"fs": .15}, units="mm")
            clean = tmp_path / "clean.k"
            clean.write_bytes(fixture())
            result = await call(session, profile, "run_recipe", recipe=row["reference"],
                                model=str(clean), parameters=args)
            assert result["status"] == "succeeded"
            deck = KeywordDeck.load(Path(result["data"]["main"]))
            block, = deck.blocks("*CONTACT_*")
            members = {deck.get(s, "sid").value: deck.members(s) for s in deck.blocks("*SET_PART*")}
            assert [members[deck.get(block, field).value] for field in ("surfa", "surfb")] == [[2], [1]]
            assert clean.read_bytes() == fixture()

    asyncio.run(run())
