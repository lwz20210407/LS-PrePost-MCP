"""Hold the previous sweep checkpoint when the last read or an aggregate write fails."""

import json
from pathlib import Path

import pytest

from ls_prepost_mcp.automation import sweeps
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

MODEL = Path(__file__).resolve().parents[1] / "examples/native/part_sets/panels.k"


def saved(root, *names):
    return {name: ((root / name).stat().st_mtime_ns, (root / name).read_bytes()) for name in names}


def published(root):
    return saved(root, "summary.csv", "distance.svg", "job.json")


@pytest.fixture
def checkpoint(tmp_path):
    service = Service(Settings(tmp_path, allowed_roots=(MODEL.parent,)))
    cases = [dict(id=f"N{n}", parameters=dict(start_id=11, end_id=n)) for n in (23, 37, 41)]
    args = dict(model=str(MODEL), backend="keyword", cases=cases, max_cases=1)
    first = service.run_sweep(**args)
    args["resume_job_id"] = first["job_id"]
    return service, Path(first["data"]["directory"]), args


@pytest.mark.parametrize("file", ["c00/distance.csv", "c00/case.json", "model.k"])
@pytest.mark.parametrize("moment", ["plot", "write"])
def test_late_change_after_row_checks_does_not_publish(checkpoint, monkeypatch, file, moment):
    service, root, args = checkpoint
    before = published(root)
    target = root / file
    old = target.read_bytes()
    changed = False
    hook = "_plot" if moment == "plot" else "atomic_write"
    original = getattr(sweeps, hook)

    def alter(*a, **kw):
        nonlocal changed
        value = original(*a, **kw)
        if not changed and (moment == "plot" or a[0] == root / "summary.csv"):
            changed = True
            target.write_bytes(b"unexpected change\n")
        return value

    with monkeypatch.context() as patch:
        patch.setattr(sweeps, hook, alter)
        with pytest.raises(ValueError, match="before publication"):
            service.run_sweep(**args)
    assert changed and published(root) == before
    assert target.read_bytes() == b"unexpected change\n"
    completed = saved(root, "c01/distance.csv", "c01/case.json")
    target.write_bytes(old)
    assert service.run_sweep(**args)["status"] == "succeeded"
    assert saved(root, *completed) == completed


@pytest.mark.parametrize("filename", ["summary.csv", "distance.svg", "job.json"])
@pytest.mark.parametrize("after_replace", [False, True])
def test_interrupted_aggregate_preserves_old_or_complete_new_publication(
    checkpoint, monkeypatch, filename, after_replace,
):
    service, root, args = checkpoint
    before = published(root)
    hook = "atomic_json" if filename == "job.json" else "atomic_write"
    original = getattr(sweeps, hook)
    failed = False

    def fail_once(path, value):
        nonlocal failed
        if path == root / filename and not failed:
            failed = True
            if after_replace:
                original(path, value)
            raise OSError("interrupted aggregate")
        original(path, value)

    with monkeypatch.context() as patch:
        patch.setattr(sweeps, hook, fail_once)
        with pytest.raises(OSError, match="interrupted aggregate"):
            service.run_sweep(**args)
    if after_replace and filename == "job.json":
        manifest = json.loads((root / filename).read_bytes())
        assert manifest["data"]["counts"] == {"succeeded": 2, "pending": 1}
        assert all(sweeps._digest(Path(a["path"])) == a["sha256"] for a in manifest["artifacts"])
    else:
        assert published(root) == before
    completed = saved(root, "c01/distance.csv", "c01/case.json")
    assert service.run_sweep(**args)["status"] == "succeeded"
    assert saved(root, *completed) == completed


def test_first_attempt_does_not_leave_half_of_an_aggregate(checkpoint, monkeypatch):
    service, _, args = checkpoint
    args.pop("resume_job_id")
    write = sweeps.atomic_write
    paths = []

    def broken(path, value):
        if path.name == "distance.svg":
            paths.append(path.parent)
            raise OSError("interrupted chart")
        write(path, value)

    with monkeypatch.context() as patch:
        patch.setattr(sweeps, "atomic_write", broken)
        with pytest.raises(OSError, match="interrupted chart"):
            service.run_sweep(**args)
    root, = paths
    assert json.loads((root / "job.json").read_bytes())["status"] == "created"
    assert not (root / "summary.csv").exists() and not (root / "distance.svg").exists()
    initial = saved(root, "c00/case.json", "c00/distance.csv")
    service.run_sweep(**args, resume_job_id=root.name)
    assert saved(root, *initial) == initial


def test_rollback_does_not_overwrite_an_external_revision(checkpoint, monkeypatch):
    service, root, args = checkpoint
    before = saved(root, "job.json", "distance.svg")
    write = sweeps.atomic_write

    def interrupted(path, data):
        write(path, data)
        if path == root / "distance.svg" and data != before["distance.svg"][1]:
            (root / "summary.csv").write_bytes(b"external revision\n")
            raise OSError("external update")

    with monkeypatch.context() as patch:
        patch.setattr(sweeps, "atomic_write", interrupted)
        with pytest.raises(OSError, match="external update"):
            service.run_sweep(**args)
    assert saved(root, *before) == before
    assert (root / "summary.csv").read_bytes() == b"external revision\n"


def test_late_include_change_blocks_velocity_summary(tmp_path, monkeypatch):
    pytest.importorskip("ansys.dyna.core")
    from tests.test_velocity_sweep import args, model

    service, source = model(tmp_path, include="cards/impact.k", nested=True)
    request = args(source, [-100, -200])
    first = service.run_sweep(**request, max_cases=1)
    root = Path(first["data"]["directory"])
    before = saved(root, "summary.csv", "velocity.svg", "job.json")
    item = first["data"]["cases"][0]
    card = root / item["edited_file"]
    raw = card.read_bytes()
    plot = sweeps._plot

    def alter(*a, **kw):
        card.write_bytes(raw + b"$ changed\n")
        return plot(*a, **kw)

    with monkeypatch.context() as patch:
        patch.setattr(sweeps, "_plot", alter)
        with pytest.raises(ValueError, match="before publication"):
            service.run_sweep(**request, resume_job_id=root.name)
    assert saved(root, *before) == before and card.read_bytes() != raw
    card.write_bytes(raw)
    assert service.run_sweep(**request, resume_job_id=root.name)["status"] == "succeeded"
