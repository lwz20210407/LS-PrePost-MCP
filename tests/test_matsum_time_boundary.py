"""Unsupported MATSUM time separators cannot merge two time blocks."""
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.results.energy import EnergyBalanceError
from ls_prepost_mcp.domain.results.energy_readers import read_ascii_matsum, read_ascii_matsum_details
from ls_prepost_mcp.service import Service


def files(root, header):
    glstat = root / "glstat"
    glstat.write_text("time.... 0\ntotal energy.... 1\nexternal work.... 0\n"
                      "time.... 1\ntotal energy.... 1\nexternal work.... 0\n", encoding="ascii")
    matsum = root / "matsum"
    matsum.write_text("time=0\nmat.#=10 inten=1 kinen=2 hgeng=3\n"
                      f"{header}\nmat.#=20 inten=2 kinen=3 hgeng=4\n", encoding="ascii")
    return glstat, matsum


@pytest.mark.parametrize("header", [
    "time: 1", "time : 1", "time:1", "time.... 1", "Time.1", " TIME : +1D-3",
    "time : -.12E+2", "time,1", "time; 1", "time: NaN", "time: 1 damaged", "time:",
])
def test_unsupported_time_header_cannot_assign_part_20_to_time_zero(tmp_path, header):
    _, path = files(tmp_path, header)
    for read in (read_ascii_matsum, read_ascii_matsum_details):
        with pytest.raises(EnergyBalanceError, match="Malformed MATSUM time"):
            read(path)


@pytest.mark.parametrize("header", ["time: 1", "time.... 1"])
def test_matsum_invalid_time_is_rejected_before_any_merged_table_can_be_published(tmp_path, header):
    glstat, matsum = files(tmp_path, header)
    service = Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,)))
    explicit = service.check_energy(str(glstat), "J", matsum_path=str(matsum))
    automatic = service.check_energy(str(glstat), "J")
    selected = service.extract_database(str(matsum), "matsum", "hourglass_energy", "J")
    for result in (explicit, selected):
        assert result["status"] == "failed" and not result["artifacts"]
        assert "Malformed MATSUM time" in result["error"]["message"]
    assert automatic["status"] == "partial" and automatic["data"]["passed"] is None
    assert "Malformed MATSUM time" in automatic["data"]["part_error"]
    assert not automatic["data"]["parts"]
    assert {Path(a["path"]).name for a in automatic["artifacts"]} == {"energy_balance.csv", "summary.json"}


@pytest.mark.parametrize("header", ["time=1", " TIME \t= +1D0 ", "Time = .1E+1"])
def test_material_time_guard_keeps_valid_variants_titles_and_legends(tmp_path, header):
    _, path = files(tmp_path, header)
    notes = ("Time: 1999\n{BEGIN LEGEND}\ntime: 1998\n{END LEGEND}\n"
             "Time spent by the output writer\nTime: elapsed during calculation\n")
    path.write_text(notes + path.read_text(encoding="ascii") + "Time: elapsed during calculation\n",
                    encoding="ascii")
    parts = read_ascii_matsum(path)
    details = read_ascii_matsum_details(path)
    assert details["parts"] == parts and not details["issues"]
    assert parts[10]["time"] == [0.] and parts[20]["time"] == [1.]
