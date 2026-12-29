"""A broken MATSUM header cannot transfer its continuation to the preceding part."""
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.results import energy_readers
from ls_prepost_mcp.service import Service

BROKEN = [
    "mat.#BAD", "mat.#: BAD", "mat#=20", "mat .#=20", "MAT . # = 20", "mat# 20",
    "mat.=20", "mat=20", "mat.#= BAD", "mat.#=20suffix", "mat.# BAD", "mat.# ",
]


def fixture_files(folder, header):
    global_data = folder / "glstat"
    global_data.write_text("time.... 0\ntotal energy.... 100\nexternal work.... 0\n", encoding="ascii")
    parts = folder / "matsum"
    parts.write_text(f"time=0\nmat.#=10 inten=40 kinen=2\n{header}\nhgeng=99\nmat.#=30 inten=7 kinen=3\nhgeng=4\n",
                     encoding="ascii")
    return global_data, parts


@pytest.mark.parametrize("header", BROKEN)
def test_invalid_part_header_clears_the_diagnostic_cursor(tmp_path, header):
    _, path = fixture_files(tmp_path, header)
    details = energy_readers.read_ascii_matsum_details(path)
    assert details["issues"] and "identifier" in details["issues"][0]
    assert list(details["parts"]) == [10, 30]
    assert details["parts"][10]["hourglass_energy"] is None
    assert details["parts"][30]["hourglass_energy"] == [4.]
    with pytest.raises(energy_readers.EnergyBalanceError, match="identifier"):
        energy_readers.read_ascii_matsum(path)


@pytest.mark.parametrize("header", ["mat.#BAD", "mat.#: BAD", "mat#=20", "mat .#=20"])
def test_header_damage_never_publishes_misattributed_energy(tmp_path, header):
    glstat, parts = fixture_files(tmp_path, header)
    service = Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,)))
    explicit = service.check_energy(str(glstat), "J", matsum_path=str(parts))
    automatic = service.check_energy(str(glstat), "J")
    database = service.extract_database(str(parts), "matsum", "hourglass_energy", "J")
    for result in (explicit, database):
        assert result["status"] == "failed" and not result["artifacts"]
        assert "identifier" in result["error"]["message"]
    assert automatic["status"] == "partial" and not automatic["data"]["parts"]
    assert "identifier" in automatic["data"]["part_error"] and automatic["data"]["passed"] is None
    assert {Path(a["path"]).name for a in automatic["artifacts"]} == {"energy_balance.csv", "summary.json"}


@pytest.mark.parametrize("header", ["mat.#=20", "  MAT. # = +20 ", "\tMaT.\t#=020", "mat.# = 20 inten=3D+0"])
def test_valid_material_variants_keep_their_own_continuations(tmp_path, header):
    prose = ("mat.#BAD is a title before the first time block\n{BEGIN LEGEND}\nmat.#= BAD\n{END LEGEND}\n"
             "time=0\nmat.#=10 inten=1\nMaterial #20 in the model\nmat. properties\n"
             "Time spent by the output writer\nhgeng=2\n")
    path = tmp_path / "matsum"
    path.write_text(prose + header + "\nhgeng=9\n", encoding="ascii")
    meta = energy_readers.read_ascii_matsum_details(path)
    assert not meta["issues"]
    parts = energy_readers.read_ascii_matsum(path)
    assert parts == meta["parts"] and list(parts) == [10, 20]
    assert parts[10]["hourglass_energy"] == [2.] and parts[20]["hourglass_energy"] == [9.]
