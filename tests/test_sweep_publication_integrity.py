"""A09. A later dispatch must not certify a damaged earlier result."""

import json
from pathlib import Path

import pytest

from ls_prepost_mcp.automation import sweeps
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

MODEL = Path(__file__).resolve().parents[1] / "examples/native/part_sets/panels.k"


def snapshot(paths):
    return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in paths}


@pytest.mark.parametrize("filename,corruption", [
    ("case.json", b"{}"),
    ("distance.csv", b"damaged\n"),
    ("distance.csv", b"\xff"),
    ("distance.csv", b'"broken quoted field'),
    ("distance.csv", b"start_id,end_id,dx,dy,dz,distance\n11,37,1,1,0\n"),
    ("distance.csv", b"start_id,end_id,dx,dy,dz,distance\n11,37,private-value,1,0,1\n"),
    ("distance.csv", b"start_id,end_id,dx,dy,dz,distance\n11,37,1,1,0,NaN\n"),
])
def test_resume_identifies_the_case_and_bad_file_before_new_dispatch(tmp_path, filename, corruption):
    service = Service(Settings(tmp_path, allowed_roots=(MODEL.parent,)))
    args = dict(model=str(MODEL), backend="keyword",
                cases=[dict(id=f"N{i}", parameters=dict(start_id=11, end_id=i)) for i in (23, 37, 41)])
    first = service.run_sweep(**args, max_cases=2)
    root = Path(first["data"]["directory"])
    target = root / "c01" / filename
    original = target.read_bytes()
    target.write_bytes(corruption)
    frozen = snapshot(p for p in root.rglob("*") if p.is_file())
    with pytest.raises(ValueError) as info:
        service.run_sweep(**args, resume_job_id=first["job_id"])
    message = str(info.value)
    assert "N37" in message and f"c01/{filename}" in message
    assert "private-value" not in message and str(root) not in message
    assert not (root / "c02").exists() and snapshot(frozen) == frozen
    target.write_bytes(original)
    result = service.run_sweep(**args, resume_job_id=first["job_id"])
    assert result["data"]["counts"] == {"succeeded": 3}


@pytest.mark.parametrize("target", ["distance.csv", "case.json", "reformatted", "removed"])
def test_changed_previously_published_case_blocks_publication_until_restored(tmp_path, monkeypatch, target):
    service = Service(Settings(tmp_path, allowed_roots=(MODEL.parent,)))
    args = dict(model=str(MODEL), workers=1, backend="keyword",
                cases=[dict(id=f"N{i}", parameters=dict(start_id=11, end_id=i)) for i in (23, 37, 41)])
    first = service.run_sweep(**args, max_cases=1)
    root = Path(first["data"]["directory"])
    args.update(resume_job_id=first["job_id"])
    publication = snapshot(root / name for name in ("job.json", "summary.csv", "distance.svg"))
    damaged = root / "c00" / ("distance.csv" if target == "distance.csv" else "case.json")
    original = damaged.read_bytes()
    dispatch = sweeps._case
    calls = []

    def corrupt_after_restore(*args, **kwargs):
        assert not kwargs.get("recover")
        calls.append(args[5])
        if args[5] == 1:
            if target == "removed":
                damaged.unlink()
            elif target == "reformatted":
                damaged.write_bytes(original + b"\n")
            else:
                damaged.write_bytes(b"not a measurement or a receipt\n")
        return dispatch(*args, **kwargs)

    monkeypatch.setattr(sweeps, "_case", corrupt_after_restore)
    with pytest.raises(ValueError, match="before publication"):
        service.run_sweep(**args, max_cases=1)
    assert calls == [1] and snapshot(publication) == publication
    finished = snapshot(root / "c01" / name for name in ("case.json", "distance.csv"))
    assert json.loads(finished[root / "c01/case.json"][1])["status"] == "succeeded"
    assert (not damaged.exists()) if target == "removed" else damaged.read_bytes() != original
    for _ in range(2):
        with pytest.raises(ValueError):
            service.run_sweep(**args)
        assert calls == [1] and snapshot(publication) == publication and snapshot(finished) == finished
        assert not (root / "c02").exists()
    damaged.write_bytes(original)
    final = service.run_sweep(**args)
    assert calls == [1, 2] and final["data"]["counts"] == {"succeeded": 3}
    assert snapshot(finished) == finished and damaged.read_bytes() == original
    completed = snapshot([*publication, *root.glob("c??/case.json"), *root.glob("c??/distance.csv")])
    for _ in range(2):
        assert service.run_sweep(**args) == final
        assert calls == [1, 2] and snapshot(completed) == completed


def test_disappearing_first_receipt_is_not_implicitly_repaired_before_publication(tmp_path, monkeypatch):
    service = Service(Settings(tmp_path, allowed_roots=(MODEL.parent,)))
    args = dict(model=str(MODEL), backend="keyword",
                cases=[dict(id="N23", parameters=dict(start_id=11, end_id=23))])
    dispatch = sweeps._case

    def damage(*args, **kwargs):
        result = dispatch(*args, **kwargs)
        (args[1] / "c00/case.json").unlink()
        return result

    with monkeypatch.context() as patch:
        patch.setattr(sweeps, "_case", damage)
        with pytest.raises(ValueError, match="before publication"):
            service.run_sweep(**args)
    root, = service.jobs.root.iterdir()
    assert json.loads((root / "job.json").read_bytes())["status"] == "created"
    assert not (root / "c00/case.json").exists()
    assert not (root / "distance.svg").exists() and not (root / "summary.csv").exists()
    measurement = snapshot([root / "c00/distance.csv"])
    resumed = service.run_sweep(**args, resume_job_id=root.name)
    assert resumed["status"] == "succeeded" and snapshot(measurement) == measurement


def test_velocity_include_is_rechecked_before_the_summary_is_published(tmp_path, monkeypatch):
    pytest.importorskip("ansys.dyna.core")
    from tests.test_velocity_sweep import args, model, no_dispatch

    service, source = model(tmp_path, include="cards/impact.k", nested=True)
    initial = snapshot(source.parent.rglob("*.k"))
    request = args(source, [-100, -200])
    first = service.run_sweep(**request, max_cases=1)
    root = Path(first["data"]["directory"])
    request.update(resume_job_id=root.name)
    previous = snapshot(root / name for name in ("job.json", "summary.csv", "velocity.svg"))
    item = first["data"]["cases"][0]
    card = root / item["edited_file"]
    assert card.name == "impact.k" and card != root / item["artifact"]
    intact = card.read_bytes()
    dispatch = sweeps._case

    def corrupt_include(*args, **kwargs):
        assert args[5] == 1
        card.write_bytes(intact + b"$ unexpected change\n")
        return dispatch(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(sweeps, "_case", corrupt_include)
        with pytest.raises(ValueError, match="before publication"):
            service.run_sweep(**request)
    assert snapshot(previous) == previous and snapshot(initial) == initial
    monkeypatch.setattr(Service, "edit_keywords", no_dispatch)
    card.write_bytes(intact)
    saved = snapshot(root.glob("c??/jobs/*/deck/**/*.k"))
    assert len(saved) == 4
    for _ in range(2):
        assert service.run_sweep(**request)["status"] == "succeeded"
        assert snapshot(saved) == saved and snapshot(initial) == initial
