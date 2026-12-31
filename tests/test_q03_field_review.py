"""Q03 adversarial readbacks from the independent field review. Offline decoder fixtures."""
import csv
from pathlib import Path

import numpy as np
import pytest

from ls_prepost_mcp.domain.results import export
from ls_prepost_mcp.domain.results import lasso_backend as lb
from tests.test_field_publication import client


def test_scalar_csv_recovers_every_binary64_digit_and_preserves_reader_order(tmp_path, monkeypatch):
    service, path, arrays = client(tmp_path, monkeypatch, 4)
    expected = np.array([0.30373892188072205, np.nextafter(1., 2.), -1.e-108, -0.])
    arrays["element_solid_stress"][0, :, 0] = expected
    result = service.extract_field(str(path), "solid", "sxx", output_format="both", units="Pa")
    assert result["status"] == "succeeded", result["error"]
    assert len(result["artifacts"]) == 2
    assert result["data"]["ids"] == [4, 3, 2, 1]
    assert np.array(result["data"]["values"]).tobytes() == expected.tobytes()
    for item in result["artifacts"]:
        saved = export.read_field(item["path"])
        assert saved["ids"].tolist() == result["data"]["ids"]
        assert saved["values"].shape == (4,) and saved["values"].tobytes() == expected.tobytes()


@pytest.mark.parametrize("fmt", ["none", "both"])
def test_scalar_measurement_metadata_survives_without_an_artifact(tmp_path, monkeypatch, fmt):
    service, path, _ = client(tmp_path, monkeypatch, 3)
    result = service.extract_field(str(path), "solid", "sxx", units="MPa", output_format=fmt)
    assert result["status"] == "succeeded", result["error"]
    assert len(result["artifacts"]) == (0 if fmt == "none" else 2)
    data = result["data"]
    assert data["coordinate_system"] == "as stored"
    assert data["components"] == ["sxx"] and data["state_index_base"] == 1
    assert data["state"] == 1 and data["units"] == "MPa" and data["native_comparison"] is None
    for item in result["artifacts"]:
        saved = export.read_field(item["path"])
        assert saved["meta"] == item["metadata"]
        for key in ("components", "state_index_base", "state", "time", "units", "quantity",
                    "family", "sampling", "backend", "coordinate_system", "native_comparison"):
            assert saved["meta"][key] == data[key]


@pytest.mark.parametrize("bad", [np.inf, -np.inf, np.nan])
@pytest.mark.parametrize("fmt", ["both", "none"])
def test_nonfinite_stored_scalar_refuses_even_outside_the_preview(tmp_path, monkeypatch, bad, fmt):
    service, path, arrays = client(tmp_path, monkeypatch, 8220)
    arrays["element_solid_stress"][0, -1, 0] = bad
    result = service.extract_field(str(path), "solid", "sxx", output_format=fmt)
    assert result["status"] == "failed" and not result["artifacts"]
    assert "Nonfinite" in result["error"]["message"]
    assert [p.name for p in (service.jobs.root / result["job_id"]).iterdir()] == ["job.json"]
    arrays["element_solid_is_alive"][0, -1] = 0
    filtered = service.extract_field(str(path), "solid", "sxx", output_format=fmt)
    assert filtered["status"] == "succeeded" and filtered["data"]["finite_count"] == 8219


@pytest.mark.parametrize("quantity", ["triaxiality", "lode_angle_parameter", "lode_parameter", "lode_angle_rad"])
def test_undefined_hydrostatic_ratios_remain_explicit_nan(tmp_path, monkeypatch, quantity):
    service, path, arrays = client(tmp_path, monkeypatch, 2)
    arrays["element_solid_stress"][0, 0] = [2., 2., 2., 0., 0., 0.]
    result = service.extract_field(str(path), "solid", quantity, output_format="both")
    assert result["status"] == "succeeded" and result["data"]["values"][0] == "nan"
    assert result["data"]["finite_count"] == 1 and result["data"]["extrema"]["max"]["id"] == 1
    for item in result["artifacts"]:
        saved = export.read_field(item["path"])
        assert np.isnan(saved["values"][0]) and saved["values"][1] == result["data"]["values"][1]


@pytest.mark.parametrize("ids", [[3, 3], [3, 0], [-1, 2], [1., 2.]])
def test_invalid_user_id_registry_refused_before_deletion_filter(tmp_path, monkeypatch, ids):
    service, path, arrays = client(tmp_path, monkeypatch, 2)
    arrays["element_solid_ids"] = np.asarray(ids)
    arrays["element_solid_is_alive"][0, -1] = 0
    result = service.extract_field(str(path), "solid", "sxx", output_format="both")
    assert result["status"] == "failed" and not result["artifacts"]
    assert "unique positive" in result["error"]["message"]


def missing_flags(tmp_path, monkeypatch):
    service, path, arrays = client(tmp_path, monkeypatch, 2)
    del arrays["element_solid_is_alive"]
    monkeypatch.setattr(lb, "header", lambda *_: {"deletion_data_stored": False})
    return service, path


@pytest.mark.parametrize("quantity", ["sxx", "stress"])
def test_unknown_deletion_never_writes_an_alive_flag(tmp_path, monkeypatch, quantity):
    service, path = missing_flags(tmp_path, monkeypatch)
    result = service.extract_field(str(path), "solid", quantity, mask="all", units="MPa", output_format="both")
    assert result["status"] == "succeeded" and result["data"]["active_count"] is None
    assert len(result["artifacts"]) == 2
    for item in result["artifacts"]:
        saved = export.read_field(item["path"])
        assert saved["ids"].tolist() == [2, 1] and saved["meta"]["deletion_status"].startswith("unknown")
        assert saved["alive"] is None
        if item["kind"] == "csv":
            lines = Path(item["path"]).read_text(encoding="utf8").splitlines()
            rows = csv.DictReader(line for line in lines if not line.startswith("#"))
            assert [row["alive"] for row in rows] == ["", ""]
        else:
            with np.load(item["path"], allow_pickle=False) as raw:
                assert "alive" not in raw.files
    raw = lb.field(path, "solid", quantity, mask="all")
    assert raw["alive"] is None and raw["deletion_data"] is False


@pytest.mark.parametrize("quantity", ["sxx", "stress"])
@pytest.mark.parametrize("validity", ["alive", "deleted"])
def test_selector_cannot_request_unknown_validity_through_mask_all(tmp_path, monkeypatch, quantity, validity):
    service, path = missing_flags(tmp_path, monkeypatch)
    selector = dict(entity_type="solid", validity=validity, predicate=dict(kind="ids", ids=[2]))
    with pytest.raises(ValueError, match="deletion data"):
        service.extract_field(str(path), "solid", quantity, mask="all", selector=selector, units="MPa")
    assert not service.jobs.list()


@pytest.mark.parametrize("family, quantity, message", [("beam", "sxx", "family"), ("solid", "stress", "units")])
def test_unsupported_request_requires_no_input_fingerprint(tmp_path, monkeypatch, family, quantity, message):
    service, path, _ = client(tmp_path, monkeypatch, 2)
    monkeypatch.setattr(service, "_result_plan", lambda *_: pytest.fail("unexpected file access"))
    with pytest.raises(ValueError, match=message):
        service.extract_field(str(path), family, quantity)
    assert not service.jobs.list()
