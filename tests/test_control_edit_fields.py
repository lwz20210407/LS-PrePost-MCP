"""Control recipes must reject ignored fields before saving a keyword deck."""
import asyncio
from pathlib import Path

import pytest

from examples.workflows.engineering_request import call, connect
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.model_recipes import invalid_property_edit
from ls_prepost_mcp.service import Service

BASE = b"*KEYWORD\n*PART\nblock\n1,1,1\n*SECTION_SOLID\n1,1\n*MAT_ELASTIC\n1,1,1,0.3\n*END\n"
TERM = dict(op="set_control", recipe="termination", params=dict(endtim=1.0))
ASCII = dict(op="set_control", recipe="ascii")
VALID = dict(names=["glstat", "MATSUM"], dt=0.1)
IGNORED = [
    (dict(TERM, endtim=12.5), "endtim"),
    (dict(TERM, params=dict(endtim=1.0, ENDTIM=12.5)), "endtim"),
    (dict(ASCII, params=dict(VALID, binari=1)), "binari"),
]


@pytest.fixture
def model(tmp_path):
    path = tmp_path / "base.k"
    path.write_bytes(BASE)
    return path


def refused(result, model, field, index):
    assert result["status"] == "failed" and result["data"]["failed_edit"] == index
    assert field in result["error"]["message"].lower()
    assert result["data"]["applied_before_failure"] == 0
    assert not result["artifacts"] and "main" not in result["data"]
    assert not (model.parent / "jobs" / result["job_id"] / "deck").exists()
    assert model.read_bytes() == BASE


@pytest.mark.parametrize("bad,field", IGNORED + [
    (dict(TERM, params=[["endtim", 2.0]]), "params"),
    (dict(TERM, recipe=[]), "recipe"),
    (dict(TERM, units=" "), "unit"),
    (dict(ASCII, params=dict(VALID, names=None)), "names"),
    (dict(ASCII, params=dict(VALID, names=["GLSTAT", "glstat"])), "duplicate"),
    (dict(ASCII, params=dict(VALID, binary=1.9)), "binary"),
    (dict(ASCII, params=dict(VALID, binary=True)), "binary"),
    (dict(ASCII, params=dict(VALID, dt=False)), "dt"),
    (dict(ASCII, params=dict(VALID, dt={})), "dt"),
])
def test_control_does_not_publish_part_of_a_failed_batch(model, bad, field):
    pytest.importorskip("ansys.dyna.core")
    result = Service(Settings(model.parent)).edit_keywords(str(model), [TERM, bad])
    refused(result, model, field, 1)


@pytest.mark.parametrize("recipe,params", [
    ("termination", {"endtim": 1, "ENDTIM": 2}),
    ("termination", {42: 1}),
    ("ascii", dict(VALID, binari=2)),
    ("ascii", dict(VALID, names=["glstat", "GLSTAT"])),
    ("ascii", dict(VALID, dt=None)),
])
def test_invalid_parameters_are_rejected_before_dispatch(recipe, params):
    error = invalid_property_edit([TERM, dict(op="set_control", recipe=recipe, params=params)])
    assert error["failed_edit"] == 1 and error["applied_before_failure"] == 0
    assert not error["written"] and error["status"] == "failed"


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_stdio_rejects_ignored_fields_and_roundtrips_valid_mixed_case(model, profile):
    pytest.importorskip("ansys.dyna.core")

    async def probe():
        async with connect(model.parent, profile) as session:
            for item, field in IGNORED:
                result = await call(session, profile, "edit_keywords", model=str(model), edits=[item])
                refused(result, model, field, 0)
            result = await call(session, profile, "edit_keywords", model=str(model), edits=[
                dict(TERM, params=dict(ENDTIM=12.5)),
                dict(ASCII, units="mm-t-s", params=dict(Names=["GLSTAT", "matsum"], DT=0.125, BINARY=3)),
            ])
            assert result["status"] == "succeeded", result.get("error")
            deck = KeywordDeck.load(Path(result["data"]["main"]))
            term, = deck.blocks("*CONTROL_TERMINATION")
            assert deck.get(term, "endtim").value == 12.5
            for keyword in ("*DATABASE_GLSTAT", "*DATABASE_MATSUM"):
                block, = deck.blocks(keyword)
                assert deck.get(block, "dt").value == 0.125
                assert deck.get(block, "binary").value == 3
            assert model.read_bytes() == BASE

    asyncio.run(probe())
