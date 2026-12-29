"""Only express an entity selection as native Part IDs when its coverage is exact."""
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.test_view_selector import CUBES

TWO_SHELLS = """*KEYWORD
*NODE
1,0,0,0
2,1,0,0
3,1,1,0
4,0,1,0
5,2,0,0
6,2,1,0
7,3,0,0
8,3,1,0
*ELEMENT_SHELL
21,11,1,2,3,4
22,11,2,5,6,3
23,33,5,7,8,6
*PART
Left
11,1,1
*PART
Right
33,1,1
*SECTION_SHELL
1,2
0.1,0.1,0.1,0.1
*MAT_ELASTIC
1,7.85E-9,210000,0.3
*END
"""


def fixture(work: Path, text):
    model = work / "parts.k"
    model.write_text(text, encoding="ascii")
    return Service(Settings(work)), dict(model=str(model), view="front", projection="parallel")


@pytest.mark.parametrize("model, kind, ids, parts", [
    (CUBES, "solid", [2], [3]),
    (CUBES, "solid", [2, 1], [1, 3]),
    (CUBES, "node", list(range(9, 17)), [3]),
    (TWO_SHELLS, "shell", [21, 22], [11]),
    (TWO_SHELLS, "node", [5, 6, 7, 8], [33]),
    (TWO_SHELLS, "node", [1, 2, 3, 4, 5, 6], [11]),
], ids=["solid", "two-solids", "solid-nodes", "shells", "right-nodes", "left-nodes"])
def test_exact_part_union_preserves_the_original_selector(tmp_path, model, kind, ids, parts):
    pytest.importorskip("ansys.dyna.core")
    service, args = fixture(tmp_path, model)
    selected = dict(entity_type=kind, predicate=dict(kind="ids", ids=ids))
    initial = service.set_view(**args, center_on=selected, save_preset_name="selection")
    assert initial["status"] == "unverified"
    data = initial["data"]
    assert data["center_part_ids"] == parts and data["request"]["center_on"]["entity_type"] == kind
    assert data["commands"] == ["front", "parallel", "m " + ",".join(map(str, parts)), "ac", "pall", "zoom 1"]
    restored = service.set_view(model=args["model"], restore_preset_name="selection")
    assert restored["data"]["commands"] == data["commands"]
    assert restored["data"]["center_part_ids"] == parts


@pytest.mark.parametrize("kind, ids", [("shell", [21]), ("shell", [21, 23]), ("node", [1, 2, 3, 4]),
                                       ("node", [2, 5, 6, 3, 7, 8]), ("node", [5, 6])])
def test_partial_footprint_cannot_expand_to_an_entire_part(tmp_path, monkeypatch, kind, ids):
    pytest.importorskip("ansys.dyna.core")
    service, args = fixture(tmp_path, TWO_SHELLS)
    monkeypatch.setattr(Service, "prepare_native_program", lambda *a, **kw: pytest.fail("native command"))
    result = service.set_view(**args, center_on=dict(entity_type=kind, predicate=dict(kind="ids", ids=ids)))
    assert result["status"] == "failed" and result["error"]["type"] == "unsupported"


def test_unaccounted_beam_blocks_geometric_centering(tmp_path):
    service, args = fixture(tmp_path, CUBES.replace("*END", "*ELEMENT_BEAM\n3,3,1,2,3\n*END"))
    result = service.set_view(**args, center_on=dict(entity_type="solid", predicate=dict(kind="ids", ids=[2])))
    assert result["status"] == "failed" and result["error"]["type"] == "unsupported"


def test_node_selection_does_not_require_the_optional_reader_to_refuse(tmp_path, monkeypatch):
    monkeypatch.setattr("ls_prepost_mcp.domain.model.basic_elements.named_elements_available", lambda: False)
    service, args = fixture(tmp_path, CUBES)
    request = dict(entity_type="node", predicate=dict(kind="ids", ids=list(range(9, 17))))
    result = service.set_view(**args, center_on=request)
    assert result["status"] == "failed" and result["error"]["type"] == "unsupported"
    assert "PyDYNA" in result["error"]["message"]


def test_a_shared_part_cannot_expand_a_solid_selection_to_shells(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    service, args = fixture(tmp_path, CUBES.replace("*END", "*ELEMENT_SHELL\n5,3,1,2,3,4\n*END"))
    selected = dict(entity_type="solid", predicate=dict(kind="ids", ids=[2]))
    result = service.set_view(**args, center_on=selected)
    assert result["status"] == "failed" and result["error"]["type"] == "unsupported"


def test_picking_a_set_requires_exact_geometry_not_only_the_part_label(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    service, args = fixture(tmp_path, TWO_SHELLS.replace("*END", "*SET_SHELL_LIST\n75\n21,22\n*END"))
    selected = dict(entity_type="shell", predicate=dict(kind="sets", set_type="shell", ids=[75]))
    result = service.set_view(**args, center_on=selected)
    assert result["status"] == "unverified" and result["data"]["center_part_ids"] == [11]
