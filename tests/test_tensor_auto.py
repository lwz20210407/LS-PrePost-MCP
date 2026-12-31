"""Q03 host integration of the live Q02 tensor resolver. The native process is replaced."""

import csv
from pathlib import Path

import numpy as np
import pytest

from ls_prepost_mcp import native_results
from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.results import export, lasso_backend
from ls_prepost_mcp.fringe_validation import digest
from ls_prepost_mcp.native import commands, versions
from ls_prepost_mcp.native_results import STRESS_KEYS
from ls_prepost_mcp.service import Service
from tests.test_fringe_sampling import arrays, fixture_plot

REQUEST = dict(path="d3plot", family="shell", quantity="stress", units="MPa", output_format="both",
               native_check=True, stored_point="auto", native_sampling="outer")


@pytest.mark.parametrize("changes", [
    dict(native_check=False), dict(native_check=1), dict(native_sampling="1"), dict(native_sampling="top"),
    dict(family="solid"), dict(family="tshell"), dict(quantity="sxx"), dict(mask="all"), dict(mask="deleted"),
    dict(part_ids=[7, 55]), dict(part_ids=[True]), dict(stored_point="AUTO"), dict(stored_point=False),
])
def test_reject_unsupported_auto_without_native_or_model_access(tmp_path, changes):
    service = Service(Settings(tmp_path))
    with pytest.raises(ValueError):
        service.extract_field(**(REQUEST | changes))
    assert not service.jobs.list()


def test_compact_discovery_accepts_auto_and_refuses_string_point(tmp_path):
    client = CompactTools(Service(Settings(tmp_path)))
    assert client.lspp_run_operation("extract_field", REQUEST, "direct", preview=True)["executed"] is False
    with pytest.raises(ValueError):
        client.lspp_run_operation("extract_field", dict(REQUEST, stored_point="3"), "direct", preview=True)


@pytest.mark.parametrize("fault", [None, "part", "tie", "wrong_zx", "other_scope", "changed_row", "changed_receipt"])
def test_auto_tensor_agreement_and_negative_controls(tmp_path, monkeypatch, fault):
    pytest.importorskip("lasso.dyna")
    work = tmp_path / "work"
    model = tmp_path / "input"
    model.mkdir()
    source = model / "d3plot"
    a = arrays()
    stress = a["element_shell_stress"]
    if fault == "tie":
        stress[:, :, 0] = stress[:, :, 1]
    fixture_plot(source, a)
    exe = tmp_path / "offline.exe"
    exe.write_bytes(b"fixture only")
    version = "4.13.0.1"
    service = Service(Settings(work, exe, allowed_roots=(model,)))
    monkeypatch.setattr(versions, "read_version_resource", lambda _: dict(
        file_version=version, product_version=version, fixed_file_version=version, product_name="LS-PrePost"))
    receipts = []
    selected = [(2, 801), (3, 802)]
    if fault != "part":
        selected.insert(0, (0, 401))

    def batch(program, cfile, directory, *, timeout, graphics, operation):
        assert program == exe and not graphics and operation == "extract_native_fields"
        receipts.append(directory)
        rows = [[3, 1., uid, *stress[2, i, 1]] for i, uid in reversed(selected)]
        if fault == "wrong_zx":
            rows[0][-1] += 10
        with (directory / "native.csv").open("w", newline="", encoding="utf8") as stream:
            csv.writer(stream).writerows([["state", "time", "entity_id", *STRESS_KEYS], *rows])
        cmd = cfile.read_text(encoding="utf8").splitlines()
        echo = [commands.run_script(cfile, "cfile", style="native"), *cmd[:2], "ac", *cmd[2:]]
        (directory / "lspost.msg").write_text("\n".join(echo), encoding="utf8")
        return JobResult(operation=operation, job_id=directory.name, status="unverified",
                         data=dict(returncode=0, graphics=False, launch_mode="c", timed_out=False, diagnostics=[],
                                   argv=[str(exe), f"c={cfile}", "-nographics"], cwd=str(directory),
                                   capabilities=dict(file_version=version, version_source="file_version_resource")))

    original = lasso_backend.field

    def reader(*args, **kw):
        assert kw["stored_point"] == 2
        result = original(*args, **kw)
        if fault == "other_scope":
            result["ids"][0] += 1_000
        elif fault == "changed_row":
            result["values"][-1, -1] += 1.0
        elif fault == "changed_receipt":
            (receipts[0] / "results.csv").write_text("changed", encoding="utf8")
        return result

    monkeypatch.setattr(native_results, "run_batch", batch)
    monkeypatch.setattr(lasso_backend, "field", reader)
    result = service.extract_field(**dict(REQUEST, path=str(source), part_ids=[55] if fault == "part" else None))
    assert len(receipts) == 1
    assert service.jobs.get(result["job_id"])["result"] == result
    if fault not in (None, "part"):
        assert result["status"] == "failed" and not result["artifacts"]
        expected = {"tie": "found [1, 2]", "wrong_zx": "found []", "changed_receipt": "evidence changed"}
        assert expected.get(fault, "no longer match") in result["error"]["message"]
        return
    assert result["status"] == "succeeded", result["error"]
    assert {c["name"] for c in result["checks"] if c["status"] == "passed"} >= {
        "unique_shell_tensor_match", "native_components_agree", "input_family_unchanged", "mask_applied"}
    data = result["data"]
    assert data["native_comparison"]["job_id"] == receipts[0].name
    assert data["native_comparison"]["backend"] == "lsprepost"
    assert data["point_resolution"]["point"] == data["sampling"]["index"] == 2
    assert data["point_resolution"]["compared_points"] == 3
    assert data["point_resolution"]["units"] == data["units"] == "MPa"
    params = service.jobs.get(receipts[0].name)["parameters"]
    assert params["units"] == params["field_spec"]["units"]["label"] == "MPa"
    assert data["state"] == 3 and data["time"] == 1. and data["coordinate_system"] == "as stored"
    assert len(result["artifacts"]) == 2
    for item in result["artifacts"]:
        assert digest(Path(item["path"])) == item["sha256"]
        back = export.read_field(item["path"])
        assert back["meta"]["sampling"] == data["sampling"]
        assert back["meta"]["native_comparison"] == data["native_comparison"]
        assert back["meta"]["sampling"]["native_layer"] == "outer"
        assert back["meta"]["mask_policy"]["excluded"] == (0 if fault == "part" else 1)
        assert back["meta"]["units"] == "MPa" and back["alive"].all()
        assert back["ids"].tolist() == [uid for _, uid in selected]
        np.testing.assert_array_equal(back["values"], stress[2, [i for i, _ in selected], 1])
