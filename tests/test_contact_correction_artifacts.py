"""A reversible contact correction publishes an unambiguous, verified pair."""
import hashlib
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service
from tests.test_contact_correction import penetration
from tests.test_explicit_contact_correction import MOVE

pytest.importorskip("ansys.dyna.core")


def _run(service, source, step=0.6):
    edit = dict(MOVE, translate=[0, 0, step], native_contact=False)
    return JobResult.model_validate(service.mesh_ops(str(source), [edit]))


@pytest.mark.parametrize("step", [0.1, 0.6])
def test_before_and_after_are_verified_independent_artifacts(tmp_path, step, monkeypatch):
    service = Service(Settings(tmp_path))
    source = penetration(tmp_path / "prepare")
    raw = source.read_bytes()
    original = service.check_model
    inspected = []

    def observe(model, **kwargs):
        inspected.append(Path(model))
        return original(model, **kwargs)

    monkeypatch.setattr(service, "check_model", observe)
    job = _run(service, source, step)
    assert job.execution_accepted, job.error
    assert job.data["remaining_penetration"] is (step == 0.1)
    folder = service.jobs.root / job.job_id
    before, after = job.artifacts
    assert Path(before.path) == Path(job.data["backup"]) == folder / "before.k"
    assert Path(after.path) == Path(job.data["main"]) == folder / "after.k"
    assert before.metadata["role"] == "before" and after.metadata["role"] == "after"
    assert inspected == [Path(before.path), Path(after.path)]
    edit_folder = service.jobs.root / job.data["edit_job"]
    nested = edit_folder / "deck" / "before.k"
    assert nested.read_bytes() == Path(after.path).read_bytes() != raw
    assert source.read_bytes() == Path(before.path).read_bytes() == raw
    assert not nested.samefile(after.path)
    for role, artifact in zip(("before", "after"), job.artifacts, strict=True):
        data = Path(artifact.path).read_bytes()
        assert artifact.verification == "verified" and artifact.size_bytes == len(data)
        assert hashlib.sha256(data).hexdigest() == artifact.sha256 == job.data[role]["model_sha256"]
        report = Path(job.data[role]["report"]).read_bytes()
        assert hashlib.sha256(report).hexdigest() == job.data[role]["report_sha256"]


@pytest.mark.parametrize("fault", ["occupied", "edited", "reported"])
def test_replaced_output_does_not_publish_a_verified_after_file(tmp_path, monkeypatch, fault):
    service = Service(Settings(tmp_path))
    source = penetration(tmp_path / "prepare")
    raw = source.read_bytes()
    original = service.check_model
    inspected = []

    def interfere(model, **kwargs):
        result = original(model, **kwargs)
        path = Path(model)
        inspected.append(path)
        if len(inspected) == 1 and fault == "occupied":
            (path.parent / "after.k").write_bytes(b"keep this file")
        if len(inspected) == 2 and fault == "edited":
            child, = [p for p in service.jobs.root.glob("*/deck/before.k") if p.is_file()]
            child.write_bytes(b"modified child")
        if len(inspected) == 2 and fault == "reported":
            path.write_bytes(b"modified output")
        return result

    monkeypatch.setattr(service, "check_model", interfere)
    job = _run(service, source)
    assert job.status == "failed" and job.error
    assert not job.artifacts and "main" not in job.data
    assert source.read_bytes() == Path(job.data["backup"]).read_bytes() == raw
    if fault == "occupied":
        assert len(inspected) == 1
        assert (inspected[0].parent / "after.k").read_bytes() == b"keep this file"
    else:
        assert len(inspected) == 2
