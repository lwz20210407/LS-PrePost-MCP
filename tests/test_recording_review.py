"""A07 review regressions. Simulate only the native execution boundary."""
import json
import runpy
from pathlib import Path

import pytest

from ls_prepost_mcp.automation.recipes import load_recipe
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

PNG = b'print png "a.png" opaque enlisted "OGL1x1"\n'
DIST = b"measure dist N11 N23\r\n"


def convert(tmp_path, data, **kwargs):
    (tmp_path / "source.cfile").write_bytes(data)
    service = Service(Settings(tmp_path))
    response = service.record_to_recipe("source.cfile", **kwargs)
    path = Path(response["data"]["recipe"])
    assert (path.parent / "source.cfile").read_bytes() == data
    audit = json.loads((path.parent / "audit.json").read_bytes())
    _, code, _, _ = load_recipe(path, review_sha256=response["data"]["review_sha256"])
    return service, response, code.encode(), audit


@pytest.mark.parametrize("kind", ["keyword", "d3plot"])
def test_later_orientation_overrides_only_the_previous_orientation(tmp_path, kind):
    raw = b"top\nfront\nwire\nisometric x\nac\n" + PNG
    _, response, body, audit = convert(tmp_path, raw, file_type=kind)
    assert audit["removed_view_lines"] == [1, 2]
    assert body == b"wire\nisometric x\nac\n" + PNG
    assert response["data"]["outputs"] == [{"name": "a.png", "kind": "png"}]
    assert audit["unverified_lines"] == []


@pytest.mark.parametrize("comment", [b"$ note; print later", b"# note; movie", b"c note; save picture"])
def test_comment_does_not_disable_view_filter(tmp_path, comment):
    _, _, body, audit = convert(tmp_path, comment + b"\ntop\nshad\n" + DIST, bindings=[])
    assert not audit["view_sensitive"] and audit["removed_view_lines"] == [2, 3]
    assert body == comment + b"\n" + DIST


def test_keep_view_at_each_frame_and_opaque_command_including_relative_operations(tmp_path):
    camera = b"rotang 22\nrz\nrx\nry\nzoom 1.5\npan -1 2\nbackground 1 1 1\n"
    raw = b"top\nfront\n" + camera + b"isometric y\n" + PNG + b"top\nopaque  001\nisometric z\n" + PNG
    _, _, body, audit = convert(tmp_path, raw)
    assert body == raw[4:] and audit["removed_view_lines"] == [1]
    assert audit["unverified_lines"] == [13]


def test_active_capture_or_quoted_output_argument_is_not_a_discardable_camera_range(tmp_path):
    raw = b"anim start\ntop\nfront\nwire\nanim stop\n" + PNG
    _, _, body, audit = convert(tmp_path, raw)
    assert body == raw and audit["removed_view_lines"] == []
    other = b'top\nopaque "not; print a"\n' + DIST
    _, _, body, audit = convert(tmp_path, other, bindings=[])
    assert body == other[4:] and not audit["view_sensitive"]


@pytest.mark.parametrize("ending", [b"exit\r\n", b"  Quit  \n", b"EXIT"])
def test_end_of_recording_cannot_bypass_completion_marker(tmp_path, ending):
    _, _, body, audit = convert(tmp_path, b"echo custom\r\n" + DIST + ending, bindings=[])
    assert body == b"echo custom\r\n" + DIST
    assert audit["unverified_lines"] == [1] and audit["terminal_lines"] == [3]


def test_comments_after_end_survive_and_other_opaque_lines_are_never_stripped(tmp_path):
    raw = b"exit option\n$ exit\n" + DIST + b"quit\r\n# keep\n"
    _, _, body, audit = convert(tmp_path, raw, bindings=[])
    assert body == raw.replace(b"quit\r\n", b"")
    assert audit["unverified_lines"] == [1] and audit["terminal_lines"] == [4]


def test_end_followed_by_commands_is_rejected_without_activating_dead_code(tmp_path):
    with pytest.raises(ValueError, match=r"(?i)line 2.*(exit|termination|end)"):
        convert(tmp_path, DIST + b"exit\nunknown_write result\n")
    assert not (tmp_path / "jobs").exists()


def prepare_l2(tmp_path, monkeypatch, **kwargs):
    service, response, _, _ = convert(tmp_path, DIST, **kwargs)
    path = Path(response["data"]["recipe"])
    monkeypatch.setattr(Settings, "from_env", lambda: service.settings)
    monkeypatch.setenv("LSPP_REVIEWED_RECORDING_SHA256", response["data"]["review_sha256"])
    monkeypatch.setenv("LSPP_RECORDING_MODEL", "model.k")
    monkeypatch.delenv("LSPP_RECORDING_PARAMETERS", raising=False)
    (tmp_path / "model.k").write_text("*KEYWORD\n*NODE\n11,0,0,0\n23,1,0,0\n*END\n", "utf8")
    return runpy.run_path(str(path.parent / "test_recording_l2.py"))["test_recorded_recipe"]


def simulate_batch(tmp_path, monkeypatch, marker=b"2 0 1", **changes):
    def execute(self, *args, **kwargs):
        folder, _ = self.jobs.create("execute_native_program", {})
        if marker is not None:
            (folder / "complete.txt").write_bytes(marker)
        (folder / "lspost.msg").write_bytes(b"measure dist N11 N23\nDistance = 1.0\n")
        base = dict(status="completed_unverified", backend="lsprepost", job_id=folder.name,
                    job_directory=str(folder), data=dict(counts=dict(nodes=2, elements=0, states=1),
                                                         declared_contract_verified=False))
        base.update(changes)
        return base

    monkeypatch.setattr(Service, "execute_native_program", execute)


def test_default_l2_checks_real_completion_scope_without_promoting_unverified(tmp_path, monkeypatch):
    run = prepare_l2(tmp_path, monkeypatch)
    simulate_batch(tmp_path, monkeypatch)
    run()
    result, = (tmp_path / "jobs").glob("*/script-result.json")
    assert json.loads(result.read_bytes())["status"] == "unverified"


@pytest.mark.parametrize("changes", [
    {"status": "failed", "error": {"message": "missing completion marker"}},
    {"data": {}},
    {"data": {"declared_contract_verified": False, "counts": {"nodes": -1, "elements": 0, "states": 1}}},
    {"data": {"declared_contract_verified": False, "counts": {"nodes": True, "elements": 0, "states": 1}}},
    {"error": {"type": "UnicodeError", "message": "bad echo"}},
])
def test_default_l2_fails_on_missing_or_malformed_completion_and_errors(tmp_path, monkeypatch, changes):
    run = prepare_l2(tmp_path, monkeypatch)
    simulate_batch(tmp_path, monkeypatch, **changes)
    with pytest.raises(AssertionError):
        run()


def test_declared_contracts_still_require_verified_success(tmp_path, monkeypatch):
    run = prepare_l2(tmp_path, monkeypatch, expected_counts={"nodes": 2})
    simulate_batch(tmp_path, monkeypatch)
    with pytest.raises(AssertionError):
        run()


def test_review_without_model_skips_before_any_dispatch(tmp_path, monkeypatch):
    run = prepare_l2(tmp_path, monkeypatch)
    monkeypatch.delenv("LSPP_RECORDING_MODEL")
    monkeypatch.setattr(Service, "run_recipe", lambda *a, **k: pytest.fail("unexpected run"))
    with pytest.raises(pytest.skip.Exception, match="LSPP_RECORDING_MODEL"):
        run()


@pytest.mark.parametrize("marker", [None, b"", b"1 0 1", b"2 0", b"2 0 1 0"])
def test_default_l2_compares_native_marker_to_reported_counts(tmp_path, monkeypatch, marker):
    run = prepare_l2(tmp_path, monkeypatch)
    simulate_batch(tmp_path, monkeypatch, marker=marker)
    with pytest.raises(AssertionError):
        run()


@pytest.mark.parametrize("opaque", [b"zoom 1e999", b"zoom 0", b"rotang nan", b"pan 0 h",
                                    b"background 1 0 -1", b"rz extra", b"isometric theta"])
def test_malformed_camera_operations_are_opaque(tmp_path, opaque):
    raw = opaque + b"\r\n" + DIST
    _, _, body, audit = convert(tmp_path, raw, bindings=[])
    assert body == raw and audit["unverified_lines"] == [1]


@pytest.mark.parametrize("opaque", [b'runpython "x.py"', b'runscript "x.scl"', b'open command "x.cfile"',
                                    b'opaque; OpenC command "nested.cfile"'])
def test_warn_about_external_dependencies_before_dispatch_without_changing_source(tmp_path, monkeypatch, opaque):
    raw = opaque + b"\n"
    service, response, body, audit = convert(tmp_path, raw)
    assert body == raw and audit["unverified_lines"] == [1]
    assert any("dependencies" in message for message in response["warnings"])
    monkeypatch.setattr(Service, "execute_native_program", lambda *a, **k: pytest.fail("unexpected run"))
    with pytest.raises(ValueError, match="not declared"):
        service.run_recipe(response["data"]["recipe"], model="model.k")


def test_keyword_capture_does_not_infer_an_escaping_output(tmp_path):
    raw = b"top\n" + PNG.replace(b"a.png", b"../a.png")
    _, response, body, audit = convert(tmp_path, raw)
    assert body == raw and audit["unverified_lines"] == [2]
    assert response["data"]["outputs"] == []
