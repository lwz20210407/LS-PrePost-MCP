"""Cross-file identity and damaged MATSUM inputs in check_energy."""
import csv
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.results.energy import EnergyBalanceError
from ls_prepost_mcp.domain.results.energy_readers import read_ascii_matsum
from ls_prepost_mcp.service import Service


def run(tmp_path, content, *, explicit=False, screening=True):
    glstat = tmp_path / "glstat"
    glstat.write_text("".join(
        f"time.... {time}\ntotal energy.... 100\ninternal energy.... 100\nexternal work.... 0\n"
        for time in (0, 1, 2)), encoding="ascii")
    m = tmp_path / "matsum"
    m.write_text(content, encoding="ascii")
    service = Service(Settings(tmp_path / "jobs", allowed_roots=(tmp_path,)))
    return service.check_energy(str(glstat), "J", residual_ratio_limit=.01 if screening else None,
                                matsum_path=str(m) if explicit else None)


@pytest.mark.parametrize("bad", [
    "mat.#= bad kinen= 98", "mat.#= 1X kinen= 98", "mat.# 71 kinen= 98",
    "mat.#= 5 mat.#= 7 kinen= 98", "mat.#= 9X\nhgeng= 5", "time = 2 kinen= 4",
    "mat.#= 1.0 kinen= 98", "mat.#= 2 kinen= 1_2", "mat.#= 2 kinen= 2e-400",
    "mat.#= 2 kinen=", "mat.#= 2 hgeng= 4 hgeng= 7",
])
def test_reject_damaged_records_before_part_attribution(tmp_path, bad):
    source = tmp_path / "matsum"
    source.write_text(f"time=0\nmat.#= 10 inten= 8\n{bad}\n", encoding="ascii")
    with pytest.raises(EnergyBalanceError):
        read_ascii_matsum(source)


@pytest.mark.parametrize("explicit", [True, False])
def test_invalid_part_input_never_publishes_corrupted_part_rows(tmp_path, explicit):
    result = run(tmp_path, "time=0\nmat.#= 10 inten= 8\nmat.#= damaged kinen= 9\n", explicit=explicit)
    if explicit:
        assert result["status"] == "failed" and "MATSUM" in str(result["error"])
        assert not result["artifacts"]
    else:
        assert result["status"] == "partial"
        assert not result["data"]["parts"] and "MATSUM" in result["data"]["part_error"]
        assert result["data"]["passed"] is None
        assert all(Path(a["path"]).name != "part_energy.csv" for a in result["artifacts"])


@pytest.mark.parametrize("screening", [True, False])
def test_disjoint_part_times_keep_rows_and_prevent_false_success(tmp_path, screening):
    result = run(tmp_path, "time=0\nmat.#= 10 inten= 5\ntime=4\nmat.#= 20 inten= 7\n", screening=screening)
    assert result["status"] == "partial"
    data = result["data"]
    assert data["passed"] is None and data["part_status"] == "incomplete"
    assert data["parts"]["10"]["overlaps_global_time"] is True
    assert data["parts"]["20"]["overlaps_global_time"] is False
    assert any("part 20" in w and "GLSTAT" in w for w in result["warnings"])
    if screening:
        assert data["global_verdict"] == "passed" and data["verdict"] == "incomplete"
    table = next(Path(a["path"]) for a in result["artifacts"] if Path(a["path"]).name == "part_energy.csv")
    with table.open(encoding="utf8", newline="") as stream:
        assert [(r["part_id"], float(r["time"])) for r in csv.DictReader(stream)] == [("10", 0.), ("20", 4.)]


def test_independent_sampling_and_legend_are_supported(tmp_path):
    result = run(tmp_path, "{BEGIN LEGEND}\nmat.#= sample\n{END LEGEND}\n"
                 "time=5.0D-1\nmat. #=10 inten=8\nhgeng=2\ntime=1.5\nmat.#= 10 inten=9\n")
    assert result["status"] == "succeeded" and result["data"]["passed"] is True
    assert result["data"]["parts"]["10"]["time_range"] == [0.5, 1.5]
