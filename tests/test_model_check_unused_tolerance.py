"""The host's legacy zero sentinel is allowed only when mesh analysis is disabled."""

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service


@pytest.mark.parametrize("tolerance", [0, -0.0, 0.0])
def test_disabled_mesh_accepts_zero_but_never_runs_proximity_search(tmp_path, tolerance):
    source = tmp_path / "coincident.k"
    source.write_text("*KEYWORD\n*NODE\n1,0,0,0\n2,0,0,0\n*END\n", encoding="ascii")
    service = Service(Settings(tmp_path))
    skipped = service.check_model(str(source), include_mesh=False, coincident_tolerance=tolerance)
    assert skipped["status"] == "succeeded"
    assert skipped["data"]["mesh_checked"] is False
    assert "quality" not in skipped["data"]
    assert skipped == service.check_model(str(source), include_mesh=False)
    rejected = service.check_model(str(source), include_mesh=True, coincident_tolerance=tolerance)
    assert rejected["status"] == "failed"
    assert "coincident_tolerance" in rejected["error"]["message"]
    exact = service.check_model(str(source), include_mesh=True)
    assert exact["data"]["quality"]["coincident_nodes"]["count"] == 1


@pytest.mark.parametrize("tolerance", [False, True, -1, "0", float("nan"), float("inf")])
def test_unused_tolerance_does_not_bypass_type_and_range_checks(tmp_path, tolerance):
    source = tmp_path / "model.k"
    source.write_text("*KEYWORD\n*END\n", encoding="ascii")
    result = Service(Settings(tmp_path)).check_model(str(source), include_mesh=False, coincident_tolerance=tolerance)
    assert result["status"] == "failed"
    assert "coincident_tolerance" in result["error"]["message"]
