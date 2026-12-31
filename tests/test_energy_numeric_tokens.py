"""A nonzero LS-DYNA token must never disappear into a measured zero."""

import csv
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.results.energy import EnergyBalanceError
from ls_prepost_mcp.domain.results.energy_readers import read_ascii_glstat
from ls_prepost_mcp.service import Service

INVALID = ["1e-999", "1D-999", "-1.0e-333", "+.1d-500", "1_0", "１e-999", "１", "1e-９"]
VALID = [("0.0E-999", 0.), ("0D-999", 0.), ("+0.00d-5000", 0.), ("-.0E-999", 0.),
         ("5e-324", 5e-324), ("+.5d-2", 0.005), ("1.", 1.)]


def service(path):
    return Service(Settings(path / "work", allowed_roots=(path,)))


def global_file(root, token):
    path = root / "glstat"
    path.write_text("time.... 0\ntotal energy.... 1\ninternal energy.... 1\nhourglass energy.... 0\n"
                    "external work.... 0\ntime.... 1\ntotal energy.... 1\ninternal energy.... 1\n"
                    f"hourglass energy.... {token}\nexternal work.... 0\n", encoding="utf8")
    return path


def matsum(root, token):
    path = root / "matsum"
    path.write_text("time=0\nmat.#=10 hgeng=0 inten=1 kinen=1\n"
                    f"time=1\nmat.#=10 hgeng={token} inten=1 kinen=1\n", encoding="utf8")
    return path


def last(result, name):
    artifact, = (a for a in result["artifacts"] if Path(a["path"]).name == name)
    with Path(artifact["path"]).open(encoding="utf8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 2
    return float(rows[-1]["hourglass_energy"])


@pytest.mark.parametrize("token", INVALID)
def test_glstat_nonstandard_or_underflowed_number_cannot_pass_a_zero_limit(tmp_path, token):
    path = global_file(tmp_path, token)
    result = service(tmp_path).check_energy(str(path), "J", include_parts=False, hourglass_ratio_limit=0.)
    assert result["status"] == "failed" and not result["artifacts"]
    reason = "underflows" if token in INVALID[:4] else "numeric token"
    assert reason in result["error"]["message"]


@pytest.mark.parametrize("label", ["time", "external work", "internal energy", "total energy", "wall# 1 energy"])
def test_every_recognized_glstat_value_has_the_same_guard(tmp_path, label):
    path = tmp_path / "glstat"
    path.write_bytes(f"time.... 0\nkinetic energy.... 1\n{label}.... 1D-999\n".encode())
    with pytest.raises(EnergyBalanceError, match="underflows"):
        read_ascii_glstat(path)


@pytest.mark.parametrize("token", INVALID)
def test_matsum_invalid_input_never_publishes_an_apparent_zero(tmp_path, token):
    glstat = global_file(tmp_path, "0")
    part = matsum(tmp_path, token)
    api = service(tmp_path)
    explicit = api.check_energy(str(glstat), "J", matsum_path=str(part))
    automatic = api.check_energy(str(glstat), "J")
    extract = api.extract_database(str(part), "matsum", "hourglass_energy", "J")
    for record in (explicit, extract):
        assert record["status"] == "failed" and not record["artifacts"]
    assert automatic["status"] == "partial"
    assert not any(Path(a["path"]).name == "part_energy.csv" for a in automatic["artifacts"])


@pytest.mark.parametrize("token,value", VALID)
def test_true_zero_and_representable_subnormal_measurements_are_preserved(tmp_path, token, value):
    glstat = global_file(tmp_path, token)
    part = matsum(tmp_path, token)
    result = service(tmp_path).check_energy(str(glstat), "J", matsum_path=str(part), hourglass_ratio_limit=0.)
    assert result["status"] == "succeeded"
    assert last(result, "energy_balance.csv") == last(result, "part_energy.csv") == value
    assert result["data"]["passed"] is (value == 0.)
    assert result["data"]["checks"]["hourglass_energy"]["maximum"] == value
