"""Only a verified native Contact Check may replace its host-only coverage label."""
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests import test_contact_check_recipe as native

models = native.models


@pytest.mark.parametrize("fault", [None, "gap", "stale"])
def test_contact_execution_matches_the_verified_outcome(tmp_path, monkeypatch, models, fault):
    service = Service(Settings(tmp_path))
    model = tmp_path / "contact.k"
    model.write_bytes(models["parts"][int(fault is None)])
    calls = []

    def execute(language, code, *, model, outputs, expected_counts):
        calls.append(code)
        return native.fake_native(service, Path(model), code, outputs, expected_counts, fault)

    monkeypatch.setattr(Settings, "native_executable", lambda self: Path(__file__).resolve())
    monkeypatch.setattr(service, "run_script", execute)
    baseline = service.check_model(str(model))["data"]["not_executed"]
    assert not calls
    pending = [row for row in baseline if row["check"] != "native_contact_check"]
    assert len(baseline) == len(pending) + 1
    assert {"native_keyword_check", "contact_geometry"} <= {row["check"] for row in pending}
    result = service.check_model(str(model), native_contact=True)
    assert calls
    if fault == "stale":
        assert result["status"] == "failed"
        assert result["data"]["not_executed"] == baseline
        assert "contact_check" not in result["data"]
    else:
        assert result["status"] == "succeeded", result["error"]
        assert result["data"]["contact_check"]["native_count"] == (10 if fault is None else 0)
        assert result["data"]["not_executed"] == pending
        assert not result["data"]["contact_check"]["solver_validated"]
        assert service.check_model(str(model))["data"]["not_executed"] == baseline
