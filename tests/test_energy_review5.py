"""Q12 fifth review. Damaged input must never silently change attribution or give a false conclusion."""
import csv
import json
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.results import energy_readers
from ls_prepost_mcp.domain.results.lasso_backend import MissingComponentError, ResultsError
from ls_prepost_mcp.service import Service

VALID = ("time.... 0\ntotal energy.... 100\ninternal energy.... 100\nexternal work.... 0\n"
         "time.... 1\ntotal energy.... 100\ninternal energy.... 100\nexternal work.... 0\n")


def run(root, history=VALID, part=None, **params):
    target = root / "glstat"
    target.write_text(history, encoding="ascii")
    if part is not None:
        companion = root / "matsum"
        companion.write_text(part, encoding="ascii")
        params["matsum_path"] = str(companion)
    service = Service(Settings(root / "work", allowed_roots=(root,)))
    result = service.check_energy(str(target), "J", include_parts=part is not None, **params)
    if result.get("job_id"):
        folder = service.jobs.root / result["job_id"]
        assert json.loads((folder / "job.json").read_bytes())["result"] == result
    if result["artifacts"]:
        assert json.loads((folder / "summary.json").read_bytes()) == result["data"]
    return result


def table(result, name="energy_balance.csv"):
    target, = [Path(item["path"]) for item in result["artifacts"] if Path(item["path"]).name == name]
    with target.open(encoding="utf8", newline="") as stream:
        return list(csv.DictReader(stream))


@pytest.mark.parametrize("times", [(1, 0), (0, 0)])
@pytest.mark.parametrize("limit", [None, .01])
def test_no_initial_reference_on_invalid_global_axis(tmp_path, times, limit):
    history = "".join(f"time.... {t}\ntotal energy.... {te}\nexternal work.... 0\n"
                      for t, te in zip(times, (100, 50), strict=True))
    result = run(tmp_path, history, residual_ratio_limit=limit)
    data = result["data"]
    assert result["status"] == "partial" and data["time_monotonic"] is False
    assert data["checks"]["energy_balance"]["passed"] is None
    assert data["passed"] is None
    assert data["verdict"] == ("incomplete" if limit else "metrics_only_no_thresholds")
    balance = data["balance_residual"]
    assert balance["max_absolute_residual"] is balance["max_relative_residual"] is balance["final_residual"] is None
    assert balance["undefined_samples"] == 2
    rows = table(result)
    assert [float(r["time"]) for r in rows] == list(times)
    assert [float(r["total_energy"]) for r in rows] == [100, 50]
    assert all(r["balance_residual"] == r["relative_residual"] == "" for r in rows)


@pytest.mark.parametrize("total,conflict", [(12, False), (15, True)])
def test_recorded_erosion_total_kept_and_conflict_diagnosed(tmp_path, total, conflict):
    history = VALID + (f"eroded energy.... {total}\neroded kinetic energy.... 3\n"
                       "eroded internal energy.... 4\neroded hourglass energy.... 5\n")
    result = run(tmp_path, history)
    rows = table(result)
    assert rows[0]["eroded_energy"] == "" and float(rows[1]["eroded_energy"]) == total
    assert [float(r["balance_residual"]) for r in rows] == [0., 0.]
    assert result["data"]["passed"] is None
    warnings = [w for w in result["warnings"] if "component sum" in w and "eroded_energy" in w]
    assert len(warnings) == int(conflict)
    if conflict:
        assert "state 2" in warnings[0] and "15" in warnings[0] and "12" in warnings[0]


def test_exceeded_limit_does_not_complete_an_unmeasured_request(tmp_path):
    history = VALID.replace("external work.... 0", "kinetic energy.... 50")
    result = run(tmp_path, history, kinetic_ratio_limit=.1, residual_ratio_limit=.01)
    data = result["data"]
    assert result["status"] == "partial"
    assert data["verdict"] == "exceeded" and data["passed"] is False
    assert data["checks"]["kinetic_energy"]["status"] == "failed"
    assert data["checks"]["energy_balance"]["status"] == "not_applicable"
    assert all(row["balance_residual"] == "" and float(row["kinetic_ratio"]) == .5 for row in table(result))


@pytest.mark.parametrize("header", ["mat.#= BAD", "mat.# BAD", "mat. # UNKNOWN"])
def test_bad_part_header_cannot_pass_values_to_the_previous_part(tmp_path, header):
    result = run(tmp_path, part=f"time=0\nmat.#=10 inten=40\n{header}\nhgeng=99\n")
    assert result["status"] == "failed" and "MATSUM" in result["error"]["message"]
    assert not result["artifacts"]


def test_preserve_unknown_eroded_he_separately_from_documented_eroded_hg(tmp_path):
    part = "time=0\nmat.#=10 inten=8 eroded_he=99\ntime=1\nmat.#=10 inten=9 eroded_he=2 eroded_hg=3\n"
    result = run(tmp_path, part=part)
    assert result["status"] == "succeeded" and result["data"]["passed"] is None
    rows = table(result, "part_energy.csv")
    assert rows[0]["eroded_hourglass_energy"] == "" and float(rows[1]["eroded_hourglass_energy"]) == 3.
    assert len([w for w in result["warnings"] if "eroded_he" in w and "unmapped" in w]) == 1


def test_explicit_binary_request_reports_energy_input_error(tmp_path):
    result = run(tmp_path, input_format="binout")
    assert result["status"] == "failed" and not result["job_id"] and not result["artifacts"]
    assert "binout" in result["error"]["message"] and "extract_database" not in result["error"]["message"]


@pytest.mark.parametrize("error", [ResultsError, MissingComponentError])
def test_missing_and_conflicting_binary_matsum_are_distinct(tmp_path, monkeypatch, error):
    source = tmp_path / "binout"
    source.write_bytes(bytes([8, 8, 8, 1, 1, 0, 0, 0]))

    def broken(_path):
        raise error("conflicting sources" if error is ResultsError else "not recorded")

    monkeypatch.setattr(energy_readers, "read_binout_matsum", broken)
    monkeypatch.setattr(energy_readers, "read_binout_glstat", lambda _: {"time": [0., 1.], "total_energy": [10., 9.]})
    service = Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,)))
    result = service.check_energy(str(source), "J", input_format="binout")
    if error is ResultsError:
        assert result["status"] == "failed" and not result["artifacts"]
        assert "conflicting sources" in result["error"]["message"]
    else:
        assert result["status"] == "partial" and result["data"]["part_status"] == "unavailable"
