"""A09. Bound outstanding work so a stop does not dispatch the rest of a sweep."""

import threading
from pathlib import Path

import pytest

from ls_prepost_mcp.automation import sweeps
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

MODEL = Path(__file__).parents[1] / "examples/native/part_sets/panels.k"


def request():
    return dict(model=str(MODEL), backend="keyword",
                cases=[dict(id=f"row{i}", parameters=dict(start_id=11, end_id=23)) for i in range(12)])


@pytest.mark.parametrize("workers", [1, 2, 4])
@pytest.mark.parametrize("already", [0, 3])
def test_stop_after_receipt_leaves_unclaimed_cases_pending_and_resumes_once(tmp_path, monkeypatch, workers, already):
    service = Service(Settings(tmp_path, allowed_roots=(MODEL.parent,)))
    parameters = request()
    if already:
        first = service.run_sweep(**parameters, workers=1, max_cases=already)
        parameters["resume_job_id"] = first["job_id"]
    execute = sweeps._case
    started = []
    first_wave = threading.Barrier(workers, timeout=15)

    def stop(*args, **kwargs):
        index = args[-1]
        started.append(index)
        value = execute(*args, **kwargs)
        if index < already + workers:
            first_wave.wait()
            raise KeyboardInterrupt("controlled stop after receipt")
        return value

    with monkeypatch.context() as patch:
        patch.setattr(sweeps, "_case", stop)
        with pytest.raises(KeyboardInterrupt, match="controlled stop"):
            service.run_sweep(**parameters, workers=workers)
    root, = service.jobs.root.iterdir()
    assert sorted(started) == list(range(already, already + workers))
    assert {p.name for p in root.glob("c[0-9][0-9]")} == {f"c{i:02}" for i in range(already + workers)}
    receipts = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in root.glob("c*/case.json")}
    assert len(receipts) == already + workers
    resumed = []

    def track(*args, **kwargs):
        resumed.append(args[-1])
        return execute(*args, **kwargs)

    monkeypatch.setattr(sweeps, "_case", track)
    parameters["resume_job_id"] = root.name
    final = service.run_sweep(**parameters, workers=workers)
    assert final["status"] == "succeeded"
    assert sorted(resumed) == list(range(already + workers, 12))
    assert all((p.stat().st_mtime_ns, p.read_bytes()) == state for p, state in receipts.items())
    assert service.run_sweep(**parameters, workers=workers) == final
    assert sorted(resumed) == list(range(already + workers, 12))


def test_caller_interrupt_drains_started_writes_without_queueing_remaining_cases(tmp_path, monkeypatch):
    service = Service(Settings(tmp_path, allowed_roots=(MODEL.parent,)))
    started = threading.Barrier(3, timeout=15)
    execute = sweeps._case
    dispatched = []

    def worker(*args, **kwargs):
        dispatched.append(args[-1])
        started.wait()
        return execute(*args, **kwargs)

    def stop_on_caller(active, **kwargs):
        assert threading.current_thread() is threading.main_thread()
        assert len(active) == 2
        started.wait()
        raise KeyboardInterrupt("controlled caller stop")

    with monkeypatch.context() as patch:
        patch.setattr(sweeps, "_case", worker)
        patch.setattr(sweeps, "wait", stop_on_caller)
        with pytest.raises(KeyboardInterrupt, match="controlled caller stop"):
            service.run_sweep(**request(), workers=2)
    root, = service.jobs.root.iterdir()
    assert sorted(dispatched) == [0, 1]
    assert sorted(p.parent.name for p in root.glob("c*/case.json")) == ["c00", "c01"]
    assert not (root / "summary.csv").exists()
    resumed = service.run_sweep(**request(), workers=2, max_cases=1, resume_job_id=root.name)
    assert resumed["data"]["counts"] == {"succeeded": 3, "pending": 9}
