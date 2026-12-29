"""Verify both sides of a contact before publishing a correction."""
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from ls_prepost_mcp.automation import contact_check, contact_correction
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.service import Service
from tests.test_contact_correction import penetration
from tests.test_explicit_contact_correction import MOVE


def boxes(path):
    lines = ["*KEYWORD", "*NODE"]
    corners = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0),
               (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
    for idx, (x, y, z) in enumerate(corners, 1):
        lines.append(f"{idx:8}{.2 + .6*x:16.6f}{.2 + .6*y:16.6f}{float(z):16.6f}")
        lines.append(f"{idx+8:8}{.3 + x:16.6f}{float(y):16.6f}{.5 + z:16.6f}")
    lines += ["*ELEMENT_SOLID"]
    for pid in (1, 2):
        lines.append(f"{pid:8}{pid:8}" + "".join(f"{pid*8-i:8}" for i in reversed(range(8))))
    for pid in (1, 2):
        lines += ["*PART", f"body {pid}", f"{pid:10}{1:10}{1:10}"]
    lines += ["*SECTION_SOLID", f"{1:10}{1:10}", "*MAT_ELASTIC",
              f"{1:10}{7.8e-9:10}{210000.:10}{.3:10}", "*CONTACT_AUTOMATIC_SURFACE_TO_SURFACE",
              f"{2:10}{1:10}{3:10}{3:10}", f"{.1:10}", "*END"]
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    return path


def test_reverse_only_penetration_does_not_pass_after_translation(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    path = boxes(tmp_path / "reverse.k")
    original = path.read_bytes()
    service = Service(Settings(tmp_path))
    op = dict(MOVE, translate=[-.3, 0., 0.])
    job = JobResult.model_validate(service.mesh_ops(str(path), [op]))
    assert job.execution_accepted, job.error
    assert job.check_status == "failed" and job.data["remaining_penetration"] is True
    for stage, n in (("before", 2), ("after", 4)):
        row = job.data[stage]
        assert row["host_a_to_b"] == 0 and row["host_b_to_a"] == n
        assert row["directions"]["b_to_a"]["max_depth"] > 0
    assert path.read_bytes() == Path(job.data["backup"]).read_bytes() == original


@pytest.mark.parametrize("dz", [17., 500.])
def test_outside_nodes_require_a_separation_proof(tmp_path, dz):
    path = penetration(tmp_path / "prepare")
    job = JobResult.model_validate(Service(Settings(tmp_path)).mesh_ops(str(path), [dict(MOVE, translate=[0, 0, dz])]))
    assert job.execution_accepted, job.error
    assert job.check_status == "passed" and job.data["remaining_penetration"] is False
    for entry in job.data["after"]["directions"].values():
        assert entry["count"] == 0 and entry["searched"] + entry["outside"] == entry["total"] > 0


def test_unavailable_forward_geometry_is_not_a_clean_result(tmp_path, monkeypatch):
    path = penetration(tmp_path / "prepare")
    service = Service(Settings(tmp_path))
    original = service.check_model

    def incomplete(*args, **kwargs):
        reply = original(*args, **kwargs)
        report = reply["data"]["contact_geometry"]
        report["coverage"]["complete"] = False
        report.update(evaluated=[], not_checked=[dict(reason="unreadable surface")])
        return reply

    monkeypatch.setattr(service, "check_model", incomplete)
    job = JobResult.model_validate(service.mesh_ops(str(path), [MOVE]))
    assert job.status == "failed" and not job.artifacts and "main" not in job.data
    assert job.error["message"] == "Contact geometry was not evaluated"


def test_verify_the_whole_native_dump_even_when_only_one_hundred_rows_are_inline(tmp_path):
    count = contact_check.INLINE + 1
    service = Service(Settings(tmp_path))
    folder = service.jobs.root / ("a"*32)
    folder.mkdir(parents=True)
    dump = folder / contact_check.REPORT
    raw = "".join(f"{i} 0.000000 0.000000 0.125000\n" for i in range(1, count+1)).encode()
    dump.write_bytes(raw)
    path = tmp_path / "solids.k"
    rows = ["*KEYWORD", "*NODE"]
    rows.extend(f"{nid},0,0,{nid}" for nid in range(1, 113))
    rows.append("*ELEMENT_SOLID")
    for eid in range(1, 15):
        pid = 2 if eid <= 12 else 1
        nodes = range(eid * 8 - 7, eid * 8 + 1)
        rows.append(",".join(map(str, (eid, pid, *nodes))))
    rows.extend(["*CONTACT_AUTOMATIC_SURFACE_TO_SURFACE", "2,1,3,3", "0.1", "*END"])
    path.write_text("\n".join(rows) + "\n", encoding="ascii")
    deck = KeywordDeck.load(path, max_references=0)
    receipt = dict(job_id=folder.name, count=count, max_depth=.125)
    rows = [dict(node=i, vector=[0., 0., .125], side="A" if i <= 96 else "B", depth=.125)
            for i in range(1, count+1)]
    report = dict(native_count=count, nodes=rows[:100], nodes_truncated=True, max_depth=.125,
                  passes=[{}, receipt], side_counts=dict(A=96, B=5))
    artifact = SimpleNamespace(path=str(dump), size_bytes=len(raw), kind="text",
                               sha256=hashlib.sha256(raw).hexdigest(), verification="verified")
    job = SimpleNamespace(data=dict(contact_check=report), job_id=folder.name, artifacts=[artifact])
    args = (service, job, deck, dict(parts=[2]), dict(parts=[1]))
    contact_correction._verify_vectors(*args)
    dump.write_bytes(raw.replace(b"101 ", b"100 "))
    with pytest.raises(ValueError, match="dump changed"):
        contact_correction._verify_vectors(*args)
    artifact.sha256 = hashlib.sha256(dump.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="Duplicate"):
        contact_correction._verify_vectors(*args)


@pytest.mark.parametrize("token,component,ok", [
    ("0.000050", "4.960000E-05", True),
    ("0.000050", "5.040000E-05", True),
    ("0.000050", "5.060000E-05", False),
    ("5e-05", "5.040000E-05", False),
    ("0.000051", "5.000000E-05", False),
    ("0.000050", "5.000000E-05", True),
])
def test_correction_rechecks_the_precision_of_the_printed_peak(tmp_path, token, component, ok):
    service = Service(Settings(tmp_path))
    folder = service.jobs.root / ("b" * 32)
    folder.mkdir(parents=True)
    dump = folder / contact_check.REPORT
    raw = f"9 0.000000 0.000000 -{component}\n".encode()
    dump.write_bytes(raw)
    deck = KeywordDeck.load(boxes(tmp_path / "boxes.k"), max_references=0)
    receipt = dict(job_id=folder.name, count=1, max_depth=5e-5, peak_token=token)
    row = dict(node=9, vector=[0., 0., -float(component)], side="A", depth=float(component))
    report = dict(native_count=1, nodes=[row], nodes_truncated=False, max_depth=5e-5,
                  passes=[{}, receipt], side_counts=dict(A=1, B=0))
    artifact = SimpleNamespace(path=str(dump), size_bytes=len(raw), kind="text",
                               sha256=hashlib.sha256(raw).hexdigest(), verification="verified")
    job = SimpleNamespace(data=dict(contact_check=report), job_id=folder.name, artifacts=[artifact])
    args = (service, job, deck, dict(parts=[2]), dict(parts=[1]))
    if ok:
        contact_correction._verify_vectors(*args)
    else:
        with pytest.raises(ValueError, match="maximum"):
            contact_correction._verify_vectors(*args)
