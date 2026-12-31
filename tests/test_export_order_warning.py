"""Export warnings are persisted alongside the original, validated native artifact."""
import json
from pathlib import Path

import pytest

from ls_prepost_mcp import export_order
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service
from tests.test_checked_set_export import NODE, ORIGINAL, REORDERED, deck, row


def run(tmp_path, monkeypatch, source_sets, exported_sets):
    path = tmp_path / "input.k"
    path.write_bytes(deck(source_sets))
    exe = tmp_path / "lsprepost4.13.exe"
    exe.touch()
    service = Service(Settings(tmp_path, exe))

    def execute(executable, cfile, directory, **kwargs):
        assert (directory / "input_data").read_bytes() == deck(source_sets)
        reply = dict(job_id=directory.name, ok=True, data={"counts": {"nodes": 0}})
        (directory / "response.json").write_text(json.dumps(reply))
        (directory / "model.k").write_bytes(deck(exported_sets))
        return JobResult(operation=kwargs["operation"], job_id=directory.name, status="unverified",
                         data=dict(returncode=0, timed_out=False))

    monkeypatch.setattr("ls_prepost_mcp.service.run_batch", execute)
    result = service.export_keyword(str(path))
    assert path.read_bytes() == deck(source_sets)
    assert result["status"] == "succeeded" and result["action"] == "export_keyword"
    folder = Path(result["job_directory"])
    assert json.loads((folder / "job.json").read_bytes()) == result
    artifact, = result["artifacts"]
    assert artifact["validated"] and Path(artifact["path"]).read_bytes() == deck(exported_sets)
    return result


def test_order_warning_identifies_the_first_changed_part_and_preserves_job_status(tmp_path, monkeypatch):
    job = run(tmp_path, monkeypatch, ORIGINAL, REORDERED)
    assert any("part SID 114 reordered at position 1 (71 to 15)" in row for row in job["warnings"])
    report = job["set_order"]
    assert report["status"] == "changed" and report["difference_count"] == 1
    assert report["input_sha256"] == job["input"]["sha256"]
    assert report["output_sha256"] == job["artifacts"][0]["sha256"]


@pytest.mark.parametrize("mode", ["unknown", "parser_error"])
def test_missing_comparison_is_visible_without_losing_the_native_export(tmp_path, monkeypatch, mode):
    before = ORIGINAL
    if mode == "unknown":
        before = b"*SET_NODE_ADD\n" + row(101) + row(3, 4)
    else:
        def broken(*args):
            raise RuntimeError("untrusted diagnostic details")

        monkeypatch.setattr(export_order, "compare", broken)
    job = run(tmp_path, monkeypatch, before, NODE)
    assert job["set_order"]["status"] == "unverified" and "untrusted" not in str(job["warnings"])
    assert any("member order unverified" in row for row in job["warnings"])


@pytest.mark.parametrize("sets", [ORIGINAL, b""])
def test_no_false_change_warning_on_preserved_or_absent_sets(tmp_path, monkeypatch, sets):
    job = run(tmp_path, monkeypatch, sets, sets)
    assert not any("set" in str(value).lower() for value in job["warnings"])
    if sets:
        assert job["set_order"]["status"] == "unchanged"
    else:
        assert "set_order" not in job
