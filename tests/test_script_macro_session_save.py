"""Run real macro preparation and session adoption with only the GUI transport simulated."""

import json
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock

import pytest

from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service

FIXTURE = Path(__file__).resolve().parents[1] / "examples/native/part_sets"
SOURCE = (FIXTURE / "panel.mac").read_text(encoding="ascii")
MODEL = (FIXTURE / "panels.k").read_bytes()
COUNTS = {"nodes": 6, "elements": 2, "states": 1}


@pytest.mark.parametrize("case,message", [
    ("save", None),
    ("foreign", "Native active model does not match"),
    ("missing", "Missing or empty artifact"),
    ("broken", "Invalid keyword artifact"),
    ("undeclared", "Program replaced the current model context"),
    ("ambiguous", "Program replaced the current model context"),
    ("wrong_counts", "Native counts differ"),
    ("plot", "Program replaced the current model context"),
])
@pytest.mark.parametrize("entry", ["direct", "compact_gui"])
def test_compiled_macro_save_in_populated_session(tmp_path, monkeypatch, case, message, entry):
    service = Service(Settings(tmp_path))
    original = tmp_path / "active.k"
    original.write_bytes(MODEL)
    checkpoint = tmp_path / "checkpoint.k"
    meta = dict(model_kind="d3plot" if case == "plot" else "keyword", process={}, process_alive=True,
                staged_model=str(original), source=str(original), state="ready")
    manager = Mock()
    manager.lock.return_value = nullcontext()
    manager.directory.return_value = tmp_path
    manager.read.side_effect = lambda sid: meta.copy()
    manager.save.side_effect = lambda sid, value: meta.update(value)
    monkeypatch.setattr(service, "_session_manager", lambda: manager)
    monkeypatch.setattr(service, "_visible_mesh_session", lambda *args, **kwargs: meta.copy())

    def dispatch(sid, action, params, **options):
        assert sid == "owned"
        if action == "export_keyword":
            checkpoint.write_bytes(MODEL)
            return dict(status="succeeded", artifacts=[dict(path=str(checkpoint))])
        assert action == "inspect_model"
        if "native_commands" not in options:
            return dict(status="succeeded", data=dict(model_directory=str(original), counts=COUNTS))
        script, = service.jobs.root.glob("*/execution.cfile")
        out = script.parent / "diagonal.k"
        rendered = script.read_text(encoding="utf8")
        assert "measure dist N53 N41" in rendered and "other.k" not in rendered
        if case != "undeclared":
            assert out.as_posix() in rendered.replace("\\", "/")
        (script.parent / "native-session.log").write_text(rendered, encoding="utf8")
        if case != "missing":
            out.write_bytes(b"broken" if case == "broken" else MODEL)
        observed = tmp_path / "foreign.k" if case == "foreign" else out
        counts = dict(COUNTS, nodes=7) if case == "wrong_counts" else COUNTS
        return dict(status="succeeded", data=dict(model_directory=str(observed), counts=counts))

    manager.dispatch.side_effect = dispatch
    outputs = [] if case == "undeclared" else [dict(name="diagonal.k", kind="keyword")]
    if case == "ambiguous":
        outputs.append(dict(name="second.k", kind="keyword"))
    arguments = dict(language="macro", code=SOURCE, macro_name="Inspect",
                     parameters=dict(mstart=53, mend=41, dst="diagonal.k"), outputs=outputs, expected_counts=COUNTS)
    if entry == "compact_gui":
        response = CompactTools(service).lspp_run_operation("run_script", arguments, "gui", "owned")
    else:
        response = service.run_script(context="session", session_id="owned", **arguments)
    result = JobResult.model_validate(response)
    assert original.read_bytes() == MODEL
    assert result.data["language"] == "macro" and result.data["context"] == "session"
    assert result.data["transport"] == "compiled_cfile" and result.data["native_macro"]["name"] == "Inspect"
    assert result.data["requested_source"] == SOURCE
    assert result.data["rendered_source"].endswith('save keyword "diagonal.k"\n')
    job = service.jobs.root / result.job_id
    receipt = json.loads((job / "job.json").read_bytes())
    assert receipt["native_channel"] == "cfile" and receipt["status"] == result.status
    if case != "plot":
        assert checkpoint.read_bytes() == MODEL and receipt["baseline_checkpoint"] == str(checkpoint)
    if message:
        assert result.status == "failed" and message in receipt["error"]["message"]
        assert not result.artifacts and not receipt["artifacts"]
        assert meta["staged_model"] == meta["source"] == str(original) and meta["state"] == "uncertain"
        if case != "plot":
            assert meta["last_checkpoint"] == str(checkpoint)
    else:
        assert result.status == "succeeded", receipt.get("error")
        assert meta["state"] == "ready" and meta["dirty"]
        assert meta["source"] == meta["staged_model"] == meta["last_checkpoint"] == str(job / "diagonal.k")
        output, = result.artifacts
        assert output.path == str(job / "diagonal.k") and output.verification == "verified"
    manager.journal.assert_called_once()
