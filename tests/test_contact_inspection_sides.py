"""Report the actual keyword field names for SINGLE_SURFACE and two-sided contacts."""
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.test_contact_target_identities import source_model

pytest.importorskip("ansys.dyna.core")


def _inspect(tmp_path, **fields):
    model = source_model(tmp_path / "source")
    service = Service(Settings(tmp_path / "work", allowed_roots=(model.parent,)))
    created = service.create_entities(str(model), [dict(op="add_contact", params={"fs": 0.0}, **fields)])
    assert created["status"] == "succeeded", created["error"]
    saved = Path(created["data"]["main"])
    raw = saved.read_bytes()
    result = service.model_info(str(saved))
    assert result["status"] == "succeeded", result["error"]
    assert saved.read_bytes() == raw
    row, = result["data"]["contacts"]
    return row


@pytest.mark.parametrize(("side", "ssid", "sstyp"), [
    ({"part": 2}, 2, 3), ({"part_set": 1}, 1, 2), ("all", 0, 5),
])
def test_single_contact_exposes_its_target(tmp_path, side, ssid, sstyp):
    row = _inspect(tmp_path, recipe="automatic_single_surface", a=side)
    assert (row["ssid"], row["sstyp"]) == (ssid, sstyp)
    assert "surfb" not in row and "surfbtyp" not in row


def test_two_sided_contact_preserves_original_field_names(tmp_path):
    row = _inspect(tmp_path, recipe="automatic_surface_to_surface", a={"part": 1}, b={"part": 2})
    assert (row["surfa"], row["surfb"], row["surfatyp"], row["surfbtyp"]) == (1, 2, 3, 3)
    assert "ssid" not in row and "sstyp" not in row
