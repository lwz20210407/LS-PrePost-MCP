"""Exercise the embedded reopen failure and its propagation through save_model."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from ls_prepost_mcp import embedded
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service


@pytest.mark.parametrize("failure", ["zero", "unavailable"])
def test_failed_raw_reopen_reports_what_was_observed(tmp_path, monkeypatch, failure):
    exe = tmp_path / "lsprepost4.13.exe"
    exe.touch()
    main = tmp_path / "part.k"
    original = b"*KEYWORD\n*NODE\n10,0,0,0\n11,1,0,0\n*END\n"
    main.write_bytes(original)
    service = Service(Settings(tmp_path / "work", exe, (tmp_path,)))
    calls = []

    def get_data(name):
        assert name == "num_nodes"
        if failure == "unavailable":
            raise RuntimeError("DataCenter could not read counters")
        return 0

    def execute(executable, cfile, directory, **kwargs):
        request = directory / "request.json"
        response = directory / "response.json"
        raw = json.loads(request.read_bytes())
        calls.append(raw)
        if not raw.get("raw_keyword_tree"):
            data = {"counts": {"nodes": 2, "elements": 0}, "part_ids": []}
            response.write_text(json.dumps({"job_id": directory.name, "ok": True, "data": data}), encoding="utf8")
        else:
            with monkeypatch.context() as local:
                local.chdir(directory)
                local.setitem(sys.modules, "LsPrePost", SimpleNamespace(execute_command=lambda *a: None))
                local.setitem(sys.modules, "DataCenter", SimpleNamespace(get_data=get_data))
                embedded.run(str(request), str(response))
            assert not json.loads(response.read_bytes())["ok"]
        return JobResult(operation=kwargs["operation"], job_id=directory.name, status="unverified",
                         data={"returncode": 0, "timed_out": False})

    monkeypatch.setattr("ls_prepost_mcp.service.run_batch", execute)
    result = service.save_model(str(main))
    assert len(calls) == 2 and calls[1]["raw_keyword_tree"] is True
    assert result["status"] == "failed" and not result["artifacts"]
    assert main.read_bytes() == original
    data = result["data"]
    observed = data["observations"]["after_reopen"]
    assert observed["status"] == "failed" and observed["job_id"] == calls[1]["job_id"]
    assert data["expected"]["counts"] == {"nodes": 2, "elements": 0}
    if failure == "zero":
        assert "nonempty" in result["error"]["message"]
        assert observed["counts"] == {"nodes": 0}
        assert Path(observed["input_open"]["resolved_main"]) == Path(calls[1]["model"])
        assert data["differences"] == [{"phase": "after_reopen", "field": "nodes", "expected": 2, "actual": 0}]
    else:
        assert "could not read counters" in result["error"]["message"]
        assert observed["counts"] is None
        assert data["differences"] == [{"phase": "after_reopen", "field": "native_inspection",
                                        "reason": "DataCenter could not read counters"}]
    assert json.loads((service.jobs.root / result["job_id"] / "job.json").read_bytes())["result"] == result
