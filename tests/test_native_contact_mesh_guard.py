"""An invalid node index cannot select unique contact geometry or reach the native engine."""

from pathlib import Path

import pytest

from examples.workflows.contact_readback import contact
from examples.workflows.fixture_roundtrip import fixture
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service


@pytest.mark.parametrize("same_block", [False, True])
def test_duplicate_node_ids_stop_native_contact_before_recipe_dispatch(tmp_path, monkeypatch, same_block):
    pytest.importorskip("ansys.dyna.core")
    service = Service(Settings(tmp_path))
    path = tmp_path / "input.k"
    path.write_bytes(fixture())
    created = service.create_entities(str(path), [contact("surface")])
    assert created["status"] == "succeeded", created["error"]
    base = Path(created["data"]["main"]).read_bytes()
    rows = b"38,1,2,3\n" if not same_block else b"701,1,2,3\n701,2,3,4\n"
    path.write_bytes(base.replace(b"*END", b"*NODE\n" + rows + b"*END"))
    original = path.read_bytes()

    def dispatch(*args, **kwargs):
        pytest.fail("ambiguous node coordinates reached recipe dispatch")

    monkeypatch.setattr(service, "run_recipe", dispatch)
    result = JobResult.model_validate(service.check_model(str(path), native_contact=True))
    assert result.status == "failed" and "incomplete" in result.error["message"].lower()
    assert not result.data["complete"] and not result.data["mesh_checked"]
    assert not result.artifacts and not result.evidence and not result.job_id
    assert result.data["references"]["duplicates"] == 1
    assert {check.name: check.status for check in result.checks}["defect:duplicate_ids"] == "failed"
    assert "contact_check" not in result.data and path.read_bytes() == original
