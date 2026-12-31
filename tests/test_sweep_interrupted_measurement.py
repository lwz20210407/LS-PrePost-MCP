"""Only complete measurements can be adopted after the parent exits without a receipt."""

import csv
from pathlib import Path

import pytest

from ls_prepost_mcp.automation import sweeps
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

MODEL = Path(__file__).resolve().parents[1] / "examples/native/part_sets/panels.k"


def snapshot(root):
    return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in root.rglob("*") if p.is_file()}


@pytest.mark.parametrize("old,new", [
    (b"11,53,", b'"1\r\n1",53,'),
    (b",2.0\r\n", b',"2.\r\n0"\r\n'),
    (b",2.0\r\n", b",2.0_0\r\n"),
])
def test_damaged_orphan_distance_is_terminal_and_other_cases_continue(tmp_path, monkeypatch, old, new):
    service = Service(Settings(tmp_path, allowed_roots=(MODEL.parent,)))
    cases = [dict(id=f"pair{i}", parameters=dict(start_id=11, end_id=i)) for i in (23, 53, 37)]
    request = dict(model=str(MODEL), backend="keyword", cases=cases)
    write = sweeps.atomic_json

    def interrupt(path, value):
        if path.name == "case.json" and path.parent.name == "c01":
            raise OSError("interrupted after second measurement")
        write(path, value)

    with monkeypatch.context() as patch:
        patch.setattr(sweeps, "atomic_json", interrupt)
        with pytest.raises(OSError, match="second measurement"):
            service.run_sweep(**request, max_cases=2)
    root, = service.jobs.root.iterdir()
    assert not (root / "c01/case.json").exists()
    damaged = root / "c01/distance.csv"
    raw = damaged.read_bytes()
    assert raw.count(old) == 1
    damaged.write_bytes(raw.replace(old, new))
    protected = snapshot(root / "c00") | snapshot(root / "c01")
    result = service.run_sweep(**request, resume_job_id=root.name)
    assert result["status"] == "partial" and result["data"]["counts"] == {"succeeded": 2, "failed": 1}
    orphan = result["data"]["cases"][1]
    assert orphan["status"] == "failed" and "Uncertain dispatch" in orphan["error"]
    assert "c01/distance.csv" in orphan["error"] and "artifact" not in orphan
    with (root / "summary.csv").open(encoding="utf8", newline="") as stream:
        first, failed, last = csv.DictReader(stream, strict=True)
    assert first["distance"] and last["distance"] and not failed["distance"] and not failed["artifact"]
    assert b"pair53" not in (root / "distance.svg").read_bytes()
    after = snapshot(root)
    assert all(after[p] == stamp for p, stamp in protected.items())
    assert service.run_sweep(**request, resume_job_id=root.name) == result
    assert snapshot(root) == after


def test_scl_numeric_readback_accepts_exponents_but_never_folds_a_quoted_line(tmp_path):
    # Read the CSV contract only. No native process is used here.
    path = tmp_path / "distance.csv"
    header = b"start_id,end_id,dx,dy,dz,distance\n"
    row = b"11,53,2.0e+00,0,-0.0,2.0e+00\n"
    args = (tmp_path, path, {"start_id": 11, "end_id": 53}, [2, 0, 0, 2])
    path.write_bytes(header + row)
    assert sweeps._measurement(*args, native=True)["values"]["distance"] == 2
    path.write_bytes(header + row.replace(b"11,53,", b'"1\n1",53,'))
    with pytest.raises(ValueError, match="distance.csv"):
        sweeps._measurement(*args, native=True)
