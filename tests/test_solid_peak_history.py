"""MCP workflow contract. Small owned CSV inputs, no native executable or result SDK."""

import asyncio
import hashlib
from types import SimpleNamespace as Record

import pytest

from examples.workflows.solid_peak_history import trace


def scenario(work, fault=None, native=True):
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
        elif name == "extract_field":
            assert arguments["state"] == 2 and arguments["mask"] == "alive"
            assert "part_ids" not in arguments and arguments["quantity"] == "triaxiality"
            result.data = dict(state=2, mask_policy={"deletion_status": "stored"},
                               extrema={"max": dict(id=42, value=2., state=2)}, sampling={"count": 1},
                               row_count=2, element_count=3, excluded_by_mask=1)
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

    summary = asyncio.run(trace(call, work / "d3plot", work, native=native))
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
