"""MCP workflow contract. Small owned CSV inputs, no native executable or result SDK."""

import asyncio
import hashlib
from types import SimpleNamespace as Record

import pytest

from examples.workflows.solid_peak_history import trace


def scenario(work, fault=None, native=True, part_id=None):
    def artifact(name, text):
        path = work / name
        path.write_bytes(text.encode())
        return Record(path=path, verification="verified", kind="csv", metadata={"entity_id": 42},
                      sha256=hashlib.sha256(path.read_bytes()).hexdigest())

    calls = []

    async def call(name, **arguments):
        calls.append(name)
        result = Record(status="succeeded", job_id=name, warnings=(), backend="fixture", checks=[], error=None)
        if name == "result_info":
            assert arguments["native_check"] == native
            result.status = "partial"
            result.checks = [Record(name="part_identity", status="missing")]
            if native:
                result.checks.append(Record(name="backends_agree", status="failed" if fault == "clock" else "passed"))
            result.data = dict(states=2, state_index_base=1, times=[0., 2.], part_id_scope="unconfirmed_title_ids")
            if part_id is not None and fault != "ordinal":
                result.status = "succeeded"
                result.checks = [c for c in result.checks if c.name != "part_identity"]
                parts = [{"id": 2000, "title": "Plate"}] * (2 if fault == "duplicate" else 1)
                result.data.update(part_id_scope="stored_user_ids", parts=parts)
        elif name == "extract_field":
            assert arguments["state"] == 2 and arguments["mask"] == "alive"
            assert arguments["quantity"] == "triaxiality"
            if part_id is None:
                assert "part_ids" not in arguments
            else:
                assert arguments["part_ids"] == [2000]
            result.data = dict(state=2, mask_policy={"deletion_status": "stored"},
                               extrema={"max": dict(id=42, value=2., state=2)}, sampling={"count": 1},
                               row_count=2, element_count=3, excluded_by_mask=1)
            if part_id is not None and fault != "lost":
                result.data["part_ids"] = [2000]
            if fault == "layers":
                result.data["sampling"]["count"] = 8
            result.artifacts = [artifact("field.csv", "# header\nid,value,alive\n99,1,1\n42,2,1\n")]
            if fault == "digest":
                result.artifacts[0].path.write_text("changed")
            if fault == "peak":
                result.data["extrema"]["max"]["id"] = 99
        else:
            assert name == "extract_history" and arguments["entity_ids"] == [42]
            assert arguments["quantity"] == "von_mises" and arguments["native_check"] == native
            result.data = {}
            result.artifacts = [artifact("curve.csv", f"time,value,alive\n0,1,1\n2,3,{int(fault != 'deleted')}\n")]
            if native and fault != "check":
                result.checks.append(Record(name="native_histories_agree", status="passed"))
            if fault == "entity":
                result.artifacts[0].metadata["entity_id"] = 99
        return result

    summary = asyncio.run(trace(call, work / "d3plot", work, native=native, part_id=part_id))
    assert calls == ["result_info", "extract_field", "extract_history"]
    return summary


@pytest.mark.parametrize("native", [True, False])
def test_active_peak_drives_history_without_part_guess(tmp_path, native):
    result = scenario(tmp_path, native=native)
    assert result["inventory"] == "partial"
    assert result["active_solids"] == 2 and result["excluded_deleted"] == 1
    assert result["triaxiality_maximum"]["id"] == 42 and result["history_last_value"] == 3.


@pytest.mark.parametrize("fault", ["digest", "peak", "deleted", "entity", "clock", "check"])
def test_invalid_cross_step_evidence_stops_the_workflow(tmp_path, fault):
    with pytest.raises(ValueError):
        scenario(tmp_path, fault)


def test_restricts_the_peak_before_tracing_a_user_element(tmp_path):
    result = scenario(tmp_path, part_id=2000)
    assert result["part_ids"] == [2000] and "Part 2000" in result["scope"]
    assert result["active_solids"] == 2 and result["triaxiality_maximum"]["id"] == 42


@pytest.mark.parametrize("fault,pid,reason", [
    ("ordinal", 2000, "Title IDs"), ("duplicate", 2000, "ambiguous"), (None, 1, "absent"),
    ("lost", 2000, "Part scope"), ("layers", 2000, "multi-point"),
    (None, True, "positive"), (None, 0, "positive"), (None, 1.5, "positive"),
])
def test_part_scope_never_falls_back_to_global_or_unmatched_native_layer(tmp_path, fault, pid, reason):
    with pytest.raises(ValueError, match=reason):
        scenario(tmp_path, fault, part_id=pid)


def test_real_reader_applies_part_before_deletion_mask_and_peak(tmp_path):
    pytest.importorskip("lasso.dyna")
    from ls_prepost_mcp.config import Settings
    from ls_prepost_mcp.core.contracts import JobResult
    from ls_prepost_mcp.service import Service
    from tests.test_field_metrics import write_synthetic

    source = write_synthetic(tmp_path / "d3plot")
    work = tmp_path / "jobs"
    service = Service(Settings(work, allowed_roots=(tmp_path,)))

    async def invoke(operation, **arguments):
        return JobResult.model_validate(getattr(service, operation)(**arguments))

    whole = asyncio.run(trace(invoke, source, work))
    part = asyncio.run(trace(invoke, source, work, part_id=7))
    assert whole["triaxiality_maximum"]["id"] == 30 and whole["active_solids"] == 3
    assert part["triaxiality_maximum"]["id"] == 10 and part["part_ids"] == [7]
    assert (part["total_solids"], part["excluded_deleted"], part["active_solids"]) == (2, 1, 1)
    assert part["history_samples"] == 3 and part["history_last_value"] == pytest.approx(200)
