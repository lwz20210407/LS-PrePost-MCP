"""Time alignment must not depend on an implicit seconds-sized absolute floor."""
import hashlib

import numpy as np
import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.history_tools import _native
from ls_prepost_mcp.service import Service
from ls_prepost_mcp.tensor_field import _native_agreement


def context(tmp_path, monkeypatch):
    source, output = tmp_path / "d3plot", tmp_path / "native.csv"
    source.write_bytes(b"owned stub")
    service = Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,)))
    def reply(*args, **kwargs):
        return {"status": "succeeded", "job_id": "native", "artifacts": [{"kind": "csv", "path": str(output),
            "sha256": hashlib.sha256(output.read_bytes()).hexdigest()}]}
    monkeypatch.setattr(service, "extract_native_fields", reply)
    return source, output, service


def owner_history(tmp_path, monkeypatch, service, times, native_times):
    """Let Q05 re-read an apparently verified Q06 receipt from both real CSV files."""
    from ls_prepost_mcp.native_binout_database import compare, digest

    source = tmp_path / "binout"
    source.write_bytes(b"owned stub")
    owner, engine = "a" * 32, "b" * 32
    reader = service.jobs.root / owner / "database.csv"
    native = service.jobs.root / engine / "database-native.csv"
    reader.parent.mkdir(parents=True)
    native.parent.mkdir(parents=True)
    reader.write_text("time,kinetic_energy\n" + "".join(f"{t},{i}\n" for i, t in enumerate(times)))
    header = "entity_id,side,state,time,value\n"
    native.write_text(header + "".join(f"0,-1,{i+1},{t},{i}\n" for i, t in enumerate(native_times)))
    values = np.arange(len(times), dtype=float)
    # The saved receipt reports success for the native clock. The reader clock remains independent.
    proof = compare(native, [(0, -1)], np.array(native_times), values[None, :])
    proof.update(job_id=engine, status="verified", csv_sha256=digest(native), owner=source.name,
                 family_sha256={source.name: digest(source)}, file_version="fixture",
                 executable_sha256="0" * 64, symbol="BINOUT_GLSTAT_KINETIC_ENERGY")
    data = dict(native_comparison=proof, shards=[source.name], ids=None, state_count=len(times),
                row_count=len(times), column_key=[], component="kinetic_energy")
    result = dict(status="succeeded", data=data, job_id=owner,
                  artifacts=[dict(path=str(reader), verification="verified", sha256=digest(reader))])
    request = dict(database="glstat", component="kinetic_energy", entity_ids=None, units="declared",
                   time_units="as_stored", native_check=True)
    jobs = {
        owner: dict(result=result, native_job=engine, inputs=[dict(path=str(source), sha256=digest(source))],
                    parameters=dict(request, source=str(source), branch=None, shard=None)),
        engine: dict(action="verify_binout_database", status="succeeded", job_id=engine,
                     data={"csv_sha256": digest(native)}),
    }

    def database(path, **kwargs):
        assert path == str(source) and kwargs == request
        return result

    monkeypatch.setattr(service, "extract_database", database)
    monkeypatch.setattr(service.jobs, "get", jobs.__getitem__)
    record = dict(entity=None, time=np.array(times), values=values,
                  merge=dict(shards=[source.name], repeated_times_dropped=0))
    return _native(service, source, [source], "binout", "global", "kinetic_energy", [record], "declared",
                   time_units="as_stored", input_sha256={str(source): digest(source)})


@pytest.mark.parametrize("reader,native", [(1e-12, 2e-12), (0., 1e-12)])
def test_tensor_wrong_small_time_is_not_hidden_by_an_absolute_floor(tmp_path, monkeypatch, reader, native):
    source, output, service = context(tmp_path, monkeypatch)
    output.write_text(f"state,time,entity_id,stress_x,stress_y,stress_z,stress_xy,stress_yz,stress_zx\n1,{native},1,0,0,0,0,0,0\n")
    raw = dict(sampling=dict(kind="stored_point", count=1), ids=[1], family="solid", state=1,
               time=reader, units="declared", values=np.zeros((1, 6)))
    with pytest.raises(ValueError, match="^Wrong native tensor state or time$"):
        _native_agreement(service, source, raw, "mid")


@pytest.mark.parametrize("kind", ["d3plot", "binout"])
@pytest.mark.parametrize("times,wrong", [([0., 1e-12, 2e-12], [0., 2e-12, 3e-12]),
                                        ([0., .1, .2], [1e-12, .1, .2])])
def test_history_wrong_times_are_not_hidden_by_an_absolute_floor(tmp_path, monkeypatch, kind, times, wrong):
    source, output, service = context(tmp_path, monkeypatch)
    if kind == "binout":
        with pytest.raises(ValueError, match="Native binout time axis differs from the reader"):
            owner_history(tmp_path, monkeypatch, service, times, wrong)
        return
    output.write_text("entity_id,state,time,disp_z\n" + "".join(f"1,{i+1},{t},{i}\n" for i, t in enumerate(wrong)))
    record = dict(entity=1, time=np.array(times), values=np.array([0., 1., 2.]))
    with pytest.raises(ValueError, match="disagreement"):
        _native(service, source, [source], kind, "node", "displacement_z", [record], "declared")


def test_equal_small_binout_times_reach_the_verified_owner(tmp_path, monkeypatch):
    _, _, service = context(tmp_path, monkeypatch)
    times = [0., 1e-12, 2e-12]
    comparison = owner_history(tmp_path, monkeypatch, service, times, times)
    assert comparison["samples"] == 3 and comparison["max_time_absolute_error"] == 0
    assert comparison["owner"] == "binout" and comparison["job_ids"] == ["b" * 32]


@pytest.mark.parametrize("time", [0., 1e-12])
def test_equal_small_tensor_times_are_still_comparable(tmp_path, monkeypatch, time):
    source, output, service = context(tmp_path, monkeypatch)
    output.write_text(f"state,time,entity_id,stress_x,stress_y,stress_z,stress_xy,stress_yz,stress_zx\n1,{time},1,0,0,0,0,0,0\n")
    raw = dict(sampling=dict(kind="stored_point", count=1), ids=[1], family="solid", state=1,
               time=time, units="declared", values=np.zeros((1, 6)))
    proof = _native_agreement(service, source, raw, "mid")
    assert proof["entities"] == 1
    assert proof["time_rtol"] == 2e-7 and proof["time_atol"] == 0.
