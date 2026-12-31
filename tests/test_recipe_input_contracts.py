"""A08. Guard workspace candidates and both legacy entry points before dispatch."""

import json
from pathlib import Path

import pytest

from ls_prepost_mcp.automation.recipes import validate_parameters
from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setattr("ls_prepost_mcp.automation.installed_recipes.candidates", lambda *args: [])
    app = Service(Settings(tmp_path))

    def forbidden(*args, **kwargs):
        pytest.fail("An invalid recipe reached preparation or dispatch")

    for method in ("run_script", "prepare_native_program", "execute_native_program"):
        monkeypatch.setattr(app, method, forbidden)
    return app


def test_boolean_property_schemas_distinguish_optional_and_forbidden_fields():
    schema = dict(type="object", additionalProperties=False, properties={
        "width": True, "forbidden": False, "height": dict(type="number", default=3),
    })
    assert validate_parameters(schema, None) == {"height": 3}
    assert validate_parameters(schema, {"width": 2}) == {"width": 2, "height": 3}
    with pytest.raises(ValueError, match="Recipe parameters"):
        validate_parameters(schema, {"forbidden": 0})
    with pytest.raises(ValueError, match="Recipe parameters"):
        validate_parameters(schema, {"other": 0})


@pytest.fixture
def legacy(service):
    created = service.create_native_macro("width", "cfile", "mesh {{width}}", {"width": 2})
    return Path(created["job_directory"]) / "macro.json"


@pytest.mark.parametrize("case", ["schema_bool", "schema_float", "duplicate", "missing_defaults", "not_an_object"])
def test_malformed_legacy_json_never_dispatches_or_shadows_an_alias(service, legacy, case):
    raw = legacy.read_text(encoding="utf8")
    data = json.loads(raw)
    if case == "duplicate":
        raw = json.dumps(data).replace('"width": 2', '"width": 3, "width": 2')
        assert raw.count('"width":') == 2
    else:
        if case == "missing_defaults":
            del data["defaults"]
        elif case == "not_an_object":
            data = []
        else:
            data["schema_version"] = True if case == "schema_bool" else 1.0
        raw = json.dumps(data)
    legacy.write_text(raw, encoding="utf8")
    for entry in (service.run_recipe, service.run_native_macro):
        with pytest.raises(ValueError):
            entry(str(legacy))
    with pytest.warns(RuntimeWarning, match="Skipped 1"):
        row, = CompactTools(service).lspp_run_operation(
            "find_recipe", dict(query="box_mesh", include_candidates=True, limit=1), "direct"
        )
    warning, = row["discovery_warnings"]
    assert row["reference"] == "box_mesh" and f"{legacy.parent.name}/macro.json" in warning
    assert str(legacy.parent.parent) not in warning
    with pytest.raises(ValueError, match="Cannot read requested recipe"):
        service.find_recipe("user-" + legacy.parent.name, include_candidates=True)
    assert legacy.read_text(encoding="utf8") == raw


@pytest.mark.parametrize("overrides", [[], False, 0, "", {1: 3}])
def test_invalid_legacy_overrides_are_not_silently_replaced_or_accepted(service, legacy, overrides):
    for entry in (service.run_recipe, service.run_native_macro):
        with pytest.raises(ValueError):
            entry(str(legacy), parameters=overrides)
