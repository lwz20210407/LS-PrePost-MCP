"""Recreate all five native reopen inputs through discoverable contact recipes."""
import asyncio
import hashlib
import json
from pathlib import Path

import pytest

from examples.workflows.engineering_request import call, connect
from examples.workflows.fixture_roundtrip import fixture
from ls_prepost_mcp.automation import contact_recipes
from ls_prepost_mcp.domain.model.operations import check_deck, edit_deck

FOLDER = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/p06-contact-creation"


def archived(name):
    return json.loads((FOLDER / (name + ".json")).read_bytes())


@pytest.mark.parametrize("option", ["isym", "erosop", "iadj"])
@pytest.mark.parametrize("invalid", [-1, 2, 1., "1", True, None])
def test_erosion_switches_are_binary_integers(option, invalid):
    params = dict(a=dict(part=2), b=dict(part=1), units="mm", params={"fs": .2, option: invalid})
    with pytest.raises(ValueError):
        contact_recipes.TYPES["eroding_surface_to_surface"][0].model_validate(params)


@pytest.mark.parametrize("flag", [0, 1])
def test_eroding_switches_do_not_change_other_contact_profiles(flag):
    params = dict(a=dict(part=2), b=dict(part=1), units="mm",
                  params=dict(fs=.2, isym=flag, erosop=flag, iadj=flag))
    assert contact_recipes.Eroding.model_validate(params).model_dump(exclude_none=True) == params
    with pytest.raises(ValueError):
        contact_recipes.Sliding.model_validate(params)


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_contact_recipes_reproduce_the_five_native_reopen_inputs(tmp_path, profile):
    pytest.importorskip("ansys.dyna.core")
    data, native = archived("evidence"), archived("reopen")
    model = tmp_path / "input.k"
    original = fixture()
    model.write_bytes(original)
    base = model
    for name in ("renumber", "setup"):
        target = tmp_path / name
        assert edit_deck(str(base), data[name], output_dir=str(target))["written"]
        base = target / "input.k"
    snapshot = base.read_bytes()

    async def run():
        jobs = set()
        async with connect(tmp_path, profile) as session:
            rows = await call(session, profile, "find_recipe", task_id="P06", include_candidates=True, channel="keyword")
            by_name = {r["id"]: r for r in rows}
            assert len(native["cases"]) == len(set(native["cases"].values())) == 5
            assert {row["version"] for row in native["observations"]} == {"410", "411", "412", "413", "414"}
            for short, label in native["cases"].items():
                request = dict(data["requests"][label])
                assert request.pop("op") == "add_contact"
                key = "contact:" + request.pop("recipe")
                if request["params"] == {}:
                    del request["params"]
                params = dict(request, units="mm-ms-kg")
                ref = by_name[key]["reference"]
                result = await call(session, profile, "run_recipe", recipe=ref, parameters=params, model=str(base))
                assert result["operation"] == "run_recipe" and result["status"] == "succeeded", result.get("error")
                jobs.add(result["job_id"])
                saved = Path(result["data"]["main"])
                folder = tmp_path / "jobs" / result["job_id"]
                assert saved.is_relative_to(folder) and not saved.samefile(base)
                assert json.loads((folder / "recipe-result.json").read_bytes()) == result
                assert result["data"]["recipe"]["reference"] == ref
                assert result["data"]["recipe"]["parameters"] == params
                assert result["data"]["recipe"]["native_executed"] is False
                checksum = hashlib.sha256(saved.read_bytes()).hexdigest()
                assert checksum == data["runs"][profile]["calls"][label]["saved_sha256"]
                assert all(r["cases"][short]["model"] == checksum for r in native["observations"])
                audit = check_deck(str(saved), include_mesh=False)
                assert audit["ok"] and audit["complete"] and not audit["errors"]
                assert base.read_bytes() == snapshot and model.read_bytes() == original
            assert len(jobs) == 5

    asyncio.run(run())
