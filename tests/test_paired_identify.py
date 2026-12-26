"""Paired user IDs and active-element stress. Every ID differs from its array ordinal."""
import json
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from examples.workflows import paired_identify as flow
from examples.workflows.paired_identify import KeywordDeck, declaration, metrics, mises, reference

MODEL = """*KEYWORD
*NODE
11,0,0,0
23,2,0,0
35,2,1,0
47,0,1,0
*PART
plate
17,32,48
*MAT_ELASTIC
48,1,2,0.3
*SECTION_SHELL
32,2
1,1,1,1
*ELEMENT_SHELL
97,17,11,23,35,47
*END
"""


@pytest.fixture
def pair(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    path = tmp_path / "plate.k"
    path.write_text(MODEL, encoding="ascii")
    xyz = np.array([[0, 1, 0], [2, 1, 0], [2, 0, 0], [0, 0, 0]], dtype=np.float32)
    current = xyz.copy()
    current[:, 0] *= 1.5
    return KeywordDeck.load(path), dict(node_ids=np.array([47, 35, 23, 11]),
        node_coordinates=xyz, node_displacement=current[None], timesteps=np.array([0.25]),
        part_ids=np.array([17]), element_shell_ids=np.array([97]), element_shell_part_indexes=np.array([0]),
        element_shell_node_indexes=np.array([[3, 2, 1, 0]]), element_shell_is_alive=np.array([[1]]),
        element_shell_stress=np.array([[[[4, 0, 0, 0, 0, 0], [0, 0, 0, 2, 0, 0]]]]))


def test_resolves_cards_and_selected_stored_point(pair):
    info, ids, selected = reference(*pair, "shell", 97, 9, 2)
    assert ids.tolist() == [97]
    assert info["node_ids"] == [11, 23, 35, 47] and info["part_id"] == 17
    assert info["declarations"]["material"]["id"] == 48
    assert info["declarations"]["section"]["id"] == 32
    assert info["declarations"]["part"]["file"] == "plate.k"
    assert info["coordinates"]["current"][1] == [3, 0, 0]
    assert info["displacement"][1] == [1, 0, 0]
    assert info["geometry"]["reference"]["area"] == 2
    assert info["geometry"]["current"]["area"] == 3
    assert info["time"] == 0.25 and info["sampling"]["index"] == 2
    assert mises(selected[0]) == math.sqrt(12)
    assert mises(reference(*pair, "shell", 97, 9, 1)[2][0]) == 4


@pytest.mark.parametrize("point", [None, 0, 3, True])
def test_cannot_infer_shell_point(pair, point):
    with pytest.raises(ValueError, match="stored_point"):
        reference(*pair, "shell", 97, 9, point)


@pytest.mark.parametrize("key", ["element_shell_is_alive", "node_displacement", "element_shell_stress",
                                 "element_shell_node_indexes", "part_ids"])
def test_refuse_invalid_or_unmatched_geometry_and_state(pair, key):
    _, arrays = pair
    if key == "node_displacement":
        arrays.pop(key)
    elif key == "element_shell_stress":
        arrays[key] = np.zeros((1, 2, 2, 6))
    else:
        arrays[key].flat[0] = 0
    with pytest.raises(ValueError):
        reference(*pair, "shell", 97, 9, 2)


@pytest.mark.parametrize("change", ["wrong_section", "missing_mid", "duplicate_mat", "rigid"])
def test_refuse_unverified_attribute(pair, change):
    path = pair[0].main.path
    text = {
        "wrong_section": MODEL.replace("*SECTION_SHELL", "*SECTION_SOLID"),
        "missing_mid": MODEL.replace("17,32,48", "17,32,49"),
        "duplicate_mat": MODEL.replace("*END", "*MAT_ELASTIC\n48,1,2,0.3\n*END"),
        "rigid": MODEL.replace("*MAT_ELASTIC", "*MAT_RIGID"),
    }[change]
    path.write_text(text, encoding="ascii")
    with pytest.raises(ValueError):
        declaration(KeywordDeck.load(path), "shell", 17)


def test_unit_hex_and_repeated_slots():
    unit = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
                     [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]], float)
    values = metrics("solid", list(range(1, 9)), unit)
    assert values == {"volume": 1., "min_scaled_jacobian": 1., "aspect_ratio": 1.}
    tet = metrics("solid", [1, 2, 3, 4, 4, 4, 4, 4], unit[[0, 1, 2, 4, 4, 4, 4, 4]])
    assert tet["volume"] == pytest.approx(1/6)
    with pytest.raises(ValueError):
        metrics("solid", [1, 2, 3, 4, 4, 4, 5, 5], unit)


@pytest.mark.parametrize("change", [None, "wrong_point", "wrong_mask", "wrong_value", "wrong_id", "inactive"])
def test_q03_scope_and_all_active_rows(pair, change, monkeypatch):
    info, ids, values = reference(*pair, "shell", 97, 9, 2)
    data = dict(quantity="stress", family="shell", components=list(flow.lb.STRESS), units="as_stored",
                coordinate_system="as stored", part_ids=[17], state=9, state_index_base=1, time=0.25,
                sampling=info["sampling"].copy(), mask_policy={"mode": "alive", "deletion_status": "stored"},
                row_count=1, rows=1)
    job = SimpleNamespace(operation="extract_field", data=data)
    saved = dict(ids=ids.copy(), values=values.copy(), alive=np.array([True]), meta=data)
    monkeypatch.setattr(flow, "read_field", lambda _: saved)
    monkeypatch.setattr(flow, "checked_csv", lambda *args: None)
    if change is None:
        assert flow.verify_field(job, None, info, ids, values)["von_mises"] == math.sqrt(12)
        return
    if change == "wrong_point":
        data["sampling"]["index"] = 1
    elif change == "wrong_mask":
        data["mask_policy"]["mode"] = "all"
    elif change == "wrong_value":
        saved["values"][0, 1] += 1
    elif change == "wrong_id":
        saved["ids"][0] = 86
    else:
        saved["alive"][0] = False
    with pytest.raises(ValueError):
        flow.verify_field(job, None, info, ids, values)


@pytest.mark.parametrize("invalid", [-1., .5, float("inf"), float("nan"), "1"])
def test_unsupported_alive_code_does_not_imply_physical_membership(pair, invalid):
    pair[1]["element_shell_is_alive"] = np.array([[invalid]])
    with pytest.raises(ValueError, match="active element"):
        reference(*pair, "shell", 97, 9, 2)


def test_real_user_ids_and_stored_stresses():
    path = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/g04-paired-identify/evidence.json"
    report = json.loads(path.read_bytes())
    cases = report["cases"]
    assert set(report["profiles"]) == {"compact", "full"}
    assert len(cases) == 3 and len(report["rejections"]) == 3
    assert sum(c["active_count"] for c in cases) * 2 == report["total_active_rows"] == 9260
    assert 6 * report["total_active_rows"] == report["total_components"] == 55560
    assert {(c["element_id"], c["sampling"]["index"]) for c in cases} == {
        (100049, None), (1200009, 2), (4700014, 10)}
    for c in cases:
        assert c["declarations"]["part"]["id"] == c["part_id"]
        assert c["declarations"]["source"] == "keyword declaration only"
        assert c["jobs"]["field"]["status"] == "succeeded"
        stress = [c["stress"][k] for k in ("sxx", "syy", "szz", "sxy", "syz", "szx")]
        assert math.isclose(mises(stress), c["von_mises"], rel_tol=1e-12)
        assert math.isclose(c["scalar_check"]["value"], c["von_mises"], rel_tol=1e-12)
