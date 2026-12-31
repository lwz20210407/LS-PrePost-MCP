"""P03 requests must never silently discard identifiers or overwrite an explicit field."""
import asyncio
from pathlib import Path

import pytest

from examples.workflows.engineering_request import call, connect
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.service import Service

UNITS = "kg-mm-ms"
STEEL = dict(ro=7.85e-6, e=210., pr=.3)
ELASTIC = dict(op="add_material", recipe="elastic", units=UNITS, params=STEEL)
SHELL = dict(op="add_section", recipe="shell", units=UNITS)


@pytest.fixture
def model(tmp_path):
    path = tmp_path / "model.k"
    path.write_bytes(b"*KEYWORD\n*PART\nblock\n1,1,1\n*SECTION_SOLID\n1,1\n"
                     b"*MAT_ELASTIC\n1,1,1,0.3\n*MAT_ELASTIC\n2,1,2,0.3\n*END\n")
    return path


def refused(result, path, original, field, index):
    assert result["status"] == "failed" and result["data"]["failed_edit"] == index
    assert result["data"]["applied_before_failure"] == 0
    assert field in result["error"]["message"]
    assert not result["artifacts"] and "main" not in result["data"]
    assert not (path.parent / "jobs" / result["job_id"] / "deck").exists()
    assert path.read_bytes() == original


@pytest.mark.parametrize("op,field", [
    (dict(ELASTIC, material_id=476), "material_id"),
    (dict(op="add_section", units=UNITS, recipe="solid", params=dict(elform=1), sid=22), "sid"),
    (dict(op="add_eos", units=UNITS, recipe="gruneisen", params=dict(c=4., s1=1., gamao=1.), eos_id=7), "eos_id"),
    (dict(op="add_hourglass", units=UNITS, params=dict(ihq=6), hg_id=4), "hg_id"),
    (dict(op="add_part", title="plate", secid=1, mid=2, eos_id=777), "eos_id"),
    (dict(op="set_part", pid=1, mid=2, sec_id=999), "sec_id"),
    (dict(op="set_part", pid=1, mid=2, title="ignored"), "title"),
    (dict(op="set_part", pid=1, mid=2, units=UNITS), "units"),
    (dict(op="set_part", pid=1, mid=2, alias="fixture"), "alias"),
    (dict(ELASTIC, params=dict(STEEL, RO=9.)), "ro"),
    (dict(ELASTIC, params=dict(STEEL, unknown=None)), "unknown"),
    (dict(ELASTIC, params=list(STEEL.items())), "params"),
    (dict(SHELL, params=dict(elform=16, thickness=1., T3=2.)), "thickness"),
])
def test_bad_property_fields_abort_the_whole_batch(model, op, field):
    original = model.read_bytes()
    service = Service(Settings(model.parent))
    result = service.edit_keywords(str(model), [dict(op="set_part", pid=1, mid=2), op])
    refused(result, model, original, field, 1)


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_both_mcp_entries_reject_misspelled_part_links_and_accept_documented_fields(model, profile):
    pytest.importorskip("ansys.dyna.core")
    original = model.read_bytes()

    async def probe():
        async with connect(model.parent, profile) as session:
            for method, key in [("edit_keywords", "edits"), ("create_entities", "entities")]:
                for item, field in [
                    (dict(op="set_part", pid=1, mid=2, sec_id=999), "sec_id"),
                    (dict(op="add_part", pid=6, title="plate", secid=1, mid=2, eos_id=777), "eos_id"),
                ]:
                    result = await call(session, profile, method, model=str(model), **{key: [item]})
                    refused(result, model, original, field, 0)
            edits = [dict(ELASTIC, mid=476, params=dict(RO=7.85e-6, E=210., PR=.3)),
                     dict(SHELL, secid=12, params=dict(ELFORM=16, THICKNESS=.5)),
                     dict(op="set_part", pid=1, mid=476, secid=12)]
            result = await call(session, profile, "edit_keywords", model=str(model), edits=edits)
            assert result["status"] == "succeeded", result.get("error")
            saved = KeywordDeck.load(Path(result["data"]["main"]))
            part = saved.blocks("*PART")[0]
            assert saved.get(part, "mid", row=1).value == 476
            assert saved.get(part, "secid", row=1).value == 12
            shell, = saved.blocks("*SECTION_SHELL")
            assert [saved.get(shell, f"t{i}").value for i in range(1, 5)] == [.5] * 4
            assert model.read_bytes() == original

    asyncio.run(probe())


@pytest.mark.parametrize("invalid", [[], {}, True, 1, None, "  "])
def test_non_string_or_blank_operations_are_rejected_before_dispatch(model, invalid):
    from ls_prepost_mcp.model_recipes import invalid_property_edit

    error = invalid_property_edit([{"op": invalid}])
    assert error["status"] == "failed" and error["failed_edit"] == 0
    before = model.read_bytes()
    service = Service(Settings(model.parent))
    for method in (service.create_entities, service.edit_keywords, service.mesh_ops):
        with pytest.raises(ValueError, match="op"):
            method(str(model), [{"op": invalid}])
    assert model.read_bytes() == before
    assert not list(model.parent.rglob("job.json"))


def test_valid_mixed_edits_include_alias_title_and_operations_without_recipe(model):
    pytest.importorskip("ansys.dyna.core")
    before = model.read_bytes()
    service = Service(Settings(model.parent))
    edits = [
        dict(op="add_material", units=UNITS, recipe="rigid", mid=47,
             params=dict(STEEL, ALIAS="frame"), title="Rigid support"),
        dict(op="add_hourglass", units=UNITS, hgid=8, params=dict(IHQ=6, QM=.1)),
        dict(op="add_part", pid=6, mid=47, secid=1, title="support", hgid=8),
        dict(op="set_part", pid=1, secid=1, mid=2, hgid=8, eosid=0, tmid=0),
    ]
    result = service.edit_keywords(str(model), edits)
    assert result["status"] == "succeeded", result.get("error")
    deck = KeywordDeck.load(Path(result["data"]["main"]))
    material, = deck.blocks("*MAT_RIGID_TITLE")
    assert "Rigid support" in material.text() and deck.get(material, "alias").value == "frame"
    hourglass, = deck.blocks("*HOURGLASS")
    assert deck.get(hourglass, "hgid").value == 8 and deck.get(hourglass, "ihq").value == 6
    first, added = deck.blocks("*PART")
    assert deck.get(first, "mid", row=1).value == 2
    assert deck.get(first, "hgid", row=1).value == 8
    assert "support" in added.text() and deck.get(added, "mid", row=6).value == 47
    assert [s["units"] for s in result["data"]["summaries"][:2]] == [UNITS, UNITS]
    assert model.read_bytes() == before
