"""Multi-batch Q03. Real d3plot reader, scripts, jobs and exports. Replace only the process and PE probe."""

import csv
import json
import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from ls_prepost_mcp import native_results, tensor_batches
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.results import export
from ls_prepost_mcp.fringe_validation import digest
from ls_prepost_mcp.native import commands, versions
from ls_prepost_mcp.native_results import STRESS_KEYS
from ls_prepost_mcp.service import Service


def test_total_staging_limits_and_last_short_batch(tmp_path, monkeypatch):
    monkeypatch.setattr(tensor_batches.shutil, "disk_usage", lambda _: SimpleNamespace(free=3*1024**3))
    records = [{"size_bytes": 1024**3}]
    assert tensor_batches.plan(tmp_path, records, 1001) == dict(
        planned=2, batch_limit=1000, staged_files=2, staged_bytes=2*1024**3, entities=1001)
    assert tensor_batches.plan(tmp_path, [{"size_bytes": 1}]*10, 100000)["planned"] == 100
    for count, rows in ((100001, records), (2001, records), (1001, [{"size_bytes": 1}]*501)):
        with pytest.raises(ValueError):
            tensor_batches.plan(tmp_path, rows, count)
    monkeypatch.setattr(tensor_batches.shutil, "disk_usage", lambda _: SimpleNamespace(free=1))
    with pytest.raises(ValueError, match="Insufficient"):
        tensor_batches.plan(tmp_path, records, 1001)


def plot(source, fault):
    from lasso.dyna import ArrayType, D3plot

    n = 1006
    ids = np.arange(8000, 8000+2*n, 2)[::-1].copy()
    mask = np.ones((2, n))
    mask[1, 2] = 0
    mask[:, -1] = 2
    stress = np.arange(2*n*3*6, dtype=float).reshape(2, n, 3, 6)
    stress[1, 0, :, -1] = 10**8
    stress[1, -3, 1, -1] = 0.
    if fault == "tie":
        stress[:, :, 0] = stress[:, :, 1]
    if fault == "quiet":
        stress[:, :1001] = 0.
    data = dict(global_timesteps=np.array([.2499999 if fault == "times" else 0., .25]), element_shell_ids=ids,
                element_shell_part_indexes=np.r_[np.zeros(n-1, dtype=int), 1], part_ids=np.array([7, 55]),
                element_shell_is_alive=mask, element_shell_stress=stress, node_ids=np.arange(1, 4*n+1),
                node_coordinates=np.zeros((4*n, 3)), element_shell_node_indexes=np.arange(4*n).reshape(n, 4),
                element_shell_effective_plastic_strain=np.zeros((2, n, 3)))
    p = D3plot()
    for name, value in data.items():
        p.arrays[getattr(ArrayType, name)] = value
    p.write_d3plot(str(source))
    return ids, stress[1], mask[1]


def run(tmp_path, monkeypatch, fault, point, *, mask="alive", output_format="both"):
    pytest.importorskip("lasso.dyna")
    model = tmp_path / "input"
    model.mkdir()
    source, exe = model / "d3plot", tmp_path / "offline.exe"
    ids, stress, codes = plot(source, fault)
    lookup = {uid: i for i, uid in enumerate(ids)}
    selected = (codes != 2) & ((codes != 0) if mask == "alive" else True)
    exe.write_bytes(b"fixture only")
    version = "4.13.0.1"
    service = Service(Settings(tmp_path / "work", exe, allowed_roots=(model,)))
    monkeypatch.setattr(versions, "read_version_resource", lambda _: dict(
        file_version=version, product_version=version, fixed_file_version=version, product_name="LS-PrePost"))
    receipts = []

    def batch(program, cfile, directory, *, timeout, graphics, operation):
        assert program == exe and not graphics and operation == "extract_native_fields"
        receipts.append(directory)
        script = (directory / "extract.scl").read_text(encoding="utf8")
        requested = [int(uid) for uid in re.findall(r"\buid==(\d+)", script)]
        start = (len(receipts)-1)*1000
        assert requested == ids[selected][start:start+1000].tolist()
        second = len(receipts) == 2
        slot = 0 if second and fault == "point" else 1
        rows = [[2, .25, uid, *stress[lookup[uid], slot]] for uid in reversed(requested)]
        if second:
            if fault == "wrong_zx":
                rows[1][-1] += .1  # Global peak tolerance would hide this small, local error.
            if fault == "missing":
                rows.pop()
            if fault == "duplicate":
                rows.append(rows[0])
            if fault == "time":
                rows[0][1] += .001
            if fault == "bad_clock":
                rows[0][1] = "0.2_5"
            if fault == "underflow_clock":
                rows[0][1] = "1e-999"
            if fault == "staging":
                (directory / "d3plot").write_bytes(b"changed")
            if fault == "script":
                (directory / "extract.scl").write_bytes(b"changed")
            if fault == "previous":
                (receipts[0] / "native.csv").write_bytes(b"changed")
            if fault == "exe":
                program.write_bytes(b"changed")
            if fault == "source":
                source.write_bytes(b"changed")
            if fault == "crash":
                raise RuntimeError("fixture child interrupted")
        with (directory / "native.csv").open("w", newline="", encoding="utf8") as stream:
            csv.writer(stream).writerows([["state", "time", "entity_id", *STRESS_KEYS], *rows])
        cmd = cfile.read_text(encoding="utf8").splitlines()
        echo = [commands.run_script(cfile, "cfile", style="native"), *cmd[:2], "ac", *cmd[2:]]
        (directory / "lspost.msg").write_text("\n".join(echo), encoding="utf8")
        config = dict(directory=str(directory / "native-config"), source_modified=False,
                      source_sha256=("f" if second and fault == "config" else "a") * 64)
        return JobResult(operation=operation, job_id=directory.name, status="unverified",
                         data=dict(returncode=0, graphics=False, launch_mode="c", timed_out=False, diagnostics=[],
                                   argv=[str(exe), f"c={cfile}", "-nographics"], cwd=str(directory),
                                   configuration=config,
                                   capabilities=dict(file_version=version, version_source="file_version_resource")))

    monkeypatch.setattr(native_results, "run_batch", batch)
    if fault == "limit":
        monkeypatch.setattr(tensor_batches, "STAGING_FILE_LIMIT", 1)
    if fault in ("export", "tamper", "late_exe"):
        original = export.export_field

        def writer(raw, output, **kwargs):
            if kwargs["fmt"] == "npz":
                if fault == "export":
                    raise OSError("fixture NPZ write interrupted")
                if fault == "late_exe":
                    exe.write_bytes(b"changed")
                else:
                    output.with_suffix(".csv").write_bytes(b"changed")
            return original(raw, output, **kwargs)

        monkeypatch.setattr(export, "export_field", writer)
    result = service.extract_field(str(source), "shell", "stress", units="MPa", mask=mask, part_ids=[7],
                                   output_format=output_format, native_check=True, stored_point=point,
                                   native_sampling="outer")
    parent = service.jobs.get(result["job_id"])
    assert parent["result"] == result
    return result, parent, service.jobs.root / result["job_id"], receipts, ids[selected], stress[selected, 1]


@pytest.mark.parametrize("point, fault, mask, fmt", [
    (2, None, "alive", "both"), (2, None, "all", "both"), ("auto", None, "alive", "both"),
    ("auto", None, "alive", "none")])
def test_complete_mcp_selection_preserves_reader_order(tmp_path, monkeypatch, point, fault, mask, fmt):
    result, parent, folder, receipts, ids, values = run(tmp_path, monkeypatch, fault, point, mask=mask, output_format=fmt)
    assert result["status"] == "succeeded", result["error"]
    assert len(receipts) == 2
    progress = parent["native_batches"]
    assert progress["stage"] == "complete" and progress["planned"] == progress["completed"] == 2
    assert [b["count"] for b in progress["batches"]] == [1000, len(ids)-1000]
    data = result["data"]
    comparison = data["native_comparison"]
    assert comparison["job_ids"] == parent["jobs"]["tensor_batches"] == [p.name for p in receipts]
    assert comparison["entities"] == len(ids) and comparison["batch_count"] == 2
    assert comparison["max_absolute_error"] == 0
    assert data["row_count"] == len(ids) and data["mask_policy"]["excluded"] == int(mask == "alive")
    assert data["preview_truncated"] and data["preview"]["ids"] == ids[:20].tolist()
    if point == "auto":
        assert data["point_resolution"]["point"] == data["sampling"]["index"] == 2
        assert data["point_resolution"]["mismatched_entities"][1] == 0
        assert data["point_resolution"]["units"] == data["units"] == "MPa"
        for child in receipts:
            params = json.loads((child / "job.json").read_bytes())["parameters"]
            assert params["units"] == params["field_spec"]["units"]["label"] == "MPa"
    assert len(result["artifacts"]) == (0 if fmt == "none" else 2)
    for artifact in result["artifacts"]:
        path = Path(artifact["path"])
        assert path.parent == folder / "tensor" and digest(path) == artifact["sha256"]
        read = export.read_field(path)
        np.testing.assert_array_equal(read["ids"], ids)
        np.testing.assert_array_equal(read["values"], values)
        assert read["meta"]["sampling"] == data["sampling"]
        assert read["meta"]["native_comparison"] == comparison
        assert int(read["alive"].sum()) == 1004


@pytest.mark.parametrize("fault, point, stage, batch", [
    ("limit", 2, "preflight", None), ("missing", 2, "native", 2), ("duplicate", 2, "native", 2),
    ("crash", "auto", "native", 2), ("config", 2, "evidence", 2), ("time", 2, "evidence", 2),
    ("script", 2, "evidence", 2), ("staging", "auto", "evidence", 2), ("source", 2, "native", 2),
    ("wrong_zx", 2, "comparison", 2), ("point", "auto", "comparison", 2),
    ("underflow_clock", 2, "evidence", 2),
    ("bad_clock", 2, "evidence", 2), ("bad_clock", "auto", "evidence", 2),
    ("tie", "auto", "comparison", 1), ("quiet", "auto", "comparison", 1),
    ("previous", "auto", "final_verification", 1),
    ("exe", 2, "evidence", 2), ("late_exe", 2, "final_verification", None), ("export", 2, "export", None),
    ("times", 2, "preflight", None),
    ("tamper", "auto", "publication", None)])
def test_no_partial_tensor_on_late_failure(tmp_path, monkeypatch, fault, point, stage, batch):
    result, parent, folder, receipts, _, _ = run(tmp_path, monkeypatch, fault, point)
    assert result["status"] == "failed" and not result["data"] and not result["artifacts"]
    assert [p.name for p in folder.iterdir()] == ["job.json"]
    detail = result["error"]["native_batches"]
    assert detail == parent["native_batches"]["failure"] and detail["published"] is False
    assert detail["stage"] == stage and detail.get("batch") == batch, result["error"]
    assert len(receipts) == (0 if fault in ("limit", "times") else 1 if fault in ("tie", "quiet") else 2)
    if batch:
        assert detail["first_row"] == (batch-1)*1000+1
        assert detail["job_id"] == receipts[batch-1].name
        assert (receipts[0] / "job.json").is_file()
    if fault in ("bad_clock", "underflow_clock"):
        assert "NativeFieldTimeError" in result["error"]["message"]
        assert not (receipts[-1] / "results.csv").exists()
    if fault == "wrong_zx":
        assert "stress_zx" in result["error"]["message"]
