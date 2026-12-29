"""A09. Preserve the case failure alongside parameters without invalidating earlier checkpoints."""

import csv
import json
from pathlib import Path

import pytest

from ls_prepost_mcp.automation import sweeps
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.test_run_sweep_tool import DATA, request
from tests.test_velocity_sweep import args, identity, model, no_dispatch


def read_summary(base):
    with (base / "summary.csv").open(encoding="utf8", newline="") as stream:
        return list(csv.DictReader(stream, strict=True))


@pytest.mark.parametrize("recipe", ["distance", "velocity"])
def test_summary_retains_the_failure_next_to_the_requested_parameters(tmp_path, monkeypatch, recipe):
    if recipe == "distance":
        service = Service(Settings(tmp_path, allowed_roots=(DATA,)))
        study = request()
        study["cases"][1]["parameters"]["end_id"] = 11
    else:
        pytest.importorskip("ansys.dyna.core")
        service, source = model(tmp_path)
        study = args(source, [10, 20, 30])
        study["cases"][1]["parameters"]["part_id"] = 999
    initial = service.run_sweep(**study, max_cases=2)
    base = Path(initial["data"]["directory"])
    study["resume_job_id"] = base.name
    message = initial["data"]["cases"][1]["error"]
    rows = read_summary(base)
    assert [row["status"] for row in rows] == ["succeeded", "failed", "pending"]
    assert [row["error"] for row in rows] == ["", message, ""]
    assert all(rows[1][k] == str(v) for k, v in study["cases"][1]["parameters"].items())
    assert not rows[1]["artifact"] and not rows[2]["artifact"]
    final = service.run_sweep(**study)
    assert final["data"]["counts"] == {"succeeded": 2, "failed": 1}
    assert [row["error"] for row in read_summary(base)] == ["", message, ""]
    before = {p: identity(p) for p in base.rglob("*") if p.is_file()}
    monkeypatch.setattr(sweeps, "_case", no_dispatch)
    assert service.run_sweep(**study) == final
    assert all(identity(p) == v for p, v in before.items())
    summary = base / "summary.csv"
    summary.write_bytes(summary.read_bytes().replace(message.encode(), b"missing"))
    with pytest.raises(ValueError, match="summary.csv"):
        service.run_sweep(**study)


def test_csv_exception_with_commas_quotes_newlines_and_unicode_is_one_cell(tmp_path, monkeypatch):
    service = Service(Settings(tmp_path, allowed_roots=(DATA,)))
    text = '无法处理 "case, 1"\r\n=1+1'

    def broken(*a, **kw):
        raise ValueError(text)

    monkeypatch.setattr(sweeps, "_evaluate", broken)
    result = service.run_sweep(**request(1))
    row, = read_summary(Path(result["data"]["directory"]))
    assert row["error"] == f"ValueError: {text}" == result["data"]["cases"][0]["error"]


def test_pre_error_column_study_still_resumes_without_rewriting_existing_receipts(tmp_path, monkeypatch):
    service = Service(Settings(tmp_path, allowed_roots=(DATA,)))
    create = service.jobs.create

    def previous_format(action, plan):
        plan.pop("summary_schema", None)
        return create(action, plan)

    study = request(3)
    study["cases"][1]["parameters"]["end_id"] = 11
    with monkeypatch.context() as patch:
        patch.setattr(service.jobs, "create", previous_format)
        first = service.run_sweep(**study, max_cases=2)
    base = Path(first["data"]["directory"])
    assert "error" not in read_summary(base)[1]
    assert "summary_schema" not in json.loads((base / "job.json").read_bytes())["parameters"]
    previous = {p: identity(p) for p in base.glob("c??/case.json")}
    study["resume_job_id"] = base.name
    final = service.run_sweep(**study)
    assert final["data"]["counts"] == {"succeeded": 2, "failed": 1}
    assert all(identity(p) == v for p, v in previous.items())
    assert first["data"]["plan_sha256"] == final["data"]["plan_sha256"]
    assert "error" not in read_summary(base)[1]
    assert service.run_sweep(**study) == final


def test_unsupported_csv_version_is_not_adopted_from_a_checkpoint(tmp_path, monkeypatch):
    service = Service(Settings(tmp_path, allowed_roots=(DATA,)))
    first = service.run_sweep(**request(), max_cases=1)
    base = Path(first["data"]["directory"])
    manifest = json.loads((base / "job.json").read_bytes())
    assert manifest["parameters"]["summary_schema"] == 2
    manifest["parameters"]["summary_schema"] = 3
    sweeps.atomic_json(base / "job.json", manifest)
    monkeypatch.setattr(sweeps, "_case", no_dispatch)
    with pytest.raises(ValueError, match="inputs or engine changed"):
        service.run_sweep(**request(), resume_job_id=base.name)


def test_unsafely_prefixed_recovered_failure_is_displayed_as_text(tmp_path, monkeypatch):
    service = Service(Settings(tmp_path, allowed_roots=(DATA,)))

    def interrupted(path, data):
        if path.name == "case.json":
            sweeps_write(path, {**data, "error": "  =1+1"})
            raise OSError("stopped before first summary")
        sweeps_write(path, data)

    sweeps_write = sweeps.atomic_json
    study = request(1)
    study["cases"][0]["parameters"]["end_id"] = 11
    with monkeypatch.context() as patch:
        patch.setattr(sweeps, "atomic_json", interrupted)
        with pytest.raises(OSError, match="stopped"):
            service.run_sweep(**study)
    base, = service.jobs.root.iterdir()
    result = service.run_sweep(**study, resume_job_id=base.name)
    assert result["status"] == "failed"
    assert result["data"]["cases"][0]["error"] == "  =1+1"
    assert read_summary(base)[0]["error"] == "'  =1+1"
