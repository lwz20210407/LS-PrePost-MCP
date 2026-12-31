"""Q05 compares the requested samples and preserves ambiguity about native layers."""
import hashlib

import numpy as np
import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.service import Service


def run_history(tmp_path, monkeypatch, *, header="state,time,entity_id,stress_x", row="1,0,17,0",
                value=0.0, point=1, other=0.0):
    source = tmp_path / "d3plot"
    source.write_bytes(b"two-state shell sampling fixture")
    stress = np.zeros((2, 1, 3, 6))
    stress[:, 0, :, 0] = [[0.0] * 3, [value, other, value]]
    arrays = dict(timesteps=np.array([0., 1.]), element_shell_ids=np.array([17]),
                  element_shell_stress=stress, element_shell_is_alive=np.ones((2, 1)))
    monkeypatch.setattr(lb, "_arrays", lambda *a, **kw: arrays)
    service = Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,)))
    artifact = tmp_path / "native.csv"
    second = ("9," if header.count(",") == 4 else "") + f"2,1,17,{value}"
    artifact.write_text(f"{header}\n{row}\n{second}\n", encoding="utf8")

    def sample(path, domain, ids, states, fields, sampling, units):
        assert (domain, ids, states, fields, sampling) == ("shell", [17], [1, 2], ["stress_x"], "mid")
        return dict(status="succeeded", job_id="native", artifacts=[dict(
            kind="csv", path=str(artifact), sha256=hashlib.sha256(artifact.read_bytes()).hexdigest())])

    monkeypatch.setattr(service, "extract_native_fields", sample)
    result = service.extract_history(str(source), "shell", "sxx", [17], units="as_stored", time_units="s",
                                     stored_point=point, native_check=True, native_sampling="mid")
    return result, service.jobs.root / result["job_id"]


@pytest.mark.parametrize("row", [
    "1,0,17,1e-999", "1,0,17,-1e-999", "1,0,17,０", "1,0,17,0_0", "1,0,17, 0",
    "1,0_0,17,0", "1,1e-999,17,0", "1,0,1_7,0", "1,0,１７,0", "１,0,17,0", "1,0,17,0,9",
])
def test_invalid_native_token_cannot_verify_a_zero_history(tmp_path, monkeypatch, row):
    result, job = run_history(tmp_path, monkeypatch, row=row)
    assert result["status"] == "failed", result.get("error")
    assert not result["artifacts"] and not list(job.glob("*.csv"))


@pytest.mark.parametrize("key", ["state", "entity_id", "time", "stress_x"])
def test_duplicate_native_columns_cannot_overwrite_conflicting_data(tmp_path, monkeypatch, key):
    result, job = run_history(tmp_path, monkeypatch, header=key + ",state,time,entity_id,stress_x",
                              row="9,1,0,17,0")
    assert result["status"] == "failed"
    assert not result["artifacts"] and not list(job.glob("*.csv"))


@pytest.mark.parametrize("point", [1, 3])
@pytest.mark.parametrize("value,other", [(0.0, 0.0), (200., -1.)])
def test_agreement_cannot_identify_a_layer_even_when_only_two_points_match(tmp_path, monkeypatch, point, value, other):
    result, _ = run_history(tmp_path, monkeypatch, point=point, value=value, other=other, row="1,0,17,-0.0E-999")
    assert result["status"] == "succeeded", result.get("error")
    data = result["data"]
    spec = data["curves"][0]["sampling_spec"]
    assert spec["index"] == point and spec["count"] == 3 and spec["native_layer_equivalence"] == "not inferred"
    proof = data["native_comparison"]
    assert proof["native_sampling"] == "mid" and proof["max_absolute_error"] == 0
    assert proof["sampling_scope"] == "values at requested states only"
    assert proof["native_layer_equivalence"] == "not inferred"
    assert proof["zero_reference_curve_ids"] == ([17] if value == 0.0 else [])
    assert proof["value_atol_by_entity"]["17"] == 1e-6 * abs(value)


def test_agreement_at_zero_only_does_not_hide_a_later_mismatch(tmp_path, monkeypatch):
    result, job = run_history(tmp_path, monkeypatch, point=2, value=200., other=-1.)
    assert result["status"] == "failed" and "disagreement" in result["error"]["message"]
    assert not result["artifacts"] and not list(job.glob("*.csv"))
