"""Create each P06 contact through both stdio profiles and read the written cards back."""
import asyncio
import json
from pathlib import Path

import pytest

from examples.workflows.engineering_request import call, connect
from examples.workflows.fixture_roundtrip import fixture
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import KeywordDeck, contacts
from ls_prepost_mcp.service import Service


def definitions():
    friction = dict(fs=.15, fd=.12)
    slide = dict(a=dict(part=2), b=dict(part=1), params=friction)
    return {
        "automatic_surface_to_surface": slide,
        "automatic_single_surface": dict(a=dict(parts=[1, 2]), params=dict(fs=0.)),
        "eroding_surface_to_surface": slide,
        "tied_surface_to_surface_offset": dict(a=dict(part=2), b=dict(part=1)),
        "automatic_nodes_to_surface": dict(a=dict(nodes=[101, 102, 103]), b=dict(part=1), params=friction),
    }


def verify(path, key, cid):
    deck = KeywordDeck.load(path)
    assert not deck.references(True).dangling()
    block, = deck.blocks("*CONTACT_*")
    assert block.name == contacts.RECIPES[key] + "_ID"
    assert deck.get(block, "cid").value == cid
    assert deck.get(block, "heading").value.strip() == "direct contact"
    expected = definitions()[key]
    for field, value in expected.get("params", {}).items():
        assert deck.get(block, field).value == value
    single = key == "automatic_single_surface"
    kind = 2 if single else 4 if key == "automatic_nodes_to_surface" else 3
    # The single-surface layout uses legacy SSID/SSTYP column labels.
    a, b, ta, tb = (("surfa", "surfb", "surfatyp", "surfbtyp")
                    if "surfa" in {field.name for field in deck.fields(block)}
                    else ("ssid", "msid", "sstyp", "mstyp"))
    fields = [line for line in block.lines[1:] if line.strip() and not line.lstrip().startswith("$")]
    assert int(fields[0][:10]) == cid and fields[0][10:].strip() == "direct contact"
    assert int(fields[1][20:30]) == deck.get(block, ta).value == kind
    if kind == 3:
        assert deck.get(block, a).value == 2
    else:
        assert deck.get(block, a).value > 0
        assert len(deck.blocks("*SET_PART*" if single else "*SET_NODE*")) == 1
    if not single:
        assert deck.get(block, tb).value == 3 and deck.get(block, b).value == 1


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_contact_discovery_and_creation_are_bound_to_each_exact_recipe(tmp_path, profile):
    pytest.importorskip("ansys.dyna.core")
    source = tmp_path / "model.k"
    source.write_bytes(fixture())

    async def run():
        async with connect(tmp_path, profile) as session:
            rows = await call(session, profile, "find_recipe", task_id="P06", include_candidates=True, channel="keyword")
            candidates = {r["id"].removeprefix("contact:"): r for r in rows if r["id"].startswith("contact:")}
            assert set(candidates) == set(definitions()) == set(contacts.RECIPES)
            for cid, (key, arguments) in enumerate(definitions().items(), 700):
                row = candidates[key]
                assert row["versions_verified"] == [] and not row["native_executed"]
                assert row["parameters"]["additionalProperties"] is False
                params = dict(arguments, units="mm-ms-kg", cid=cid, title="direct contact")
                result = await call(session, profile, "run_recipe", recipe=row["reference"],
                                    model=str(source), parameters=params)
                assert result["status"] == "succeeded", result.get("error")
                assert result["operation"] == "run_recipe"
                assert result["data"]["recipe"]["parameters"] == params
                folder = tmp_path / "jobs" / result["job_id"]
                path = Path(result["data"]["main"])
                assert path.is_relative_to(folder) and source.read_bytes() == fixture()
                assert json.loads((folder / "recipe-result.json").read_bytes()) == result
                verify(path, key, cid)
    asyncio.run(run())


def test_exact_contact_lookup_and_channels(tmp_path):
    service = Service(Settings(tmp_path))
    for key in definitions():
        query = "contact:" + key
        row, = service.find_recipe(query, task_id="P06", include_candidates=True)
        ref = row["reference"]
        assert service.find_recipe(ref, include_candidates=True) == [row]
        assert not service.find_recipe(query)
        assert not service.find_recipe(ref, include_candidates=True, task_id="P08")
        assert not service.find_recipe(ref, include_candidates=True, channel="cfile")
        assert not service.find_recipe(ref + "0", include_candidates=True)


@pytest.mark.parametrize("invalid", [
    dict(params={}), dict(params=dict(fs=True)), dict(params={"FS": 1.2, "fs": .2}),
    dict(params=dict(fs=float("nan"))), dict(params=dict(fs=0, surfa=44)), dict(a=dict(part=True)),
    dict(a=dict(parts=[1, 1])), dict(a=dict(part=1, part_set=2)), dict(a=dict(node_set=3)),
    dict(b=dict(segment_set=0)), dict(b=None), dict(units=" "), dict(cid=-1), dict(cid="2"),
    dict(title="untagged"), dict(cid=5, title="two\nlines"), dict(part=4),
])
def test_invalid_inputs_never_reach_the_editor(tmp_path, monkeypatch, invalid):
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "create_entities", lambda *a, **kw: pytest.fail("unexpected edit"))
    key = "automatic_surface_to_surface"
    row, = service.find_recipe("contact:" + key, include_candidates=True)
    with pytest.raises(ValueError):
        service.run_recipe(row["reference"], {**definitions()[key], "units": "mm", **invalid}, model="model.k")


@pytest.mark.parametrize("override", [
    dict(recipe="contact:automatic_single_surface"), dict(recipe="contact:automatic_single_surface@" + "0"*64),
    dict(file_type="d3plot"), dict(launch_mode="runc"), dict(session_id="live"), dict(model=None),
    dict(review_sha256="0"*64),
])
def test_recipe_is_pinned_to_one_host_transaction(tmp_path, monkeypatch, override):
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "create_entities", lambda *a, **kw: pytest.fail("unexpected edit"))
    key = "automatic_single_surface"
    row, = service.find_recipe("contact:" + key, include_candidates=True)
    params = dict(definitions()[key], units="mm")
    with pytest.raises(ValueError):
        service.run_recipe(**{"recipe": row["reference"], "parameters": params, "model": "model.k", **override})
