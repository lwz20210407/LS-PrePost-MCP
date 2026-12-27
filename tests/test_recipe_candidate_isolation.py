"""A08. Corrupt workspace entries must not prevent discovery of unrelated recipes."""

import json
import warnings
from pathlib import Path

import pytest
import yaml

from ls_prepost_mcp.automation import installed_recipes, recipes
from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tools.migrate_legacy_recipe import migrate


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setenv("LSPP_ALLOWED_ROOTS", str(tmp_path))
    # No installed templates or executable are needed to diagnose workspace files.
    monkeypatch.setattr(installed_recipes, "candidates", lambda *a: [])
    app = Service(Settings(tmp_path))
    monkeypatch.setattr(app, "execute_native_program", lambda *a, **kw: pytest.fail("Unexpected launch"))
    return app


def legacy(app):
    created = app.create_native_macro("width", "cfile", "mesh {{width}}", {"width": 2})
    source = Path(created["job_directory"]) / "macro.json"
    folder = app.jobs.root / "copied"
    info = migrate(source, folder)
    return source, info["recipe_id"], folder / "recipe.yaml"


def damage(app, folder, name, raw):
    path = app.jobs.root / folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return path


def warning(rows, path):
    notes = rows[0]["discovery_warnings"]
    assert len(notes) == 1 and path.parent.name + "/" + path.name in notes[0]
    assert str(path.parent.parent) not in notes[0] and "DO_NOT_ECHO" not in notes[0]
    assert all("discovery_warnings" not in row for row in rows[1:])


@pytest.mark.parametrize("compact", [False, True])
def test_migration_id_lookup_skips_unrelated_truncated_yaml(service, compact):
    _, key, actual = legacy(service)
    broken = damage(service, "incomplete", "recipe.yaml", b"id: other\nvalue: [DO_NOT_ECHO")
    request = dict(query=key, task_id="A08", channel="cfile", include_candidates=True)
    with pytest.warns(RuntimeWarning, match=r"incomplete/recipe.yaml"):
        if compact:
            found = CompactTools(service).lspp_run_operation("find_recipe", request, "direct")
        else:
            found = service.find_recipe(**request)
    assert len(found) == 1 and found[0]["reference"] == str(actual) and found[0]["tier"] == "candidate"
    warning(found, broken)
    assert broken.read_bytes().endswith(b"DO_NOT_ECHO")
    assert not list(service.jobs.root.rglob("engine-result.json"))


@pytest.mark.parametrize("raw", [b"{", b"[]", b"null", b"\xff", b'{"kind":"native_macro","schema_version":1}'])
def test_stale_macro_does_not_block_visible_library_but_direct_job_still_fails(service, raw):
    identifier = "f" * 32
    broken = damage(service, identifier, "macro.json", raw)
    args = dict(query="box_mesh", task_id="A08")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        default = service.find_recipe(**args)
    assert default[0]["reference"] == "box_mesh" and "discovery_warnings" not in default[0]
    with pytest.warns(RuntimeWarning, match=r"macro.json"):
        found = service.find_recipe(**args, include_candidates=True)
    warning(found, broken)
    found[0].pop("discovery_warnings")
    assert found == default
    with pytest.raises(ValueError, match=identifier + "/macro.json"):
        service.find_recipe("user-" + identifier, include_candidates=True)


@pytest.mark.parametrize("fault", ["truncated", "removed_template", "lost_report", "bad_contract"])
def test_report_or_declared_id_pin_the_broken_migration(service, fault):
    _, key, path = legacy(service)
    if fault == "truncated":
        path.write_bytes(b"{")
    elif fault == "removed_template":
        path.with_name("template.cfile").unlink()
    elif fault == "lost_report":
        path.with_name("migration.json").unlink()
        path.write_text(f"id: {key}\nother: [", encoding="ascii")
    else:
        path.with_name("migration.json").unlink()
        path.write_text(json.dumps({"id": key, "channel": "unknown"}), encoding="ascii")
    with pytest.raises(ValueError, match=r"copied/recipe.yaml"):
        service.find_recipe(key.upper(), include_candidates=True)
    with pytest.warns(RuntimeWarning, match=r"copied/recipe.yaml"):
        visible = service.find_recipe("box_mesh", task_id="A08", include_candidates=True)
    warning(visible, path)
    assert visible[0]["reference"] == "box_mesh"
    with pytest.raises((OSError, ValueError, yaml.YAMLError)):
        service.run_recipe(str(path))


def test_broken_recording_is_identified_by_its_job_folder(service):
    ident = "1" * 32
    damage(service, ident, "recipe.yaml", b"{")
    with pytest.raises(ValueError, match=ident + "/recipe.yaml"):
        service.find_recipe("recorded_" + ident, include_candidates=True)
    assert not service.find_recipe("recorded_" + "0" * 32, include_candidates=True)


@pytest.mark.parametrize("query", ["nonesuchlookupterm", "legacy_" + "0" * 20])
@pytest.mark.parametrize("compact", [False, True])
def test_empty_results_are_conclusive_only_if_all_candidates_were_read(service, query, compact):
    def find():
        request = dict(query=query, include_candidates=True)
        if compact:
            return CompactTools(service).lspp_run_operation("find_recipe", request, "direct")
        return service.find_recipe(**request)

    assert find() == []
    damage(service, "incomplete", "recipe.yaml", b"\xff")
    with pytest.raises(ValueError, match=r"Recipe search is incomplete.*incomplete/recipe.yaml"):
        find()
    assert service.find_recipe(query) == []


def test_a_damaged_workspace_copy_cannot_hide_the_official_id(service):
    path = damage(service, "copy", "recipe.yaml", b"id: box_mesh\nchannel: invalid\n")
    with pytest.warns(RuntimeWarning, match=r"copy/recipe.yaml"):
        result = service.find_recipe("box_mesh", limit=1, include_candidates=True)
    assert result[0]["reference"] == "box_mesh" and result[0]["tier"] == "T2"
    warning(result, path)


def test_failure_summary_is_bounded_and_never_returns_an_invalid_result(service):
    for index in range(7):
        damage(service, f"broken{index}", "macro.json", b"{}")
    with pytest.warns(RuntimeWarning, match="Skipped 7") as recorded:
        found = service.find_recipe("box_mesh", include_candidates=True)
    note, = found[0]["discovery_warnings"]
    assert str(recorded[0].message) == note
    assert note.count("macro.json") == 5
    assert not any("broken" in row["reference"] for row in found)


def test_broken_bundled_definitions_keep_strict_failure(service, monkeypatch, tmp_path):
    library = tmp_path / "library"
    monkeypatch.setattr(recipes, "ROOT", library)
    path = library / "example" / "recipe.yaml"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"{")
    with pytest.raises(yaml.YAMLError):
        service.find_recipe("box_mesh", include_candidates=True)
