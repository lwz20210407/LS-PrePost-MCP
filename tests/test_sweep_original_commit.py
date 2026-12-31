"""A09. A changed original source must not be published after diagnostics are generated."""

from pathlib import Path

import pytest

from ls_prepost_mcp.automation import sweeps
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

PANELS = Path(__file__).resolve().parents[1] / "examples/native/part_sets/panels.k"


def _study(tmp_path, source):
    if source == "nodes":
        path = tmp_path / "plates.k"
        path.write_bytes(PANELS.read_bytes())
        cases = [dict(id=f"N{n}", parameters=dict(start_id=11, end_id=n)) for n in (23, 37)]
        return Service(Settings(tmp_path)), dict(model=str(path), backend="keyword", cases=cases), path, "distance.svg"

    pytest.importorskip("ansys.dyna.core")
    from tests.test_velocity_sweep import args, model

    service, path = model(tmp_path, include="cards/impact.k", nested=True)
    target = path if source == "main" else path.parent / "cards/impact.k"
    return service, args(path, [-100, -200]), target, "velocity.svg"


def _identity(root, *names):
    return {name: ((root / name).stat().st_mtime_ns, (root / name).read_bytes()) for name in names}


def _changed(raw, source):
    replacements = {"nodes": (b"11,-1,0,2", b"11,-8,0,2"),
                    "main": (b"Projectile", b"projectile"), "include": (b"-10.0", b"-12.5")}
    changed = raw.replace(*replacements[source])
    assert len(changed) == len(raw) and changed != raw
    return changed


@pytest.mark.parametrize("source", ["nodes", "main", "include"])
@pytest.mark.parametrize("moment", ["plot", "write"])
@pytest.mark.parametrize("resume", [False, True])
def test_late_source_change_preserves_checkpoint_and_recovers_without_replay(tmp_path, monkeypatch, source, moment, resume):
    service, request, target, chart = _study(tmp_path, source)
    raw = target.read_bytes()
    before = {}
    if resume:
        first = service.run_sweep(**request, workers=1, max_cases=1)
        root = Path(first["data"]["directory"])
        request["resume_job_id"] = first["job_id"]
        before = _identity(root, "summary.csv", chart, "job.json", "c00/case.json")
    original = sweeps._plot if moment == "plot" else sweeps.atomic_write
    changed = _changed(raw, source)

    def alter(*args, **kwargs):
        result = original(*args, **kwargs)
        if moment == "plot":
            trigger = all(row["status"] == "succeeded" for row in args[0])
        else:
            trigger = args[0].name == chart
        if trigger and target.read_bytes() == raw:
            if not resume:
                study, = service.jobs.root.iterdir()
                before.update(_identity(study, "job.json"))
            target.write_bytes(changed)
        return result

    with monkeypatch.context() as patch:
        patch.setattr(sweeps, "_plot" if moment == "plot" else "atomic_write", alter)
        with pytest.raises(ValueError, match="before publication") as error:
            service.run_sweep(**request, workers=1)
    assert target.name in str(error.value)
    assert target.read_bytes() == changed
    root, = service.jobs.root.iterdir()
    if not resume:
        assert not (root / chart).exists() and not (root / "summary.csv").exists()
        request["resume_job_id"] = root.name
    assert before and _identity(root, *before) == before
    completed = _identity(root, "c00/case.json", "c01/case.json")
    target.write_bytes(raw)

    def no_new_case(*args, **kwargs):
        pytest.fail("A completed receipt was resubmitted")

    monkeypatch.setattr(sweeps, "_case", no_new_case)
    recovered = service.run_sweep(**request, workers=1)
    assert recovered["status"] == "succeeded" and recovered["data"]["counts"] == {"succeeded": 2}
    assert _identity(root, *completed) == completed
    assert target.read_bytes() == raw


@pytest.mark.parametrize("resume", [False, True])
def test_disappearing_original_never_rolls_back_an_external_revision(tmp_path, monkeypatch, resume):
    service, request, target, chart = _study(tmp_path, "nodes")
    before = {}
    if resume:
        first = service.run_sweep(**request, workers=1, max_cases=1)
        root = Path(first["data"]["directory"])
        request["resume_job_id"] = first["job_id"]
        before = _identity(root, chart, "job.json", "c00/case.json")
    original = sweeps.atomic_write
    external = b"external revision\n"

    def alter(path, content):
        original(path, content)
        if path.name == chart and target.exists():
            if not resume:
                before.update(_identity(path.parent, "job.json"))
            target.rename(target.with_suffix(".bak"))
            (path.parent / "summary.csv").write_bytes(external)

    monkeypatch.setattr(sweeps, "atomic_write", alter)
    with pytest.raises(ValueError, match="before publication"):
        service.run_sweep(**request, workers=1)
    root, = service.jobs.root.iterdir()
    assert (root / "summary.csv").read_bytes() == external
    assert target.with_suffix(".bak").read_bytes() == PANELS.read_bytes() and not target.exists()
    assert before and _identity(root, *before) == before
    if not resume:
        assert not (root / chart).exists()
