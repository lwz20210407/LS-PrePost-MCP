"""Service boundaries for ASCII NODFOR and RBDOUT, independent of CSV and binout."""
import csv
import hashlib
import json
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.results import ascii_force_motion as reader
from ls_prepost_mcp.results_target_tools import ResultsTargetTools
from ls_prepost_mcp.service import Service
from tests.test_ascii_force_motion import forces, motion, write


def extract(path, component, **options):
    result = Service(Settings(path.parent)).extract_database(
        str(path), path.name, component, "model-units", time_units="model-time", **options
    )
    JobResult.model_validate(result)
    return result


def checked(source, result):
    assert result["status"] == "succeeded", result.get("error")
    data = result["data"]
    assert data["source_kind"] == "ascii" and data["source_format"] == source.name
    assert result["backend"] == data["backend"] == "ls-dyna-ascii"
    assert data["units"] == "model-units" and data["time_units"] == "model-time"
    assert data["source_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert data["state_count"] == 2 and data["shards"] == []
    assert data["entity_metadata"]["deletion_validity"] == "unknown" and result["warnings"]
    artifact, = result["artifacts"]
    path = Path(artifact["path"])
    assert artifact["verification"] == "verified"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == artifact["sha256"]
    job = json.loads((path.parent / "job.json").read_bytes())
    assert job["status"] == "succeeded"
    assert job["inputs"] == [{"path": str(source), "sha256": data["source_sha256"]}]
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert rows[0] == artifact["metadata"]["columns"]
    assert len(rows) == data["row_count"] + 1
    return data, rows[0], [[float(x) for x in row] for row in rows[1:]]


def test_nodfor_node_selection_outputs_all_memberships_and_preserves_unique_nodes(tmp_path):
    # Both nodes share one set. Only 77 is in more than one set.
    payload = forces().replace(" xtotal= 1", " nd# 92 xforce= 3 yforce= 1 zforce= -6 energy= 7 setid = 6\n xtotal= 1")
    payload = payload.replace("setid = 5\n nd# 92 xforce= 3 yforce= 1 zforce= -6 energy= 7 setid = 6", "setid = 5")
    path = write(tmp_path, "nodfor", payload)
    d, header, rows = checked(path, extract(path, "z_force", entity_ids=[92, 77]))
    assert d["column_key"] == ["entity_id", "set_id"] and header == ["time", "entity_id", "set_id", "z_force"]
    assert d["ids"] == [92, 77, 77] and d["stored_columns"] == [1, 0, 2]
    assert d["entity_metadata"]["selected_set_ids"] == [6, 6, 5]
    assert rows == [[.001, 92, 6, -6], [.001, 77, 6, 3], [.001, 77, 5, 5],
                    [.002, 92, 6, -6], [.002, 77, 6, 4], [.002, 77, 5, 7]]
    d, header, rows = checked(path, extract(path, "z_force", entity_ids=[92]))
    assert d["entity_metadata"]["selected_set_ids"] == [6] and rows == [[.001, 92, 6, -6], [.002, 92, 6, -6]]


def test_nodfor_totals_filter_printed_set_id(tmp_path):
    path = write(tmp_path, "nodfor", forces())
    data, header, rows = checked(path, extract(path, "z_total", entity_ids=[5]))
    assert data["entity_metadata"]["scope"] == "nodal_force_set_total"
    assert header == ["time", "entity_id", "z_total"] and rows == [[.001, 5, 5.01], [.002, 5, 7.01]]
    result = extract(path, "z_total", entity_ids=[77])
    assert result["status"] == "failed" and not result["artifacts"]


@pytest.mark.parametrize("component,axis,frame,values", [
    ("z_velocity", "z", "global", [9, 7, 5, 1]),
    ("c_velocity", "c", "principal or user defined local", [-9, -7, -5, -1]),
    ("b_rotation_acceleration", "b-rot", "principal or user defined local", [-12] * 4),
])
def test_rbdout_body_ids_order_and_frame(tmp_path, component, axis, frame, values):
    path = write(tmp_path, "rbdout", motion())
    d, header, rows = checked(path, extract(path, component, entity_ids=[98, 100]))
    assert header == ["time", "entity_id", component]
    assert d["ids"] == [98, 100] and d["stored_columns"] == [1, 0]
    assert d["entity_metadata"]["component_axis"] == axis and d["entity_metadata"]["frame"] == frame
    assert [row[:-1] for row in rows] == [[0, 98], [0, 100], [.1, 98], [.1, 100]]
    assert [row[-1] for row in rows] == values


@pytest.mark.parametrize("name,payload,quantity", [("rbdout", motion, "z_velocity"), ("nodfor", forces, "z_force")])
@pytest.mark.parametrize("options", [{"branch": "nested"}, {"shard": "binout0001"}, {"native_check": True}])
def test_unsupported_modes_fail_before_job_or_native(tmp_path, monkeypatch, name, payload, quantity, options):
    path = write(tmp_path, name, payload())
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service.jobs, "create", lambda *a, **k: pytest.fail("unexpected job"))
    result = service.extract_database(str(path), name, quantity, "u", **options)
    assert result["status"] == "failed" and result["job_id"] is None and not result["artifacts"]
    assert next(iter(options)) in result["error"]["message"]


@pytest.mark.parametrize("name,payload,component", [("rbdout", motion, "z_velocity"), ("nodfor", forces, "z_force")])
def test_input_changed_after_read_never_publishes_verified_artifact(tmp_path, monkeypatch, name, payload, component):
    path = write(tmp_path, name, payload())
    original = reader.read

    def mutate(source, field):
        result = original(source, field)
        source.write_bytes(source.read_bytes() + b"\n")
        return result

    monkeypatch.setattr(reader, "read", mutate)
    result = extract(path, component)
    assert result["status"] == "failed" and not result["artifacts"]
    assert "source changed" in result["error"]["message"]


@pytest.mark.parametrize("sets", [None, [9], [0, 9], [True, 9], [9, 9]])
def test_invalid_node_set_pair_is_never_substituted_by_column_number(sets):
    with pytest.raises(ValueError, match="unique pairs"):
        ResultsTargetTools._columns([7, 7], [[1, 2]], None, "z_force",
                                    dict(scope="nodal_force_group_member", set_ids=sets))


def test_rbdout_csv_and_ascii_are_never_inferred_from_each_other(tmp_path):
    path = write(tmp_path, "rbdout", motion())
    result = extract(path, "z_velocity", source_kind="lspp_csv_export")
    assert result["status"] == "failed" and not result["artifacts"] and result["backend"] == "ls-prepost-csv-export"
    path.write_bytes(b"time,3 Z-vel\n0,0\n")
    result = extract(path, "z_velocity")
    assert result["status"] == "failed" and not result["artifacts"] and result["backend"] == "ls-dyna-ascii"
