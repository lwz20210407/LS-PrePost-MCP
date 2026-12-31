"""P06 explicit contact corrections always preserve an independent before copy."""

import asyncio
import hashlib
import json
from pathlib import Path

import pytest

from examples.workflows.engineering_request import call, connect
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.service import Service
from tests.test_contact_correction import penetration

MOVE = dict(op="correct_contact", part_id=2, translate=[0., 0., .6], tolerance=1e-10)


@pytest.mark.parametrize("fields", [
    dict(part_id=1), dict(part_id=True), dict(tolerance=None), dict(tolerance=-1),
    dict(tolerance=.6), dict(translate=[1, 2]), dict(translate=[False, 0, .6]),
    dict(translate=[float("nan"), 1, 1]), dict(translate=[0, 0, 0]),
    dict(native_contact=1), dict(native_contact="true"), dict(direction="x"),
])
def test_explicit_part_and_finite_move_required_before_edit_or_native_call(tmp_path, monkeypatch, fields):
    service = Service(Settings(tmp_path))
    path = penetration(tmp_path / "prepare")
    before = path.read_bytes()
    monkeypatch.setattr(service, "check_model", lambda *a, **k: pytest.fail("Invalid options reached check_model"))
    job = JobResult.model_validate(service.mesh_ops(str(path), [dict(MOVE, **fields)]))
    assert job.status == "failed" and not job.artifacts and path.read_bytes() == before


def test_cannot_combine_correction_with_another_edit(tmp_path):
    with pytest.raises(ValueError, match="only operation"):
        Service(Settings(tmp_path)).mesh_ops("model.k", [MOVE, MOVE])


def verify(job, model, before, clear, native=False):
    assert job.execution_accepted, job.error
    assert job.check_status == ("passed" if clear else "failed")
    data = job.data
    assert data["remaining_penetration"] is (not clear) and data["native_contact"] is native
    backup, candidate = (Path(data[key]) for key in ("backup", "main"))
    assert not backup.samefile(model) and not backup.samefile(candidate) and not candidate.samefile(model)
    assert before == backup.read_bytes() == model.read_bytes() != candidate.read_bytes()
    assert data["max_coordinate_error"] <= 1e-10 and data["moved_nodes"] == 27
    assert data["before"]["host_a_to_b"] == 9 and (data["after"]["host_a_to_b"] == 0) == clear
    for label, file, artifact in zip(("before", "after"), (backup, candidate), job.artifacts, strict=True):
        row = data[label]
        assert artifact.verification == "verified" and Path(artifact.path) == file
        assert artifact.sha256 == row["model_sha256"] == hashlib.sha256(file.read_bytes()).hexdigest()
        raw = Path(row["report"]).read_bytes()
        assert row["report_sha256"] == hashlib.sha256(raw).hexdigest()
        readback = JobResult.model_validate(json.loads(raw))
        assert readback.execution_accepted and readback.data["read_only"]
        if native:
            assert readback.data["contact_check"]["repair_performed"] is False
            assert row["native_count"] == (10 if label == "before" else 0)
    if native:
        assert len(set(data["before"]["native_jobs"] + data["after"]["native_jobs"])) == 3


async def exercise(work, profile, clear, executable=None):
    path = penetration(work / "prepare")
    raw = path.read_bytes()
    op = dict(MOVE, native_contact=bool(executable), translate=[0, 0, .6 if clear else .1])
    async with connect(work, profile, executable) as session:
        result = await call(session, profile, "mesh_ops", model=str(path), operations=[op])
        atomic_json(work / "report.json", result)
        verify(JobResult.model_validate(result), path, raw, clear, bool(executable))


@pytest.mark.parametrize("profile", ["full", "compact"])
@pytest.mark.parametrize("clear", [False, True])
def test_correction_requires_new_inspection_and_preserves_both_models(tmp_path, profile, clear):
    asyncio.run(exercise(tmp_path, profile, clear))


def test_corrupt_backup_stops_publication_even_after_edit(tmp_path, monkeypatch):
    path = penetration(tmp_path / "prepare")
    raw = path.read_bytes()
    service = Service(Settings(tmp_path))
    original = service._edit

    def interfere(operation, model, *args):
        outcome = original(operation, model, *args)
        assert Path(model).name == "before.k"
        Path(model).write_bytes(b"$ changed")
        return outcome

    monkeypatch.setattr(service, "_edit", interfere)
    job = JobResult.model_validate(service.mesh_ops(str(path), [MOVE]))
    assert job.status == "failed" and "backup changed" in job.error["message"]
    assert not job.artifacts and "main" not in job.data and path.read_bytes() == raw


@pytest.mark.native
def test_direct_contact_correction_native(pytestconfig):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("P06 requires --run-native")
    executable = pytestconfig.getoption("--native-executable")
    if not executable:
        unavailable = pytest.fail if pytestconfig.getoption("--native-strict") else pytest.skip
        unavailable("Use --native-executable")
    for profile in ("full", "compact"):
        folder = pytestconfig._native_root / ("move-" + profile)
        folder.mkdir()
        asyncio.run(exercise(folder, profile, True, Path(executable)))
