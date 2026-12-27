"""P06. Only a matching bundled form may run the dedicated native check."""

import shutil
from pathlib import Path

import pytest
import yaml

from ls_prepost_mcp.automation import contact_check, recipes
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service

NAME = "contact_check_parts"
VALUES = {"slave_part": 42, "master_part": 21}


@pytest.fixture
def offline(tmp_path, monkeypatch):
    monkeypatch.setenv("LSPP_ALLOWED_ROOTS", str(tmp_path))
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "run_script", lambda *a, **kw: pytest.fail("ran as a regular script"))
    monkeypatch.setattr(contact_check, "run", lambda *a, **kw: pytest.fail("trusted a mismatched form"))
    return service


@pytest.mark.parametrize("name", sorted(contact_check.FAMILIES))
def test_missing_bundled_contact_never_resolves_a_user_path(offline, tmp_path, monkeypatch, name):
    monkeypatch.setattr(recipes, "ROOT", tmp_path / "absent")
    with pytest.raises(ValueError, match="Bundled Contact Check definition is unavailable"):
        offline.run_recipe(name, {}, model="unopened.k")


@pytest.mark.parametrize("alias,changes", [
    (NAME, {"id": "unrelated"}),
    (NAME, {"id": "contact_check_eroding"}),
    ("renamed_contact", {}),
    (NAME, {"template": "copy.cfile"}),
    (NAME, {"task_id": "P09"}),
    (NAME, {"channel": "command"}),
    (NAME, {"contexts": ["batch", "session"]}),
    (NAME, {"input_kind": "any"}),
    (NAME, {"requires_model": False}),
    (NAME, {"outputs": [{"name": "unsolicited.txt", "kind": "text"}]}),
    (NAME, {"dependencies": [{"name": "aux", "path": "copy.cfile"}]}),
])
def test_mismatched_bundled_form_cannot_fall_back_to_a_script(offline, tmp_path, monkeypatch, alias, changes):
    root = tmp_path / "recipes"
    copy = shutil.copytree(recipes.ROOT / NAME, root / alias)
    definition = copy / "recipe.yaml"
    original = yaml.safe_load(definition.read_bytes())
    shutil.copyfile(copy / original["template"], copy / "copy.cfile")
    definition.write_text(yaml.safe_dump(dict(original, **changes)), encoding="utf8")
    monkeypatch.setattr(recipes, "ROOT", root)
    with pytest.raises(ValueError, match="Bundled Contact Check identity or execution contract mismatch"):
        offline.run_recipe(alias, VALUES, model="unopened.k")


def test_redirected_definition_with_matching_id_still_requires_the_bundled_path(offline, tmp_path, monkeypatch):
    copy = shutil.copytree(recipes.ROOT / NAME, tmp_path / "other")
    redirected = recipes.load_recipe(copy / "recipe.yaml")
    monkeypatch.setattr(recipes, "load_recipe", lambda *a, **kw: redirected)
    with pytest.raises(ValueError, match="Bundled Contact Check identity or execution contract mismatch"):
        offline.run_recipe(NAME, VALUES, model="unopened.k")


def test_explicit_yaml_with_same_id_remains_an_unverified_user_script(offline, tmp_path, monkeypatch):
    path = shutil.copytree(recipes.ROOT / NAME, tmp_path / "user") / "recipe.yaml"
    calls = []

    def inspect(channel, code, **options):
        calls.append((channel, code, options))
        return JobResult(operation="run_script", status="unverified").model_dump(mode="json")

    monkeypatch.setattr(offline, "run_script", inspect)
    result = offline.run_recipe(str(path), VALUES, model="unopened.k")
    (language, code, options), = calls
    assert language == "cfile" and "inipene check contact 42 21 3 3 " in code
    assert options["context"] == "batch" and options["model"] == "unopened.k"
    assert result["status"] == "unverified" and "contact_check" not in result["data"]
    source = result["data"]["recipe"]
    assert source["id"] == NAME and source["origin"] == "user_definition_unverified"
    assert Path(source["source"]["path"]) == path
