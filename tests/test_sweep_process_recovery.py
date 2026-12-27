"""A09. Exercise the kernel lock and recovery across a real host process exit."""

import csv
import hashlib
import json
import math
import os
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

from ls_prepost_mcp.automation import sweeps
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "examples/native/part_sets/panels.k"

# The subprocess owns its workspace and never starts a solver or a native session.
CHILD = """
import json
import os
import sys
from pathlib import Path
from ls_prepost_mcp.automation import sweeps
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

request = json.load(sys.stdin)
service = Service(Settings(Path(sys.argv[1]), allowed_roots=(Path(request["model"]).parent,)))
write = sweeps.atomic_json

def interrupt(path, data):
    if path.name == "case.json" and path.parent.name == "c02":
        if data["status"] == "succeeded" and (path.parent / "distance.csv").is_file():
            os._exit(77)
        raise RuntimeError("Expected a verified measurement before interruption")
    write(path, data)

sweeps.atomic_json = interrupt
service.run_sweep(**request)
"""


def identity(path):
    return path.stat().st_mtime_ns, hashlib.sha256(path.read_bytes()).hexdigest()


def test_real_process_exit_after_measurement_and_fifty_case_resume(tmp_path, monkeypatch):
    cases = [dict(id=f"row{i:02}", parameters=dict(start_id=11, end_id=(23, 37, 53)[i % 3])) for i in range(50)]
    cases[17]["parameters"]["end_id"] = 999
    request = dict(model=str(MODEL), cases=cases, backend="keyword", workers=1)
    source = identity(MODEL)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, (ROOT / "src", ROOT))))
    proc = subprocess.run(
        [sys.executable, "-B", "-c", CHILD, str(tmp_path)], env=env, cwd=tmp_path,
        input=json.dumps(request), capture_output=True, text=True, timeout=90,
    )
    assert proc.returncode == 77, proc.stderr
    service = Service(Settings(tmp_path, allowed_roots=(MODEL.parent,)))
    job, = service.jobs.root.iterdir()
    assert {p.name for p in job.glob("c[0-9][0-9]")} == {"c00", "c01", "c02"}
    assert not (job / "c02/case.json").exists()
    saved = {p: identity(p) for p in job.glob("c??/*") if p.is_file()}
    assert len([p for p in saved if p.name == "case.json"]) == 2
    assert len([p for p in saved if p.name == "distance.csv"]) == 3
    calls = []
    dispatch = sweeps._case

    def traced(service, directory, plan, nodes, template, index, *, recover=False):
        calls.append((index, recover))
        return dispatch(service, directory, plan, nodes, template, index, recover=recover)

    monkeypatch.setattr(sweeps, "_case", traced)
    result = service.run_sweep(**request, resume_job_id=job.name)
    assert result["status"] == "partial"
    assert result["data"]["counts"] == {"succeeded": 49, "failed": 1}
    assert calls == [(2, True)] + [(i, False) for i in range(3, 50)]
    assert all(identity(p) == before for p, before in saved.items())
    assert identity(MODEL) == source
    with (job / "summary.csv").open(encoding="utf8", newline="") as f:
        rows = list(csv.DictReader(f, strict=True))
    assert [r["id"] for r in rows] == [c["id"] for c in cases]
    for i, row in enumerate(rows):
        assert row["plan_sha256"] == result["data"]["plan_sha256"]
        if i == 17:
            assert row["status"] == "failed" and not row["distance"]
        else:
            assert row["status"] == "succeeded"
            assert math.isclose(float(row["distance"]), (1, math.sqrt(2), 2)[i % 3])
            assert identity(job / row["artifact"])[1] == row["sha256"]
    assert len(ElementTree.parse(job / "distance.svg").findall(".//{*}circle")) == 49
    calls.clear()
    assert service.run_sweep(**request, resume_job_id=job.name) == result
    assert not calls
