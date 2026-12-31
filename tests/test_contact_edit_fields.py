"""P06: reject unknown edit fields before creating sets or writing a new model."""
import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.test_contact_target_identities import source_model


@pytest.mark.parametrize("unknown", ["param", "titel", "secondary", "unit", "contat_id"])
def test_contact_edit_rejects_unconsumed_parameters(tmp_path, unknown):
    pytest.importorskip("ansys.dyna.core")
    path = source_model(tmp_path / "original")
    before = path.read_bytes()
    service = Service(Settings(tmp_path / "jobs", allowed_roots=(path.parent,)))
    item = dict(op="add_contact", recipe="automatic_surface_to_surface", a={"part": 1}, b={"part": 2},
                params={"fs": 0.0})
    item[unknown] = {"fs": 0.45}
    result = service.create_entities(str(path), [item])
    assert result["status"] == "failed"
    assert unknown in result["error"]["message"]
    assert not result["artifacts"] and not list((tmp_path / "jobs").rglob("*.k"))
    assert before == path.read_bytes()
