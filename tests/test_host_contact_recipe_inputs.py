"""A contact recipe must preserve the user's actual numbers and explicit parameters."""
import asyncio
from pathlib import Path

import pytest

from examples.workflows.engineering_request import call, connect
from examples.workflows.fixture_roundtrip import fixture
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.service import Service

RECIPE = "contact:automatic_surface_to_surface"
ARGS = dict(a=dict(part=2), b=dict(part=1), params=dict(fs=.2), units="mm-ms-kg")
INVALID = [
    dict(params=dict(fs=.12345678901234568)), dict(params=dict(fs=1.234567e-40)),
    dict(params=dict(fs=.1, fd=.12345678901234568)), dict(params=dict(fs=.2, dc=1.234567e-40)),
    dict(params=dict(fs=10000000000000001)), dict(params=dict(fs=.2, fd=None)),
    dict(params=dict(fs=.2, dc=None)), dict(cid=None), dict(title=None),
]


@pytest.mark.parametrize("override", INVALID)
def test_non_exact_and_null_contact_values_are_refused_before_writing(tmp_path, monkeypatch, override):
    service = Service(Settings(tmp_path))
    row, = service.find_recipe(RECIPE, include_candidates=True)
    monkeypatch.setattr(service, "create_entities", lambda *args: pytest.fail("Unexpected edit"))
    with pytest.raises(ValueError):
        service.run_recipe(row["reference"], {**ARGS, **override}, model="model.k")


@pytest.mark.parametrize("profile", ("full", "compact"))
def test_explicit_fields_and_direction_survive_the_pinned_entry(tmp_path, profile):
    pytest.importorskip("ansys.dyna.core")
    path = tmp_path / "original.k"
    path.write_bytes(fixture())

    async def run():
        async with connect(tmp_path, profile) as session:
            row, = await call(session, profile, "find_recipe", query=RECIPE, include_candidates=True)
            schema = row["parameters"]
            assert schema["properties"]["cid"]["type"] == "integer"
            assert schema["$defs"]["Friction"]["properties"]["fd"]["type"] == "number"
            assert "slave" in schema["properties"]["a"]["description"].lower()
            assert "master" in schema["properties"]["b"]["description"].lower()
            request = dict(recipe=row["reference"], model=str(path))
            for override in INVALID:
                with pytest.raises(ValueError, match="run_recipe failed"):
                    await call(session, profile, "run_recipe", parameters={**ARGS, **override}, **request)
            assert not list((tmp_path / "jobs").glob("*/job.json"))
            for a, b in ((2, 1), (1, 2)):
                params = dict(units="mm-ms-kg", a=dict(part=a), b=dict(part=b),
                              params=dict(fs=.12345678, fd=.12, dc=1.06e-8))
                response = await call(session, profile, "run_recipe", parameters=params, **request)
                assert response["status"] == "succeeded" and path.read_bytes() == fixture()
                assert response["data"]["recipe"]["parameters"] == params
                deck = KeywordDeck.load(Path(response["data"]["main"]))
                block, = deck.blocks("*CONTACT_*")
                for field, value in dict(surfa=a, surfb=b, surfatyp=3, surfbtyp=3, **params["params"]).items():
                    assert deck.get(block, field).value == value

    asyncio.run(run())
