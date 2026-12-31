"""Recover only internally consistent, completed velocity edits after host interruption."""
import csv
import json
from pathlib import Path

import pytest

from ls_prepost_mcp.automation import sweeps
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.service import Service
from tests.test_velocity_sweep import args, identity, model, no_dispatch


def interrupt_second(service, request, monkeypatch):
    def stop(path, value):
        if path.name == "case.json" and path.parent.name == "c01":
            assert value["status"] == "succeeded"
            raise OSError("second deck saved, parent interrupted")
        atomic_json(path, value)

    with monkeypatch.context() as patch:
        patch.setattr(sweeps, "atomic_json", stop)
        with pytest.raises(OSError, match="parent interrupted"):
            service.run_sweep(**request, max_cases=2)
    root, = service.jobs.root.iterdir()
    assert (root / "c00/case.json").is_file() and not (root / "c01/case.json").exists()
    assert not (root / "c02").exists()
    child, = root.glob("c01/jobs/*/job.json")
    return root, child


def files_in(root):
    return {p: identity(p) for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize("issue", ["description", "edit", "modified_files", "main_flag", "target_flag"])
def test_contradictory_child_fails_in_isolation_and_no_deck_is_replayed(tmp_path, monkeypatch, issue):
    pytest.importorskip("ansys.dyna.core")
    service, source = model(tmp_path, nested=True)
    inputs = files_in(source.parent)
    request = args(source, [5, -600, 120])
    root, child = interrupt_second(service, request, monkeypatch)
    record = json.loads(child.read_bytes())
    result = record["result"]
    change, = result["data"]["changes"]
    assert change["description"] == "vz=-600.0" and change["edit"] == 0
    if issue == "description":
        change["description"] = "vz=120.0"
    elif issue == "edit":
        change["edit"] = 1
    elif issue == "modified_files":
        result["data"]["modified_files"] = [str(root / "inputs/main.k")]
    else:
        name = "main.k" if issue == "main_flag" else "mesh.k"
        item, = [a for a in result["artifacts"] if Path(a["path"]).name == name]
        item["metadata"]["modified"] = not item["metadata"]["modified"]
    atomic_json(child, record)
    original = files_in(root / "c00") | files_in(root / "c01")
    dispatches = []
    edit = Service.edit_keywords

    def trace(instance, *a, **kw):
        dispatches.append(instance.settings.workspace.name)
        return edit(instance, *a, **kw)

    monkeypatch.setattr(Service, "edit_keywords", trace)
    resumed = service.run_sweep(**request, resume_job_id=root.name)
    assert dispatches == ["c02"]
    assert resumed["status"] == "partial" and resumed["data"]["counts"] == {"succeeded": 2, "failed": 1}
    failed = resumed["data"]["cases"][1]
    assert failed["status"] == "failed" and "Uncertain dispatch" in failed["error"]
    assert "velocity" in failed["error"].lower() and "artifact" not in failed
    assert all(identity(p) == v for p, v in original.items()) and files_in(source.parent) == inputs
    with (root / "summary.csv").open(newline="", encoding="utf8") as stream:
        first, middle, last = csv.DictReader(stream)
    assert [float(row["written_vz"]) for row in (first, last)] == [5, 120]
    assert middle["status"] == "failed" and not middle["written_vz"] and not middle["artifact"]
    assert b"shot_1" not in (root / "velocity.svg").read_bytes()
    after = files_in(root)
    monkeypatch.setattr(Service, "edit_keywords", no_dispatch)
    assert service.run_sweep(**request, resume_job_id=root.name) == resumed
    assert files_in(root) == after


@pytest.mark.parametrize("nested", [False, True])
def test_identical_velocity_is_a_valid_completed_edit_without_byte_changes(tmp_path, monkeypatch, nested):
    pytest.importorskip("ansys.dyna.core")
    service, source = model(tmp_path, nested=nested)
    request = args(source, [0, -10.0])
    root, child = interrupt_second(service, request, monkeypatch)
    before = files_in(root / "c01")
    record = json.loads(child.read_bytes())["result"]
    assert record["data"]["modified_files"] == [] and record["data"]["diff"] == ""
    changed, = [a for a in record["artifacts"] if a["metadata"]["modified"]]
    expected = "mesh.k" if nested else "main.k"
    assert Path(changed["path"]).name == expected
    assert Path(changed["path"]).read_bytes() == (source.parent / expected).read_bytes()
    monkeypatch.setattr(Service, "edit_keywords", no_dispatch)
    response = service.run_sweep(**request, resume_job_id=root.name)
    assert response["status"] == "succeeded" and response["data"]["counts"] == {"succeeded": 2}
    assert response["data"]["cases"][1]["values"] == {"written_vz": -10.0}
    assert all(identity(p) == v for p, v in before.items())
