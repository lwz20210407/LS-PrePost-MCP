"""Q03 six-component extraction through the existing shared reader/exporter."""
import numpy as np
import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.results import export as exp
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.service import Service
from tests.test_field_metrics import write_synthetic

pytest.importorskip("lasso.dyna")


@pytest.fixture
def model(tmp_path):
    folder = tmp_path / "source"
    folder.mkdir()
    return write_synthetic(folder / "d3plot")


@pytest.mark.parametrize("family,parts,ids,expected", [
    ("solid", [7], [10, 20], [[200,0,0,0,0,0], [0,0,0,60,0,0]]),
    ("shell", [300], [101,102], [[300,0,0,0,0,0], [0,0,0,80,0,0]]),
])
def test_six_components_export_and_shared_readback(model, tmp_path, family, parts, ids, expected):
    service = Service(Settings(tmp_path / "work", allowed_roots=(model.parent,)))
    result = service.extract_field(str(model), family, "stress", state=3, mask="all",
                                   units="MPa", output_format="both", part_ids=parts)
    assert result["status"] == "succeeded", result.get("error")
    assert result["data"]["components"] == list(lb.STRESS)
    assert result["data"]["shape"] == [2,6]
    assert result["data"]["state"] == 3 and result["data"]["time"] == 1
    assert len(result["artifacts"]) == 2
    for artifact in result["artifacts"]:
        back = exp.read_field(artifact["path"])
        assert back["ids"].tolist() == ids
        np.testing.assert_array_equal(back["values"], expected)
        assert back["alive"].tolist() == [True,False]
        assert back["meta"]["components"] == list(lb.STRESS)
        assert back["meta"]["units"] == "MPa" and back["meta"]["state_index_base"] == 1
        assert back["meta"]["sampling"]["kind"] == "mean_stored_points"


def test_shared_reader_tensor_uses_one_existing_array_load(model, monkeypatch):
    original = lb._arrays
    calls = []

    def arrays(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(lb, "_arrays", arrays)
    result = lb.field(model, "solid", "stress", state=2, mask="all", part_ids=[7])
    assert len(calls) == 1 and result["values"].shape == (2,6)
    assert result["extrema"]["sxy"]["max"]["id"] == 20


@pytest.mark.parametrize("mask,expected", [("alive",[30,40]),("deleted",[])])
def test_tensor_masks_empty_shape_and_unknown_deletion(model, tmp_path, mask, expected):
    service = Service(Settings(tmp_path / "work", allowed_roots=(model.parent,)))
    result = service.extract_field(str(model), "solid", "stress", state=3, mask=mask,
                                   part_ids=[9], units="MPa", output_format="both")
    assert result["status"] == "succeeded", result.get("error")
    for artifact in result["artifacts"]:
        back = exp.read_field(artifact["path"])
        assert back["ids"].tolist() == expected and back["values"].shape == (len(expected),6)


def test_tensor_units_required_before_job_creation(model, tmp_path):
    service = Service(Settings(tmp_path / "work", allowed_roots=(model.parent,)))
    with pytest.raises(ValueError, match="units"):
        service.extract_field(str(model), "solid", "stress", mask="all")
    assert not service.jobs.list()


@pytest.mark.parametrize("fault", [
    None, "missing_id", "duplicate_id", "value", "state", "time", "near_time", "extra_field",
    "duplicate_column", "failed", "underscore", "fullwidth", "underflow", "time_underscore",
])
def test_native_check_compares_independent_export_without_replacing_reader_values(model, tmp_path, monkeypatch, fault):
    import csv
    import hashlib

    service = Service(Settings(tmp_path / "work", allowed_roots=(model.parent,)))

    def native(path, family, ids, states, fields, sampling, units):
        assert family == "solid" and ids == [10,20] and states == [3] and sampling == "mid"
        directory, manifest = service.jobs.create("native-test", {})
        output = directory / "results.csv"
        rows = [[3,1.,10,200.,0.,0.,0.,0.,0.], [3,1.,20,0.,0.,0.,60.,0.,0.]]
        if fault == "missing_id":
            rows.pop()
        elif fault == "duplicate_id":
            rows.append(rows[0])
        elif fault == "value":
            rows[0][3] = 999
        elif fault == "state":
            rows[0][0] = 2
        elif fault == "time":
            rows[0][1] = 0.5
        elif fault == "near_time":
            rows[0][1] = 1.0000005
        elif fault == "underscore":
            rows[0][3] = "2_00"
        elif fault == "fullwidth":
            rows[0][3] = "\uff12\uff10\uff10"
        elif fault == "underflow":
            rows[0][4] = "1e-999"
        elif fault == "time_underscore":
            rows[0][1] = "1_0e-1"
        if fault == "extra_field":
            rows[0].append(7.)
        if fault == "duplicate_column":
            fields = [*fields, fields[-1]]
            for row in rows:
                row.append(row[-1])
        with output.open("w", newline="", encoding="utf8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["state", "time", "entity_id", *fields])
            writer.writerows(rows)
        return {"status": "failed" if fault == "failed" else "succeeded", "job_id": manifest["job_id"],
                "error": {"message":"native failed"} if fault == "failed" else None,
                "artifacts": [{"kind":"csv","path":str(output),"sha256":hashlib.sha256(output.read_bytes()).hexdigest()}]}

    monkeypatch.setattr(service, "extract_native_fields", native)
    result = service.extract_field(str(model), "solid", "stress", state=3, mask="all", units="MPa",
                                   part_ids=[7], native_check=True)
    assert result["status"] == ("failed" if fault else "succeeded")
    if fault:
        assert result["error"] and not result["artifacts"]
    else:
        assert result["data"]["native_comparison"]["max_absolute_error"] == 0
        assert result["data"]["native_comparison"]["time_rtol"] == 2e-7
        assert result["data"]["backend"].startswith("lasso")
        assert result["data"]["native_comparison"]["backend"] == "lsprepost"


def test_native_tensor_keeps_exact_zeros_and_representable_subnormals(tmp_path):
    from ls_prepost_mcp.fringe_sampling import _table

    path = tmp_path / "native.csv"
    path.write_text("state,time,entity_id,stress_x,stress_y,stress_z,stress_xy,stress_yz,stress_zx\n"
                    "1,0.0E-999,42,-0.0E-999,+0e+999,5e-324,-5E-324,.5,2.\n", encoding="ascii")
    row, = _table(path, [42], 1, 0.0)
    assert row.tolist() == [-0.0, 0.0, 5e-324, -5e-324, 0.5, 2.0]
    assert np.signbit(row[0]) and not np.signbit(row[1])


@pytest.mark.parametrize("time, stress", [
    ("1e-999", "0"), ("0", "-0.1e-999"), ("0", "1e999"), ("0", "NaN"),
    ("0", "0e+"), ("0", "0_0"), ("\u0660", "0"),
])
def test_invalid_native_tensor_numbers_do_not_match_zero(tmp_path, time, stress):
    from ls_prepost_mcp.fringe_sampling import _table

    path = tmp_path / "native.csv"
    path.write_text("state,time,entity_id,stress_x,stress_y,stress_z,stress_xy,stress_yz,stress_zx\n"
                    f"1,{time},42,0,0,0,0,0,{stress}\n", encoding="utf8")
    with pytest.raises(ValueError, match="native tensor"):
        _table(path, [42], 1, 0.0)


def test_stored_point_changes_values_without_claiming_layer_equivalence(model, tmp_path, monkeypatch):
    original = lb._arrays(model)
    stress = np.repeat(original["element_shell_stress"], 3, axis=2)
    stress[:,:,1,:] += 10
    stress[:,:,2,:] += 20
    original["element_shell_stress"] = stress
    monkeypatch.setattr(lb, "_arrays", lambda *a, **k: original)
    service = Service(Settings(tmp_path / "work", allowed_roots=(model.parent,)))
    rows=[]
    for point in (1,2,3):
        result = service.extract_field(str(model), "shell", "stress", state=3, mask="all", units="MPa", stored_point=point)
        assert result["status"] == "succeeded", result.get("error")
        rows.append(result["data"]["preview"]["values"])
        assert result["data"]["sampling"]["index"] == point
        assert result["data"]["sampling"]["native_layer_equivalence"] == "not inferred"
    assert rows[0] != rows[1] != rows[2]
    bad=service.extract_field(str(model), "shell", "stress", state=3, mask="all", units="MPa", stored_point=4)
    assert bad["status"] == "failed" and not bad["artifacts"]


def test_family_changes_cannot_publish_verified_tensor_artifacts(model, tmp_path, monkeypatch):
    service = Service(Settings(tmp_path / "work", allowed_roots=(model.parent,)))
    original = exp.export_field

    def changed(*args, **kwargs):
        result = original(*args, **kwargs)
        model.write_bytes(model.read_bytes()+b"changed")
        return result

    monkeypatch.setattr(exp, "export_field", changed)
    result=service.extract_field(str(model), "solid", "stress", units="MPa", mask="all")
    assert result["status"] == "failed" and not result["artifacts"]
    assert "family changed" in result["error"]["message"]


def test_native_user_id_conditions_fit_scl_physical_lines_without_losing_ids():
    import re

    from ls_prepost_mcp.native_results import field_script

    ids = list(range(1_999_998_000, 1_999_999_000))
    script = field_script("solid", ids, [2], ["stress_x"], "0")
    assert max(map(len, script.splitlines())) < 512
    assert [int(v) for v in re.findall(r"(?<!\w)uid==([0-9]+)", script)] == ids
    assert "keep_uid=0;" in script and "if(keep_uid==1)" in script


def test_tensor_does_not_invent_deletion_flags(model, tmp_path, monkeypatch):
    arrays=lb._arrays(model)
    arrays.pop("element_solid_is_alive")
    monkeypatch.setattr(lb, "_arrays", lambda *a, **k: arrays)
    service=Service(Settings(tmp_path / "work", allowed_roots=(model.parent,)))
    for mask in ("alive", "deleted"):
        result=service.extract_field(str(model), "solid", "stress", units="MPa", mask=mask)
        assert result["status"]=="failed" and not result["artifacts"]
    result=service.extract_field(str(model), "solid", "stress", units="MPa", mask="all")
    assert result["status"]=="succeeded" and result["data"]["active_count"] is None
    assert "unknown" in result["artifacts"][0]["metadata"]["deletion_status"]


def test_tensor_full_data_stays_in_artifacts_and_preview_is_bounded(model, tmp_path, monkeypatch):
    arrays=lb._arrays(model)
    arrays["element_solid_ids"]=np.arange(1,31)
    arrays["element_solid_stress"]=np.ones((3,30,1,6))
    arrays["element_solid_is_alive"]=np.ones((3,30))
    monkeypatch.setattr(lb, "_arrays", lambda *a, **k: arrays)
    service=Service(Settings(tmp_path / "work", allowed_roots=(model.parent,)))
    result=service.extract_field(str(model), "solid", "stress", units="MPa", mask="all")
    assert result["status"]=="succeeded" and result["data"]["shape"]==[30,6]
    assert result["data"]["preview_truncated"] and len(result["data"]["preview"]["values"])==20
    assert exp.read_field(result["artifacts"][0]["path"])["values"].shape==(30,6)


def test_tensor_nonfinite_returned_values_fail_without_artifacts(model, tmp_path, monkeypatch):
    arrays=lb._arrays(model)
    arrays["element_solid_stress"][-1,0,0,0]=np.nan
    monkeypatch.setattr(lb, "_arrays", lambda *a, **k: arrays)
    service=Service(Settings(tmp_path / "work", allowed_roots=(model.parent,)))
    result=service.extract_field(str(model), "solid", "stress", units="MPa", mask="all")
    assert result["status"]=="failed" and not result["artifacts"] and "Nonfinite" in result["error"]["message"]
