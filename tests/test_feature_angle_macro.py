"""G03 and A05. Only execute the bound shell from a freshly verified result family."""

import asyncio
from copy import deepcopy

import pytest

from examples.workflows import feature_angle_macro as flow
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service


@pytest.mark.parametrize("ids,pick", [
    ([], None), ([1, 2], None), ([1], 2), ([1], True), ([1], 1.0), ([0], 0),
    ([2, 1], 1), ([1, 1], 1), ([True], None), ([2_000_000_001], None),
])
def test_reject_ambiguous_state_members(ids, pick):
    with pytest.raises(ValueError):
        flow.selected_shell(ids, pick)


def test_use_unique_live_shell_or_an_explicit_member():
    assert flow.selected_shell([200000], None) == 200000
    assert flow.selected_shell([101, 103], 103) == 103


@pytest.mark.parametrize("fault", [None, "counts", "compiled", "scope", "uid", "warnings", "member"])
def test_prepare_pins_real_query_binding_and_requires_a_count(tmp_path, monkeypatch, fault):
    pytest.importorskip("lasso.dyna")
    from tests.test_field_metrics import write_synthetic

    root = tmp_path / "input"
    root.mkdir()
    plot = write_synthetic(root / "d3plot")
    service = Service(Settings(tmp_path / "work", allowed_roots=(root,)))
    snapshot = flow.plan_family(plot, flow.root_guard((root,))).capture()
    calls = []

    async def call(session, profile, operation, **args):
        calls.append(operation)
        assert operation in {"prepare_native_program", "query_entities"}
        raw = getattr(service, operation)(**args)
        if operation == "prepare_native_program":
            data = raw["data"]
            if fault == "counts":
                data["expected_counts"] = {}
            elif fault == "compiled":
                data["rendered_source"] += "extra\n"
            elif fault == "scope":
                data["macro_pick_binding"]["model"]["source_kind"] = "keyword"
            elif fault == "uid":
                data["macro_pick_binding"]["picks"]["E1"]["entity_id"] = 102
            elif fault == "warnings":
                data["macro_pick_binding"]["picks"]["E1"]["warnings"] = []
            elif fault == "member":
                data["macro_pick_binding"]["model"]["family"].pop()
        return raw

    monkeypatch.setattr(flow, "call", call)
    monkeypatch.setattr(flow.states, "call", call)
    frame = dict(time=None, faces={101: [1, 1, 1, 1]}, xyz={1: [0., 0., 0.]}, parts={101: 300})
    pending = flow.prepare(None, "full", plot, snapshot, frame, 101, 24)
    if fault:
        with pytest.raises(ValueError, match="A05 pick bundle"):
            asyncio.run(pending)
    else:
        data, binding = asyncio.run(pending)
        assert data["expected_counts"] == {"nodes": 24} and data["query"]["status"] == "partial"
        assert data["status"] == "prepared" and data["shell_id"] == 101
        assert binding["picks"]["E1"]["job_id"] == data["query"]["job_id"]
        assert binding["picks"]["E1"]["warnings"] == data["query"]["warnings"]
        assert len(binding["model"]["family"]) == 2
    assert calls == ["query_entities", "prepare_native_program"]


@pytest.mark.parametrize("fault", [
    None, "wrong_id", "wrong_count", "text", "role", "other_program", "errors",
    "unverified", "stale", "digest", "contract", "reused", "model", "command",
])
def test_readback_matches_one_shell_and_the_same_staged_files(tmp_path, fault):
    exe = tmp_path / "example.exe"
    exe.write_bytes(b"no program")
    job = "c" * 32
    dest = tmp_path / "jobs" / job
    dest.mkdir(parents=True)
    (dest / "program.cfile").write_bytes(b"source")
    (dest / "commands.cfile").write_bytes(b"batch")
    (dest / "d3plot").write_bytes(b"input")
    (dest / "selection.txt").write_text("1\n1000001\n", encoding="ascii")
    (dest / "job.json").write_bytes(b"{}")
    prepared, checksum = "f" * 32, "a" * 64
    summary = dict(prepared_job_id=prepared, bundle_sha256=checksum, query={"job_id": "b"*32},
                   expected_counts={"nodes": 18446}, rendered_source="source", shell_id=1000001)
    binding = dict(model=dict(family=[dict(suffix="", sha256=flow.sha(b"input"))]))
    data = dict(macro_pick_binding=binding, selection=dict(count=1, user_ids=[1000001]), declared_contract_verified=True,
                counts={"nodes": 18446}, bundle_sha256=checksum)
    result = dict(action="execute_native_program", status="succeeded", backend="lsprepost",
                  process=dict(argv=[str(exe), "c=commands.cfile", "-nographics"], graphics=False, launch_mode="c",
                               returncode=0, timed_out=False, diagnostics=[]),
                  parameters=dict(prepared_job_id=prepared), job_id=job, job_directory=str(dest),
                  macro_pick_binding=deepcopy(binding), data=data)
    if fault == "wrong_id":
        data["selection"]["user_ids"] = [1000002]
    elif fault == "wrong_count":
        data["selection"]["count"] = True
    elif fault == "text":
        (dest / "selection.txt").write_text("1\n1000002\n", encoding="ascii")
    elif fault == "role":
        result["macro_pick_binding"] = {}
    elif fault == "other_program":
        result["parameters"]["prepared_job_id"] = "0" * 32
    elif fault == "errors":
        result["process"]["diagnostics"] = ["Not an executable case"]
    elif fault == "unverified":
        result["status"] = "completed_unverified"
    elif fault == "stale":
        (dest / "d3plot").write_bytes(b"changed")
    elif fault == "digest":
        data["bundle_sha256"] = "f" * 64
    elif fault == "contract":
        data["declared_contract_verified"] = False
    elif fault == "reused":
        result["job_id"] = prepared
    elif fault == "model":
        data["counts"]["nodes"] = 18445
    elif fault == "command":
        (dest / "program.cfile").write_bytes(b"changed")
    if fault:
        with pytest.raises(ValueError):
            flow.verify_native(result, summary, tmp_path, binding, exe)
    else:
        proof = flow.verify_native(result, summary, tmp_path, binding, exe)
        assert proof["job_id"] == job and proof["selection"]["user_ids"] == [1000001]
