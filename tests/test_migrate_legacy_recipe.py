"""A08 offline migration and native staging checks. No interpreter runs a template."""

import json
import os
import sys
from pathlib import Path

import pytest
import yaml

from examples.workflows import bundle_scale as bundle
from examples.workflows.legacy_box import archived_request
from ls_prepost_mcp.automation.recipes import load_recipe, validate_parameters
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.program_bundle import capture_dependencies
from ls_prepost_mcp.programs import render
from ls_prepost_mcp.service import Service
from tools import migrate_legacy_recipe as migration


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setenv("LSPP_ALLOWED_ROOTS", str(tmp_path))
    instance = Service(Settings(tmp_path, allowed_roots=(tmp_path,)))
    monkeypatch.setattr(
        instance, "execute_native_program", lambda *a, **kw: pytest.fail("Unexpected execution")
    )
    return instance


def create(service, **definition):
    manifest = service.create_native_macro(**definition)
    return Path(manifest["job_directory"]) / "macro.json"


def make_bundle(service, root):
    inputs = root / "sources"
    for name, value in bundle.ASSETS.items():
        path = inputs / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)
    source = create(service, **bundle.DEF, dependencies=bundle.dependencies(inputs))
    (inputs / "data/config.json").write_bytes(bundle.CHANGED["data/config.json"])
    return source


def test_move_archive_into_discoverable_yaml(tmp_path, service, monkeypatch):
    request = archived_request()
    source = create(service, **request)
    before = source.read_bytes()
    out = tmp_path / "jobs" / "candidate"
    monkeypatch.setattr(sys, "argv", ["migration", str(source), "--output", str(out)])
    migration.main()
    assert source.read_bytes() == before
    spec, code, _, ids = load_recipe(out / "recipe.yaml")
    report = json.loads((out / "migration.json").read_bytes())
    assert report["recipe_sha256"] == ids["definition"]["sha256"]
    assert report["executed"] is False and report["native_status"] == "unverified"
    assert spec.task_id == "A08" and spec.versions_verified == [] and spec.l2_case is None
    assert all(item["status"] == "unverified" for item in spec.execution_modes.values())
    assert spec.channel == "cfile" and spec.name == request["name"]
    assert [r.model_dump() for r in spec.outputs] == request["outputs"]
    assert spec.expected_counts == request["expected_counts"]
    assert not service.find_recipe(spec.id)
    hits = service.find_recipe(spec.id, task_id="A08", channel="cfile", include_candidates=True)
    assert hits[0]["reference"] == str(out / "recipe.yaml") and hits[0]["tier"] == "candidate"
    for override in (None, {"width": -12}, {"width": 1.125}):
        values = validate_parameters(spec.parameters, override)
        assert values == {**request["defaults"], **(override or {})}
        assert render_cfile(code, values) == render(request["code"], values)
    for invalid in ({"width": True}, {"width": float("inf")}, {"width": "5"}, {"w": 2}):
        with pytest.raises(ValueError):
            service.run_recipe(str(out / "recipe.yaml"), invalid)
    with pytest.raises(ValueError, match="new"):
        migration.migrate(source, out)


@pytest.mark.parametrize(
    ("language", "source"),
    [
        ("command", "state {{which}}"),
        ("scl", "/*LS-SCRIPT*/\r\nInt i={{which}};\r\n"),
        ("cfile", "state {{which}}\r\nstate {{which}}\r\n"),
        ("python", "x = ({{which}})**2\nz = {{which}} + 2\n"),
    ],
)
def test_channels_through_existing_run_recipe(tmp_path, service, monkeypatch, language, source):
    old = create(service, name="one", language=language, code=source, defaults={"which": 2})
    out = tmp_path / "converted"
    migration.migrate(old, out)
    spec, template, _, _ = load_recipe(out / "recipe.yaml")
    calls = []

    class Observed(Exception):
        pass

    def capture(channel, code, **kwargs):
        calls.append((channel, code, kwargs))
        raise Observed()

    monkeypatch.setattr(service, "run_script", capture)
    with pytest.raises(Observed):
        service.run_recipe(str(out / "recipe.yaml"), parameters={"which": -4})
    ((channel, code, arguments),) = calls
    assert channel == spec.channel == language
    if language == "python":
        assert code == template == source.replace("{{which}}", "PARAMETERS['which']")
        assert arguments["parameters"] == {"which": -4}
    else:
        assert template == source and code == source.replace("{{which}}", "-4")
        assert arguments["parameters"] is None


def test_bundle_hashes_tied_to_staged_bytes(tmp_path, service, monkeypatch):
    source = make_bundle(service, tmp_path)
    data = json.loads(source.read_bytes())
    for dep in data["dependencies"]:
        # The original machine can be unavailable. Never resolve these paths.
        dep["source"] = "X:/obsolete/ignored"
    source.write_bytes(json.dumps(data).encode())
    out = tmp_path / "moved"
    report = migration.migrate(source, out)
    yaml_path = out / "recipe.yaml"
    spec, program, _, _ = load_recipe(yaml_path)
    assert "obsolete" not in yaml_path.read_text(encoding="utf8") + json.dumps(report)
    assert program == bundle.PROGRAM.replace("{{factor}}", "PARAMETERS['factor']")
    assert {entry["name"]: entry["sha256"] for entry in spec.dependencies} == {
        k: migration.digest(v) for k, v in bundle.ASSETS.items()
    }
    assert all((out / "assets" / name).read_bytes() == v for name, v in bundle.ASSETS.items())

    class Prepared(Exception):
        pass

    def capture(identifier, token, **kwargs):
        job = tmp_path / "jobs" / identifier
        actual = json.loads((job / "contract.json").read_bytes())
        assert (job / "program.py").read_bytes() == program.replace("\n", os.linesep).encode()
        assert actual["python_parameters"] == {"factor": 4}
        assert [(v["name"], v["size"], v["sha256"]) for v in actual["dependencies"]] == [
            (n, len(b), migration.digest(b)) for n, b in bundle.ASSETS.items()
        ]
        raise Prepared()

    monkeypatch.setattr(service, "execute_native_program", capture)
    with pytest.raises(Prepared):
        service.run_recipe(str(yaml_path), dict(factor=4))
    before = {p.name for p in (tmp_path / "jobs").iterdir()}
    # Same length as the real input; a size-only comparison would miss this.
    (out / "assets/data/config.json").write_bytes(b'{"base":6}')
    with pytest.raises(ValueError, match="digest mismatch"):
        service.run_recipe(str(yaml_path), dict(factor=4))
    assert {p.name for p in (tmp_path / "jobs").iterdir()} == before


@pytest.mark.parametrize(
    "code",
    [
        'x = "{{k}}"',
        "x = 1  # {{k}}",
        "x{{k}} = 1",
        "x = {{k}}**2",
        "PARAMETERS={}\nx={{k}}",
        "x={{k}}0",
        "x=0.{{k}}",
        "x={{k}}.real",
    ],
)
def test_refuse_ambiguous_python_placeholders(code):
    with pytest.raises(ValueError):
        migration.migrate_python(code, {"k": 2})


@pytest.mark.parametrize("bad", ["../outside", "/rooted", "C:/absolute", "a\\b", "AUX.py", "pkg//bad", "."])
def test_no_dependency_escape(tmp_path, service, bad):
    source = make_bundle(service, tmp_path)
    data = json.loads(source.read_bytes())
    data["dependencies"][0]["name"] = bad
    source.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        migration.migrate(source, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


@pytest.mark.parametrize(
    "mutation", ["duplicate", "tamper", "hash", "shape", "size", "language", "unused", "schema", "boolean"]
)
def test_refuse_malformed_or_changed_inputs(tmp_path, service, mutation):
    source = make_bundle(service, tmp_path)
    data = json.loads(source.read_bytes())
    if mutation == "tamper":
        (source.parent / "assets/pkg/helper.py").write_text("changed")
    if mutation == "hash":
        data["dependencies"][0]["sha256"] = "0" * 64
    if mutation == "shape":
        data["dependencies"][0]["hidden"] = True
    if mutation == "size":
        data["dependencies"][0]["size"] = False
    if mutation == "language":
        data["language"] = "macro"
    if mutation == "unused":
        data["defaults"]["unknown"] = 0
    if mutation == "schema":
        data["schema_version"] = True
    if mutation == "boolean":
        data["defaults"]["factor"] = True
    raw = json.dumps(data)
    source.write_text(raw if mutation != "duplicate" else '{"name":"ignored",' + raw[1:])
    with pytest.raises(ValueError):
        migration.migrate(source, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


@pytest.mark.parametrize("sha", [None, "", "A" * 64, "a" * 63, "b" * 65, False])
def test_pinned_digest_shape_and_existing_unpinned_contract(tmp_path, service, sha):
    path = tmp_path / "helper.py"
    path.write_bytes(b"value=3\n")
    dep = dict(path=str(path), name="helper.py")
    old = capture_dependencies(service.settings, [dep], [])
    valid = migration.digest(path.read_bytes())
    assert old == capture_dependencies(service.settings, [dict(dep, sha256=valid)], [])
    with pytest.raises(ValueError, match="sha256"):
        capture_dependencies(service.settings, [dict(dep, sha256=sha)], [])
    source = make_bundle(service, tmp_path)
    migration.migrate(source, tmp_path / "converted")
    target = tmp_path / "converted/recipe.yaml"
    recipe = yaml.safe_load(target.read_bytes())
    recipe["dependencies"][0]["sha256"] = sha
    target.write_text(yaml.safe_dump(recipe))
    with pytest.raises(ValueError, match="sha256"):
        service.run_recipe(str(target))
