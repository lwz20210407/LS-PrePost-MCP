"""Legacy typed workflows and literal batch conversion must keep distinct replay gates."""

import hashlib
import json
from pathlib import Path

import pytest

from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service

# Exact 4.13 GUI capture. The typed importer recognizes genselect clear but
# cannot translate the measurements. The batch converter handles both.
CAPTURE = (b"top\r\nshad\r\nmeasure axes set 0\r\nmeasure scalefactor 1\r\n"
           b"measure dist N11 N23\r\nmeasure dist N37 N11\r\ngenselect clear\r\n")


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_unknowns_in_typed_import_have_a_separate_explicit_lossless_batch_route(tmp_path, monkeypatch, profile):
    source = tmp_path / "session.cfile"
    source.write_bytes(CAPTURE)
    service = Service(Settings(tmp_path))
    compact = CompactTools(service)
    calls = []

    def call(operation, **arguments):
        if profile == "compact":
            return compact.lspp_run_operation(operation, arguments, "direct")
        return getattr(service, operation)(**arguments)

    def observed(language, code, **kwargs):
        calls.append((language, code, kwargs))
        return JobResult(operation="run_script", status="unverified").model_dump(mode="json")

    monkeypatch.setattr(service, "run_script", observed)
    result = call("import_command_recording", path=source.name, units="mm")
    assert result["status"] == "needs_review"
    assert [row["line"] for row in result["data"]["unrecognized_commands"]] == [3, 4, 5, 6]
    workflow = result["artifacts"][0]["path"]
    plan = call("inspect_workflow", path=workflow)
    assert not plan["ready"] and not plan["executed"]
    assert plan["errors"] == [{"step_id": None, "message": "Workflow requires review"}]
    assert not calls
    handoff = result["data"]["batch_conversion"]
    assert handoff["available"] and handoff["operation"] == "record_to_recipe"
    assert handoff["executed"] is False and handoff["unverified_lines"] == [7]
    snapshot = Path(handoff["arguments"]["recording"])
    assert snapshot.parent == Path(workflow).parent and snapshot.read_bytes() == CAPTURE
    digest = hashlib.sha256(CAPTURE).hexdigest()
    assert digest == "0ef3787cde01b4640d6cd9162b465ee89bfbc697dc80fe91f9a93a7e9bf80d14"
    assert handoff["source_sha256"] == result["artifacts"][1]["sha256"] == digest
    assert not list(snapshot.parent.glob("recipe.yaml"))
    source.write_bytes(b"replacement\r\n")
    converted = call(handoff["operation"], **handoff["arguments"])
    data = converted["data"]
    assert not data["executed"] and data["parameters"] == {} and not calls
    assert data["removed_view_lines"] == [1, 2] and data["unverified_lines"] == [7]
    files = Path(data["recipe"]).parent
    assert (files / "source.cfile").read_bytes() == CAPTURE
    assert json.loads((files / "audit.json").read_bytes())["source_sha256"] == digest
    assert (files / "test_recording_l2.py").is_file()
    assert (files / "template.cfile").read_bytes() == CAPTURE[11:]
    model = tmp_path / "model.k"
    model.write_bytes(b"*KEYWORD\n*NODE\n11,-1,0,2\n23,0,0,2\n37,0,1,2\n*END\n")
    replay = call("run_recipe", recipe=data["recipe"], model=model.name, review_sha256=data["review_sha256"])
    assert replay["status"] == "unverified"
    (language, code, options), = calls
    assert language == "cfile" and options["context"] == "batch"
    assert code.encode() == CAPTURE[11:]


@pytest.mark.parametrize("bad", [b"unknown \xff\r\n", b"unknown {{token}}\n", b"unknown \0\n"])
def test_legacy_review_does_not_offer_a_lossy_batch_source(tmp_path, bad):
    source = tmp_path / "recording.cfile"
    source.write_bytes(bad)
    result = Service(Settings(tmp_path)).import_command_recording(source.name, "mm")
    assert result["status"] == "needs_review" and len(result["artifacts"]) == 1
    handoff = result["data"]["batch_conversion"]
    assert not handoff["available"] and not handoff["executed"]
    assert handoff["reason"] and "arguments" not in handoff


def test_legacy_known_steps_stay_typed_and_keep_the_original_result_shape(tmp_path):
    source = tmp_path / "native.cfile"
    source.write_bytes(b"top\r\nshad\r\n")
    result = Service(Settings(tmp_path)).import_command_recording(source.name, "mm")
    assert result["status"] == "succeeded" and len(result["artifacts"]) == 1
    assert result["data"] == {"step_count": 2, "unrecognized_commands": []}


def test_legacy_snapshot_keeps_opaque_spacing_and_checks_its_bytes(tmp_path, monkeypatch):
    from ls_prepost_mcp import workflows

    source = tmp_path / "native.cfile"
    raw = b"\xef\xbb\xbf  opaque   one; two  \r\ntop\r\n"
    source.write_bytes(raw)
    service = Service(Settings(tmp_path))
    result = service.import_command_recording(source.name, "mm")
    handoff = result["data"]["batch_conversion"]
    path = Path(handoff["arguments"]["recording"])
    assert path.read_bytes() == raw
    assert handoff["unverified_lines"] == [1]
    converted = service.record_to_recipe(**handoff["arguments"])
    folder = Path(converted["data"]["recipe"]).parent
    assert (folder / "template.cfile").read_bytes() == b"  opaque   one; two  \r\n"
    check = workflows.check_artifact

    def tamper(artifact, kind):
        if kind == "cfile":
            artifact.write_bytes(b"replacement\n")
        return check(artifact, kind)

    monkeypatch.setattr(workflows, "check_artifact", tamper)
    with pytest.raises(ValueError, match="snapshot changed"):
        service.import_command_recording(source.name, "mm")
