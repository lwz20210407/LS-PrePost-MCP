"""Q12 energy_balance.csv sliding_ratio parity with JSON, missing data and zero denominators."""
import csv
import json
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.results import energy, energy_readers
from ls_prepost_mcp.domain.results.energy import EnergyBalanceError, calculate_energy_balance
from ls_prepost_mcp.service import Service


def _run_ascii_check(tmp_path, glstat_text, **kwargs):
    source = tmp_path / "glstat"
    source.write_text(glstat_text, encoding="ascii")
    service = Service(Settings(tmp_path / "jobs", allowed_roots=(tmp_path,)))
    raw = service.check_energy(str(source), "J", include_parts=False, **kwargs)
    return raw, source


def _read_balance_csv(result):
    csv_path = next(
        Path(a["path"]) for a in result["artifacts"] if Path(a["path"]).name == "energy_balance.csv"
    )
    with csv_path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        return reader.fieldnames, list(reader)


def test_series_header_and_csv_export_sliding_ratio_consistent_with_json(tmp_path):
    assert "sliding_ratio" in energy.SERIES_HEADER
    glstat = (
        "time.... 0\ntotal energy.... 100\ninternal energy.... 0\n"
        "sliding interface energy.... 5\nexternal work.... 0\n"
        "time.... 1\ntotal energy.... 100\ninternal energy.... 1e-5\n"
        "sliding interface energy.... 2\nexternal work.... 0\n"
        "time.... 2\ntotal energy.... 100\ninternal energy.... 100\n"
        "sliding interface energy.... -15\nexternal work.... 0\n"
        "time.... 3\ntotal energy.... 100\ninternal energy.... -50\n"
        "sliding interface energy.... 10\nexternal work.... 0\n"
    )
    raw, _ = _run_ascii_check(tmp_path, glstat, sliding_ratio_limit=0.25)
    result = JobResult.model_validate_json(json.dumps(raw, allow_nan=False))
    assert result.status == "succeeded", result.error
    assert result.data["verdict"] == "passed" and result.data["passed"] is True
    assert any("Negative sliding_energy" in w for w in result.warnings)

    fieldnames, rows = _read_balance_csv(raw)
    assert fieldnames == list(energy.SERIES_HEADER)
    assert "sliding_ratio" in fieldnames

    csv_values = [None if row["sliding_ratio"] == "" else float(row["sliding_ratio"]) for row in rows]
    assert csv_values[0] is None  # zero denominator (internal_energy == 0)
    assert csv_values[1] is None  # below ratio_floor * max(|IE|)
    assert csv_values[2] == pytest.approx(0.15)  # abs(-15) / abs(100)
    assert csv_values[3] == pytest.approx(0.20)  # abs(10) / abs(-50)

    defined_vals = [v for v in csv_values if v is not None]
    assert max(defined_vals) == pytest.approx(result.data["screening_ratios"]["max_sliding_energy_ratio"])
    assert max(defined_vals) == pytest.approx(result.data["checks"]["sliding_energy"]["maximum"])
    assert result.data["ratio_defined"]["sliding_energy"] == {
        "defined_samples": len(defined_vals),
        "undefined_samples": csv_values.count(None),
    }


def test_absent_and_partial_missing_sliding_energy_stay_empty_without_fabrication(tmp_path):
    absent_dir = tmp_path / "absent"
    absent_dir.mkdir()
    absent_glstat = (
        "time.... 0\ntotal energy.... 100\ninternal energy.... 100\nexternal work.... 0\n"
        "time.... 1\ntotal energy.... 100\ninternal energy.... 100\nexternal work.... 0\n"
    )
    raw, _ = _run_ascii_check(absent_dir, absent_glstat, sliding_ratio_limit=0.1)
    assert raw["status"] == "partial"
    assert raw["data"]["verdict"] == "incomplete" and raw["data"]["passed"] is None
    assert raw["data"]["screening_ratios"]["max_sliding_energy_ratio"] is None
    assert raw["data"]["ratio_defined"]["sliding_energy"] == {"defined_samples": 0, "undefined_samples": 2}
    _, rows = _read_balance_csv(raw)
    assert [row["sliding_ratio"] for row in rows] == ["", ""]

    partial_dir = tmp_path / "partial"
    partial_dir.mkdir()
    partial_glstat = (
        "time.... 0\ntotal energy.... 100\ninternal energy.... 100\n"
        "sliding interface energy.... -12\nexternal work.... 0\n"
        "time.... 1\ntotal energy.... 100\ninternal energy.... 100\nexternal work.... 0\n"
    )
    raw2, _ = _run_ascii_check(partial_dir, partial_glstat, sliding_ratio_limit=0.2)
    assert raw2["status"] == "partial"
    assert raw2["data"]["verdict"] == "incomplete" and raw2["data"]["passed"] is None
    assert raw2["data"]["screening_ratios"]["max_sliding_energy_ratio"] == pytest.approx(0.12)
    assert raw2["data"]["ratio_defined"]["sliding_energy"] == {"defined_samples": 1, "undefined_samples": 1}
    _, rows2 = _read_balance_csv(raw2)
    assert float(rows2[0]["sliding_ratio"]) == pytest.approx(0.12)
    assert rows2[1]["sliding_ratio"] == ""


def test_missing_or_zero_denominator_never_fabricates_sliding_ratio(tmp_path):
    zero_dir = tmp_path / "zero_ie"
    zero_dir.mkdir()
    zero_glstat = (
        "time.... 0\ntotal energy.... 0\ninternal energy.... 0\n"
        "sliding interface energy.... 5\nexternal work.... 0\n"
        "time.... 1\ntotal energy.... 0\ninternal energy.... 0\n"
        "sliding interface energy.... 10\nexternal work.... 0\n"
    )
    raw, _ = _run_ascii_check(zero_dir, zero_glstat, sliding_ratio_limit=0.1)
    assert raw["status"] == "partial"
    assert raw["data"]["verdict"] == "incomplete" and raw["data"]["passed"] is None
    assert raw["data"]["screening_ratios"]["max_sliding_energy_ratio"] is None
    assert raw["data"]["ratio_defined"]["sliding_energy"] == {"defined_samples": 0, "undefined_samples": 2}
    _, rows = _read_balance_csv(raw)
    assert [row["sliding_ratio"] for row in rows] == ["", ""]

    no_ie_dir = tmp_path / "no_ie"
    no_ie_dir.mkdir()
    no_ie_glstat = (
        "time.... 0\ntotal energy.... 100\nsliding interface energy.... 5\nexternal work.... 0\n"
        "time.... 1\ntotal energy.... 100\nsliding interface energy.... 10\nexternal work.... 0\n"
    )
    raw_no_ie, _ = _run_ascii_check(no_ie_dir, no_ie_glstat, sliding_ratio_limit=0.1)
    assert raw_no_ie["data"]["screening_ratios"]["max_sliding_energy_ratio"] is None
    _, rows_no_ie = _read_balance_csv(raw_no_ie)
    assert [row["sliding_ratio"] for row in rows_no_ie] == ["", ""]

    no_te_dir = tmp_path / "no_te"
    no_te_dir.mkdir()
    no_te_glstat = (
        "time.... 0\ninternal energy.... 100\nsliding interface energy.... -20\n"
        "time.... 1\ninternal energy.... 200\nsliding interface energy.... 10\n"
    )
    raw_no_te, _ = _run_ascii_check(no_te_dir, no_te_glstat)
    assert raw_no_te["status"] == "succeeded"
    assert raw_no_te["data"]["screening_ratios"]["max_sliding_energy_ratio"] == pytest.approx(0.2)
    _, rows_no_te = _read_balance_csv(raw_no_te)
    assert [float(row["sliding_ratio"]) for row in rows_no_te] == pytest.approx([0.2, 0.05])
    assert [row["balance_residual"] for row in rows_no_te] == ["", ""]
    assert [row["relative_residual"] for row in rows_no_te] == ["", ""]


def test_zero_ratio_floor_still_excludes_signed_zero_denominator():
    report = calculate_energy_balance(
        {
            "time": [0.0, 1.0, 2.0],
            "internal_energy": [0.0, -0.0, 1e-20],
            "sliding_energy": [1.0, -1.0, -2e-21],
        },
        units="J",
        ratio_floor=0.0,
    )
    idx = energy.SERIES_HEADER.index("sliding_ratio")
    col = [row[idx] for row in report["series_rows"]]
    assert col[0] is None and col[1] is None
    assert col[2] == pytest.approx(0.2)
    assert report["summary"]["screening_ratios"]["max_sliding_energy_ratio"] == pytest.approx(0.2)
    assert report["summary"]["ratio_defined"]["sliding_energy"] == {
        "defined_samples": 1,
        "undefined_samples": 2,
    }


@pytest.mark.parametrize("bad_data", [
    {"time": [0.0, 1.0], "internal_energy": [100.0, 100.0], "sliding_energy": [1.0, float("nan")]},
    {"time": [0.0, 1.0], "internal_energy": [100.0, 100.0], "sliding_energy": [1.0, float("inf")]},
    {"time": [0.0, 1.0], "internal_energy": [100.0, 100.0], "sliding_energy": [1.0, float("-inf")]},
    {"time": [0.0, 1.0], "internal_energy": [1e-10, 1e-10], "sliding_energy": [1e308, 1e308]},
])
def test_nonfinite_sliding_inputs_and_ratio_overflow_are_rejected(bad_data):
    with pytest.raises(EnergyBalanceError):
        calculate_energy_balance(bad_data, units="J")


def test_nonfinite_ascii_sliding_token_fails_without_csv_artifact(tmp_path):
    glstat = (
        "time.... 0\ninternal energy.... 100\nsliding interface energy.... NaN\n"
        "time.... 1\ninternal energy.... 100\nsliding interface energy.... 5\n"
    )
    raw, _ = _run_ascii_check(tmp_path, glstat)
    assert raw["status"] == "failed"
    assert not raw["artifacts"]


def test_binout_sliding_ratio_csv_matches_json_summary(tmp_path, monkeypatch):
    source = tmp_path / "binout"
    source.touch()
    mock_glstat = {
        "time": [0.0, 1.0, 2.0],
        "total_energy": [100.0, 100.0, 100.0],
        "internal_energy": [0.0, 100.0, 200.0],
        "sliding_energy": [3.0, -10.0, 50.0],
        "external_work": [0.0, 0.0, 0.0],
    }
    monkeypatch.setattr(energy_readers, "read_binout_glstat", lambda _: dict(mock_glstat))
    service = Service(Settings(tmp_path / "jobs", allowed_roots=(tmp_path,)))
    raw = service.check_energy(str(source), "J", input_format="binout", include_parts=False)
    assert raw["status"] == "succeeded", raw.get("error")
    _, rows = _read_balance_csv(raw)
    assert rows[0]["sliding_ratio"] == ""
    assert float(rows[1]["sliding_ratio"]) == pytest.approx(0.1)
    assert float(rows[2]["sliding_ratio"]) == pytest.approx(0.25)
    assert raw["data"]["screening_ratios"]["max_sliding_energy_ratio"] == pytest.approx(0.25)
    assert raw["data"]["ratio_defined"]["sliding_energy"] == {"defined_samples": 2, "undefined_samples": 1}
