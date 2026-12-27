"""A07 host-level verification of reviewed, parameterized recording replays."""

import json
import runpy
from pathlib import Path

import pytest

from ls_prepost_mcp.automation.recipes import load_recipe, validate_parameters
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.service import Service

RAW = (b"top\r\nmeasure dist N11 N23\r\nmeasure dist N37 N11\r\n"
       b"genselect node add node 11\r\n  preserve   N11  \r\n")
LINKED = [
    dict(line=2, field="start_id", name="reference"),
    dict(line=2, field="end_id", name="target"),
    dict(line=3, field="end_id", name="reference"),
    dict(line=4, field="entity_id", name="reference"),
]


@pytest.fixture
def service(tmp_path):
    (tmp_path / "native.cfile").write_bytes(RAW)
    return Service(Settings(tmp_path))


def test_linked_parameters_are_explicit_and_do_not_touch_opaque_lines(service):
    result = service.record_to_recipe("native.cfile", bindings=LINKED)
    path = Path(result["data"]["recipe"])
    audit = json.loads((path.parent / "audit.json").read_bytes())
    assert audit["unverified_lines"] == [5] and audit["bindings"] == LINKED
    assert result["data"]["parameters"] == {"reference": 11, "target": 23}
    spec, template, _, _ = load_recipe(path, review_sha256=result["data"]["review_sha256"])
    assert render_cfile(template, validate_parameters(spec.parameters, {})).encode() == RAW[5:]
    assert template.count("{{reference}}") == 3 and template.count("{{target}}") == 1
    values = validate_parameters(spec.parameters, {"reference": 41, "target": 53})
    assert render_cfile(template, values).encode() == (
        b"measure dist N41 N53\r\nmeasure dist N37 N41\r\n"
        b"genselect node add node 41\r\n  preserve   N11  \r\n"
    )


@pytest.mark.parametrize("target", sorted(nc.TARGETS))
def test_capture_uses_the_same_selection_grammar_as_the_command_builder(service, target):
    command = nc.selection_add(target, 11)
    (service.settings.workspace / "native.cfile").write_text(command, encoding="ascii")
    binding = dict(line=1, field="entity_id", name="entity")
    result = service.record_to_recipe("native.cfile", bindings=[binding])
    spec, template, _, _ = load_recipe(result["data"]["recipe"])
    assert render_cfile(template, validate_parameters(spec.parameters, dict(entity=23))) == nc.selection_add(target, 23)


@pytest.mark.parametrize("selection", ["genselect shell add node 11", "genselect widget add part 11"])
def test_unsupported_selection_stays_verbatim_unverified(service, selection):
    (service.settings.workspace / "native.cfile").write_text(selection, encoding="ascii")
    result = service.record_to_recipe("native.cfile")
    _, template, _, _ = load_recipe(result["data"]["recipe"])
    assert template == selection and result["data"]["unverified_lines"] == [1]
    with pytest.raises(ValueError, match="unknown or duplicate"):
        service.record_to_recipe("native.cfile", [dict(line=1, field="entity_id", name="item")])


@pytest.mark.parametrize(("line", "field"), [
    ("genselect node add node 23", "entity_id"),
    ("genselect shell add shell 11", "entity_id"),
    ("genselect shell add part 11", "entity_id"),
    ("parameter value 11", "value"),
    ("measure dist N23 N11", "start_id"),
])
def test_duplicate_names_cannot_merge_conflicting_fields(service, line, field):
    (service.settings.workspace / "native.cfile").write_bytes(b"measure dist N11 N23\n" + line.encode())
    bindings = [dict(line=1, field="start_id", name="sample"), dict(line=2, field=field, name="sample")]
    with pytest.raises(ValueError, match="matching recorded value and kind"):
        service.record_to_recipe("native.cfile", bindings)
    assert not service.jobs.root.exists()


@pytest.fixture
def generated(service, monkeypatch):
    data = service.record_to_recipe("native.cfile", bindings=LINKED)["data"]
    path = Path(data["recipe"]).parent
    calls = []

    def intercept(self, language, code, **kwargs):
        calls.append((language, code, kwargs))
        return JobResult(operation="run_script", status="succeeded", backend="lsprepost",
                         data={"native_echo": {"errors": [], "decoding_lossy": False}}).model_dump(mode="json")

    # Exercise the generated test and real recipe validation, stopping at dispatch.
    monkeypatch.setattr(Service, "run_script", intercept)
    monkeypatch.setattr(Settings, "from_env", lambda: service.settings)
    monkeypatch.setenv("LSPP_RECORDING_MODEL", "panels.k")
    monkeypatch.setenv("LSPP_REVIEWED_RECORDING_SHA256", data["review_sha256"])
    monkeypatch.delenv("LSPP_RECORDING_PARAMETERS", raising=False)
    return runpy.run_path(str(path / "test_recording_l2.py"))["test_recorded_recipe"], path, calls


def test_generated_test_dispatches_defaults_and_explicit_overrides(generated, monkeypatch):
    replay, _, calls = generated
    replay()
    monkeypatch.setenv("LSPP_RECORDING_PARAMETERS", '{"reference":41,"target":53}')
    replay()
    assert [language for language, _, _ in calls] == ["cfile", "cfile"]
    assert calls[0][1].encode() == RAW[5:]
    assert calls[1][1].splitlines() == [
        "measure dist N41 N53", "measure dist N37 N41", "genselect node add node 41", "  preserve   N11  "
    ]
    assert all(opts["context"] == "batch" and opts["model"] == "panels.k" for _, _, opts in calls)


@pytest.mark.parametrize("artifact", ["recipe.yaml", "template.cfile"])
def test_change_after_review_stops_the_generated_test_before_dispatch(generated, service, monkeypatch, artifact):
    replay, path, calls = generated

    def change_after_review():
        file = path / artifact
        file.write_bytes(file.read_bytes() + b"\n")
        return service.settings

    monkeypatch.setattr(Settings, "from_env", change_after_review)
    with pytest.raises(ValueError, match="reviewed SHA-256"):
        replay()
    assert not calls


def test_missing_approval_skips_before_reading_settings(generated, monkeypatch):
    replay, _, calls = generated
    monkeypatch.delenv("LSPP_REVIEWED_RECORDING_SHA256")
    monkeypatch.setattr(Settings, "from_env", lambda: pytest.fail("Read settings without review"))
    with pytest.raises(pytest.skip.Exception, match="Review recipe"):
        replay()
    assert not calls


@pytest.mark.parametrize("value", [
    'null', '[]', '{"target":23,"target":53}', '{"target":0}', '{"target":true}',
    '{"reference":"11;exit"}', '{"typo":23}', '{"target":NaN}', '{"target":',
])
def test_invalid_or_ambiguous_override_never_dispatches(generated, monkeypatch, value):
    replay, _, calls = generated
    monkeypatch.setenv("LSPP_RECORDING_PARAMETERS", value)
    with pytest.raises(ValueError):
        replay()
    assert not calls
