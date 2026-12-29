"""Reject a damaged sweep aggregate without rejecting a real interrupted publication."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from ls_prepost_mcp.automation import sweeps
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "examples/native/part_sets/panels.k"


def snapshot(root):
    return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in root.rglob("*") if p.is_file()}


def study(work):
    service = Service(Settings(work, allowed_roots=(MODEL.parent,)))
    cases = [dict(id=f"pair{i}", parameters=dict(start_id=11, end_id=i)) for i in (23, 53, 37)]
    return service, dict(model=str(MODEL), backend="keyword", cases=cases)


@pytest.mark.parametrize("bad", [
    "csv", "svg", "missing", "claimed_sha", "missing_entry", "path", "edited_pair",
])
def test_resume_checks_previous_publication_before_dispatch(tmp_path, bad):
    service, request = study(tmp_path)
    first = service.run_sweep(**request, max_cases=1)
    root = Path(first["data"]["directory"])
    request["resume_job_id"] = root.name
    previous = snapshot(root)
    summary, chart, checkpoint = (root / name for name in ("summary.csv", "distance.svg", "job.json"))
    if bad in ("csv", "edited_pair"):
        summary.write_bytes(summary.read_bytes().replace(b",succeeded,", b",withdrawn,"))
    if bad == "svg":
        chart.write_bytes(chart.read_bytes().replace(b"Node distance", b"External data"))
    if bad == "missing":
        chart.unlink()
    if bad in ("claimed_sha", "missing_entry", "path", "edited_pair"):
        manifest = json.loads(checkpoint.read_bytes())
        ledger = manifest["artifacts"]
        if bad == "claimed_sha":
            ledger[0]["sha256"] = "0" * 64
        elif bad == "missing_entry":
            ledger.pop()
        elif bad == "path":
            ledger[0]["path"] = str(root / "c00/distance.csv")
        else:
            ledger[0]["sha256"] = hashlib.sha256(summary.read_bytes()).hexdigest()
            ledger[0]["size_bytes"] = summary.stat().st_size
        checkpoint.write_bytes(json.dumps(manifest).encode())
    damaged = snapshot(root)
    assert damaged != previous
    with pytest.raises(ValueError, match="aggregate|summary.csv|distance.svg"):
        service.run_sweep(**request)
    assert snapshot(root) == damaged and not (root / "c01").exists()

    for path in (summary, chart, checkpoint):
        path.write_bytes(previous[path][1])
    done = service.run_sweep(**request)
    assert done["status"] == "succeeded"
    saved = snapshot(root)
    assert all(saved[p] == stamp for p, stamp in previous.items() if p.parent.name == "c00")
    assert service.run_sweep(**request) == done and snapshot(root) == saved


INTERRUPT = """
import json, os, sys
from pathlib import Path
from ls_prepost_mcp.automation import sweeps
from ls_prepost_mcp.service import Service
from ls_prepost_mcp.config import Settings

request = json.load(sys.stdin)
service = Service(Settings(Path(sys.argv[1]), allowed_roots=(Path(request["model"]).parent,)))
write = sweeps.atomic_write

def interrupt(path, data):
    write(path, data)
    if path.name == sys.argv[2]:
        os._exit(79)

record = sweeps.atomic_json

def new_receipt(path, data):
    record(path, data)
    if path.name == sys.argv[2] == "case.json":
        os._exit(79)

sweeps.atomic_json = new_receipt

sweeps.atomic_write = interrupt
service.run_sweep(**request, max_cases=1)
"""


@pytest.mark.parametrize("already_published,after", [
    (False, "summary.csv"), (True, "summary.csv"), (True, "distance.svg"),
])
def test_process_exit_between_aggregate_and_manifest_keeps_valid_work(tmp_path, already_published, after):
    service, request = study(tmp_path)
    if already_published:
        first = service.run_sweep(**request, max_cases=1)
        request["resume_job_id"] = first["job_id"]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, (ROOT / "src", ROOT))))
    def cut(name):
        child = subprocess.run(
            [sys.executable, "-B", "-c", INTERRUPT, str(tmp_path), name], env=env,
            input=json.dumps(request), capture_output=True, text=True, timeout=90, cwd=tmp_path,
        )
        assert child.returncode == 79, child.stderr

    cut(after)
    root, = service.jobs.root.iterdir()
    old = json.loads((root / "job.json").read_bytes())
    assert old["status"] == ("partial" if already_published else "created")
    assert (root / after).is_file()
    protected = {p: stamp for p, stamp in snapshot(root).items() if p.parent.name in ("c00", "c01")}
    assert len(protected) == (4 if already_published else 2)
    request["resume_job_id"] = root.name
    if after == "summary.csv":
        # Another power loss after a newer receipt must not make the first
        # interrupted, valid CSV look like an unrelated replacement.
        cut("case.json")
        next_case = root / ("c02" if already_published else "c01")
        assert (next_case / "case.json").is_file()
        protected.update(snapshot(next_case))
    done = service.run_sweep(**request)
    assert done["status"] == "succeeded"
    final = snapshot(root)
    assert all(final[p] == stamp for p, stamp in protected.items())
    assert all(hashlib.sha256(Path(a["path"]).read_bytes()).hexdigest() == a["sha256"] for a in done["artifacts"])
    assert service.run_sweep(**request) == done and snapshot(root) == final


def test_external_edit_during_dispatch_is_preserved_on_failure(tmp_path, monkeypatch):
    service, request = study(tmp_path)
    first = service.run_sweep(**request, max_cases=1)
    root = Path(first["data"]["directory"])
    request["resume_job_id"] = root.name
    csv = root / "summary.csv"
    prior = snapshot(root)
    run = sweeps._case

    def edit(*args, **kwargs):
        result = run(*args, **kwargs)
        csv.write_bytes(b"engineer revision\n")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(sweeps, "_case", edit)
        with pytest.raises(ValueError, match="summary.csv"):
            service.run_sweep(**request, max_cases=1)
    after = snapshot(root)
    assert csv.read_bytes() == b"engineer revision\n"
    assert all(after[p] == stamp for p, stamp in prior.items() if p != csv)
    done = snapshot(root / "c01")
    csv.write_bytes(prior[csv][1])
    assert service.run_sweep(**request)["status"] == "succeeded"
    assert snapshot(root / "c01") == done
