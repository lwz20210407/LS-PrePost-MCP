"""One-state field publication must verify values, metadata and both formats together."""
import json
from pathlib import Path

import numpy as np
import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.results import export, lasso_backend
from ls_prepost_mcp.service import Service


def client(tmp_path, monkeypatch, rows):
    source = tmp_path / "d3plot"
    source.write_bytes(b"owned source for a controlled decoder")
    values = np.arange(1 + rows * 6, 1, -1, dtype=float).reshape(1, rows, 6) / 7.
    arrays = dict(timesteps=np.array([0.]), element_solid_ids=np.arange(rows, 0, -1),
                  element_solid_is_alive=np.full((1, rows), 2), element_solid_stress=values)
    monkeypatch.setattr(lasso_backend, "_arrays", lambda *args, **kwargs: arrays)
    monkeypatch.setattr(lasso_backend, "state_times", lambda *_: arrays["timesteps"])
    monkeypatch.setattr(lasso_backend, "header", lambda *_: {"deletion_data_stored": True})
    return Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,))), source, arrays


@pytest.mark.parametrize("quantity", ["sxx", "stress"])
@pytest.mark.parametrize("fault", ["missing_npz", "late_csv", "wrong_value", "wrong_id", "wrong_metadata", "wrong_alive"])
def test_dual_output_failure_cannot_leave_or_publish_a_partial_table(tmp_path, monkeypatch, quantity, fault):
    service, source, _ = client(tmp_path, monkeypatch, 17)
    original = export.export_field

    def altered(raw, path, *, units, fmt):
        if fmt == "npz":
            if fault == "missing_npz":
                raise OSError("second export interrupted")
            if fault == "late_csv":
                path.with_suffix(".csv").write_bytes(b"changed after its initial verification")
            if fault == "wrong_value":
                raw = dict(raw, values=raw["values"] + 2.)
            if fault == "wrong_id":
                raw = dict(raw, ids=raw["ids"][::-1])
            if fault == "wrong_metadata":
                units = "different"
            if fault == "wrong_alive":
                raw = dict(raw, alive=~raw["alive"])
        return original(raw, path, units=units, fmt=fmt)

    monkeypatch.setattr(export, "export_field", altered)
    result = service.extract_field(str(source), "solid", quantity, units="MPa", output_format="both")
    assert result["status"] == "failed" and not result["artifacts"]
    directory = service.jobs.root / result["job_id"]
    assert [p.name for p in directory.iterdir()] == ["job.json"]
    assert service.jobs.get(result["job_id"])["result"] == result


@pytest.mark.parametrize("quantity", ["sxx", "stress"])
def test_dual_formats_are_verified_at_the_original_job_paths(tmp_path, monkeypatch, quantity):
    service, source, arrays = client(tmp_path, monkeypatch, 17)
    result = service.extract_field(str(source), "solid", quantity, units="MPa", output_format="both")
    assert result["status"] == "succeeded", result["error"]
    directory = service.jobs.root / result["job_id"]
    stem = "stress" if quantity == "stress" else "solid_sxx_state_1"
    assert {p.name for p in directory.iterdir()} == {stem + ".csv", stem + ".npz", "job.json"}
    assert {a["kind"] for a in result["artifacts"]} == {"csv", "npz"}
    for artifact in result["artifacts"]:
        path = Path(artifact["path"])
        assert path.parent == directory and artifact["verification"] == "verified"
        decoded = export.read_field(path)
        np.testing.assert_array_equal(decoded["ids"], arrays["element_solid_ids"])
        assert decoded["meta"]["units"] == "MPa" and decoded["alive"].all()
        expected = arrays["element_solid_stress"][0]
        if quantity == "sxx":
            expected = expected[:, 0]
        np.testing.assert_allclose(decoded["values"], expected, rtol=5.e-9, atol=0.)


@pytest.mark.parametrize("quantity", ["sxx", "stress"])
@pytest.mark.parametrize("preexisting", ["csv", "npz"])
def test_existing_files_survive_and_no_other_format_leaks(tmp_path, monkeypatch, quantity, preexisting):
    service, source, _ = client(tmp_path, monkeypatch, 17)
    stem = "stress" if quantity == "stress" else "solid_sxx_state_1"
    saved = f"{stem}.{preexisting}"
    create = service.jobs.create

    def directory_with_older_file(*args, **kwargs):
        directory, manifest = create(*args, **kwargs)
        (directory / saved).write_bytes(b"earlier export")
        return directory, manifest

    monkeypatch.setattr(service.jobs, "create", directory_with_older_file)
    result = service.extract_field(str(source), "solid", quantity, units="MPa", output_format="both")
    assert result["status"] == "failed" and not result["artifacts"]
    directory = service.jobs.root / result["job_id"]
    assert {p.name for p in directory.iterdir()} == {saved, "job.json"}
    assert (directory / saved).read_bytes() == b"earlier export"


@pytest.mark.parametrize("quantity", ["sxx", "stress"])
def test_first_format_rolls_back_on_late_disk_error(tmp_path, monkeypatch, quantity):
    service, source, _ = client(tmp_path, monkeypatch, 17)
    original = Path.open
    hits = []

    def disk_fault(path, mode="r", *args, **kwargs):
        if mode == "xb" and path.suffix == ".npz":
            assert path.with_suffix(".csv").is_file()
            hits.append(path.name)
            raise OSError("injected disk fault")
        return original(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", disk_fault)
    result = service.extract_field(str(source), "solid", quantity, units="MPa", output_format="both")
    assert len(hits) == 1 and result["status"] == "failed" and not result["artifacts"]
    directory = service.jobs.root / result["job_id"]
    assert [p.name for p in directory.iterdir()] == ["job.json"]


@pytest.mark.parametrize("rows, fmt", [(8192, "csv"), (8193, "both"), (8193, "none")])
def test_scalar_payload_bounds_are_explicit_and_do_not_shorten_saved_data(tmp_path, monkeypatch, rows, fmt):
    service, source, arrays = client(tmp_path, monkeypatch, rows)
    result = service.extract_field(str(source), "solid", "sxx", units="MPa", output_format=fmt)
    assert result["status"] == "succeeded", result["error"]
    data = result["data"]
    assert data["row_count"] == data["active_count"] == data["finite_count"] == rows
    assert data["extrema"]["max"]["id"] == rows and data["extrema"]["min"]["id"] == 1
    if rows <= 8192:
        assert data["ids"] == arrays["element_solid_ids"].tolist()
        assert len(data["values"]) == len(data["alive"]) == rows
    else:
        assert {"ids", "values", "alive"}.isdisjoint(data) and data["preview_truncated"]
        assert data["preview"]["ids"] == arrays["element_solid_ids"][:20].tolist()
        assert len(data["preview"]["values"]) == len(data["preview"]["alive"]) == 20
        assert len(json.dumps(data, allow_nan=False)) < 10_000
        assert "CSV" in data["full_data"] and ("not requested" in data["full_data"]) == (fmt == "none")
    assert len(result["artifacts"]) == {"none": 0, "csv": 1, "both": 2}[fmt]
    for a in result["artifacts"]:
        decoded = export.read_field(a["path"])
        np.testing.assert_array_equal(decoded["ids"], arrays["element_solid_ids"])
        np.testing.assert_allclose(decoded["values"], arrays["element_solid_stress"][0, :, 0], rtol=5.e-9, atol=0.)
