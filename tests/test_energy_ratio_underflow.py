"""Representable inputs can still produce an unrepresentable screening ratio."""

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.results.energy import EnergyBalanceError, calculate_energy_balance
from ls_prepost_mcp.service import Service


@pytest.mark.parametrize("kind", ["hourglass", "kinetic", "sliding"])
@pytest.mark.parametrize("small", [-1e-308, 1e-308])
def test_nonzero_ratio_must_not_underflow_to_pass_a_zero_limit(kind, small):
    data = dict(time=[0., 1.], internal_energy=[1e38, 1e38])
    data[kind + "_energy"] = [0., small]
    with pytest.raises(EnergyBalanceError, match="ratio underflows"):
        calculate_energy_balance(data, **{kind + "_ratio_limit": 0.})


def test_unrepresentable_residual_ratio_is_not_a_balanced_history():
    data = dict(time=[0., 1., 2.], total_energy=[0., 1e-308, 1e38], external_work=[0., 0., 1e38])
    with pytest.raises(EnergyBalanceError, match="ratio underflows"):
        calculate_energy_balance(data, residual_ratio_limit=0.)


@pytest.mark.parametrize("value,expected", [(1e-308, 5e-309), (1e-323, 5e-324), (0., 0.)])
def test_preserve_finite_subnormal_ratios_and_true_zero(value, expected):
    data = dict(time=[0., 1.], internal_energy=[2., 2.], hourglass_energy=[0., value])
    result = calculate_energy_balance(data, hourglass_ratio_limit=0.)
    check = result["summary"]["checks"]["hourglass_energy"]
    assert check["maximum"] == expected
    assert check["passed"] is (value == 0.)


def test_no_misleading_check_or_export_after_underflow(tmp_path):
    glstat = tmp_path / "glstat"
    glstat.write_bytes(b"time.... 0\ninternal energy.... 1e38\nhourglass energy.... 0\n"
                       b"time.... 1\ninternal energy.... 1e38\nhourglass energy.... 1e-308\n")
    api = Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,)))
    result = api.check_energy(str(glstat), "J", include_parts=False, hourglass_ratio_limit=0.)
    assert result["status"] == "failed" and not result["artifacts"]
    assert "ratio underflows" in result["error"]["message"]
