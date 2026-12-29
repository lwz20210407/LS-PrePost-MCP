"""Stored beam resultants require one literal beam ID at every state."""

from types import SimpleNamespace

import numpy as np
import pytest

from ls_prepost_mcp import native_binout_database as database
from ls_prepost_mcp import native_binout_xy as xy
from ls_prepost_mcp import native_elout_xy as beam
from ls_prepost_mcp import native_results
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.results import lasso_backend
from ls_prepost_mcp.native.versions import uses_binout_xy
from ls_prepost_mcp.service import Service

TITLE = "Bolted Connection Type b".ljust(60)
REGISTRY = {"entity_id_source": "ids (identical at every stored state)"}


@pytest.mark.parametrize("version, expected", [
    ("4.10.0.1", True), ("4.11.0.1", True), ("4.12.0.1", True), ("4.13.0.1", True),
    ("4.10.0.2", False), ("4.13", False), ("4.14.0.1", False), (None, False),
])
def test_exact_build_and_per_state_beam_registry_are_required(tmp_path, version, expected):
    assert uses_binout_xy(version) is expected
    plan = SimpleNamespace(file_version=version, owner=tmp_path / "binout0004")
    data = dict(database="elout", branch="beam", component="axial", ids=[1000000],
                entity_metadata=REGISTRY, stored_columns=[0])
    check = beam.select(plan, data)
    if not expected:
        assert check is None
        return
    assert check == beam.Request("binout0004", "axial", 1000000)
    for change in [
        {"branch": "solid"}, {"component": "shear_s"}, {"ids": [1, 2]},
        {"entity_metadata": {}}, {"stored_columns": [2]}, {"database": "spcforc"},
    ]:
        assert beam.select(plan, data | change) is None
    plan.owner = tmp_path / "binout0000"
    assert beam.select(plan, data) is None


@pytest.mark.parametrize("owner, name, uid", [
    ("binout", "axial", 1), ("binout0004", "axial ;", 2),
    ("binout0004", "axial", True), ("binout0004", "axial", "2"), ("binout0004", "axial", 0),
    ("binout0004", "axial", 2_000_000_001), ("binout0004", "axial", 1.0),
])
def test_reject_unsupported_branch_inputs(owner, name, uid):
    with pytest.raises(ValueError):
        beam.Request(owner, name, uid)


@pytest.mark.parametrize("component", ["axial", "moment_s"])
@pytest.mark.parametrize("fault", [
    None, "stale_title", "wrong_id", "other_axis", "changed_id", "float_id",
    "missing_state", "two_columns", "extra", "clock", "unstable", "changed_script",
    "1e-999", "-1e-999", "1e-0_8", "２.０", "3_0e-1", "NaN",
])
def test_legacy_beam_uses_the_same_id_and_named_stored_column_at_every_state(tmp_path, monkeypatch, component, fault):
    directory = tmp_path / "inputs"
    directory.mkdir()
    owner = directory / "binout0004"
    owner.write_bytes(b"sole beam owner")
    source = directory / "binout0007"
    source.write_bytes(b"entry")
    exe = tmp_path / "not-executable"
    exe.touch()
    service = Service(Settings(tmp_path / "workspace", exe, (directory,)))
    monkeypatch.setattr(Settings, "native_executable", lambda _: exe)
    monkeypatch.setattr(database, "require_capability", lambda *_: {
        "file_version": "4.13.0.1", "version_source": "file_version_resource",
    })
    monkeypatch.setattr(database.mpp_shards, "catalog", lambda _: {"entries": {"elout/beam": [owner.name]}})
    curve = dict(database="elout", branch="beam", component=component, backend="lasso-python", shards=[owner.name],
                 repeated_times_dropped=0, ids=[1000000] * 3, entity_metadata={}, time=[0.0, 0.5, 1.0],
                 values=[0.0, -2.0, 3.0])
    monkeypatch.setattr(lasso_backend, "binout_curves", lambda *_: curve)

    def metadata(path, name, keys):
        assert name == "elout/beam" and path.name == owner.name and path.read_bytes() == owner.read_bytes()
        assert keys == ["title", "ids"]
        recorded = np.array([1000000] * 3, dtype=float if fault == "float_id" else int)
        if fault == "changed_id":
            recorded[1] += 1
        if fault == "missing_state":
            recorded = recorded[:-1]
        if fault == "two_columns":
            recorded = np.column_stack((recorded, recorded))
        return {"title": TITLE, "ids": recorded}

    monkeypatch.setattr(xy, "metadata", metadata)
    jobs = []

    def captured(executable, cfile, folder, *, timeout, graphics, operation):
        assert executable == exe and not graphics and operation == "verify_binout_database"
        assert (folder / owner.name).read_bytes() == owner.read_bytes() == (folder / "input_data").read_bytes()
        assert not (folder / source.name).exists() and not (folder / "database.scl").exists()
        assert f'binaski plot "binout0004" elout/beam 1 1 1000000 {component} ;' in cfile.read_text()
        jobs.append(folder.name)
        rows = f"{TITLE},{component}\nTime,{component} @ 1000000,\n0,0e-999,\n0.5,-2,\n1,3,\n"
        if fault == "stale_title":
            rows = rows.replace("Bolted", "BOLTED")
        if fault == "wrong_id":
            rows = rows.replace("1000000", "1000001")
        if fault == "other_axis":
            rows = rows.replace(f"Time,{component}", "Time,shear_s")
        if fault == "extra":
            rows += "2,4,\n"
        if fault == "clock":
            rows = rows.replace("0.5,", "0.6,")
        if fault == "unstable":
            rows = rows.replace("1,3,", "1,-3,")
        if fault == "changed_script":
            cfile.write_text("exit\n")
        if fault in {"1e-999", "-1e-999", "1e-0_8", "２.０", "3_0e-1", "NaN"}:
            rows = rows.replace("0e-999", fault)
        (folder / "database-native.csv").write_text(rows, encoding="utf8")
        return JobResult(operation=operation, job_id=folder.name, status="unverified", backend="mock")

    monkeypatch.setattr(native_results, "run_batch", captured)
    result = service.extract_database(
        str(source), "elout", component, "as_stored", branch="beam", native_check=True,
    )
    assert len(jobs) == 1
    child = service.jobs.get(jobs[0])
    assert child["native_channel"] == "command_file"
    if fault:
        assert result["status"] == child["status"] == "failed"
        assert not result["artifacts"] and not child["artifacts"]
        assert "native_comparison" not in (result.get("data") or {})
    else:
        assert result["status"] == child["status"] == "succeeded", result.get("error")
        proof = result["data"]["native_comparison"]
        assert proof["symbol"] == f"elout/beam/{component}" and proof["beam_id"] == 1000000
        assert proof["native_method"] == "binaski plot" and proof["job_id"] == jobs[0]
        assert proof["series"] == 1 and proof["samples"] == proof["beam_id_states"] == 3
        assert proof["max_abs_error"] == 0 and result["data"]["stored_columns"] == [0]
