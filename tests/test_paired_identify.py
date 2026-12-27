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


def test_single_part_contact_declared_once_and_collision_refused(pair):
    path = pair[0].main.path
    contact = "*PART_CONTACT\nplate\n17,32,48\n0.2,0.1,0,0,0,0,0,0\n"
    path.write_text(MODEL.replace("*PART\nplate\n17,32,48\n", contact), encoding="ascii")
    deck = KeywordDeck.load(path)
    cards = declaration(deck, "shell", 17)
    assert cards["part"] == {"id": 17, "keyword": "*PART_CONTACT", "line": 7, "file": "plate.k"}
    assert cards["material"]["id"] == 48 and cards["section"]["id"] == 32
    path.write_text(MODEL.replace("*END", contact + "*END"), encoding="ascii")
    with pytest.raises(ValueError, match="(?i)duplicate"):
        declaration(KeywordDeck.load(path), "shell", 17)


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


@pytest.mark.parametrize("source,defect", [
    ("keyword", None), ("keyword", "lost_material"), ("keyword", "wrong_section"),
    ("keyword", "extra_card"), ("keyword", "undeclared_gap"),
    ("d3plot", None), ("d3plot", "guess_material"), ("d3plot", "dead"),
    ("d3plot", "wrong_point"), ("d3plot", "wrong_owner"),
])
def test_identify_explicit_source_and_sampling(monkeypatch, source, defect):
    binary = source == "d3plot"
    coords = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]]
    info = dict(family="shell", element_id=42, part_id=900, state=3, time=0.2, sampling={"index": 2},
                node_ids=[3, 4, 6, 7], coordinates={"keyword": coords, "current": coords},
                other_element_keywords=["*ELEMENT_MASS_PART"],
                declarations={"part": {"keyword": "*PART_CONTACT"}, "material": {"id": 87}, "section": {"id": 11}})
    monkeypatch.setattr(flow.lb, "backend", lambda: "test-reader")

    async def request(session, profile, name, **kwargs):
        assert name == "query_entities" and kwargs["source_kind"] == source
        sel = kwargs["selector"]
        assert sel["entity_type"] == "shell" and sel["predicate"]["ids"] == [42]
        row = dict(entity_type="shell", entity_id=42, part_id=31 if defect == "wrong_owner" else 900,
                   node_ids=info["node_ids"], node_coordinates=coords,
                   material_id=None if binary else 87, section_id=None if binary else 11)
        data = dict(entities=[row], count=1, read_only=True, source_kind=source,
                    state=sel["state"], configuration=sel["configuration"], validity=sel["validity"])
        if binary:
            assert kwargs["quantity"] == "von_mises" and kwargs["stored_point"] == 2
            assert sel["state"] == 3 and sel["validity"] == "alive"
            row["result"] = dict(quantity="von_mises", value=12.5, units="as_stored", state=3,
                                 time=0.2, alive=defect != "dead", backend="test-reader",
                                 stored_sampling={"index": 1 if defect == "wrong_point" else 2})
            if defect == "guess_material":
                row["material_id"] = 87
            warning = "d3plot does not identify keyword material/section user IDs; no neighboring model was loaded"
        else:
            assert "quantity" not in kwargs and "stored_point" not in kwargs
            data["omitted_element_keywords"] = ["*ELEMENT_MASS_PART"]
            if defect == "lost_material":
                row["material_id"] = None
            if defect == "wrong_section":
                row["section_id"] = 87
            if defect == "extra_card":
                data["omitted_element_keywords"].append("*ELEMENT_SHELL")
            if defect == "undeclared_gap":
                data.pop("omitted_element_keywords")
            warning = "Ownership/bounds omit unsupported element connectivity"
        return dict(job_id="a" * 32, operation=name, status="partial", data=data, warnings=[warning],
                    backend="test-reader" if binary else "keyword-engine",
                    checks=[{"name": "input_bytes_unchanged", "status": "passed"}])

    monkeypatch.setattr(flow, "call", request)
    call = flow.identify(None, "compact", Path("example"), source, info)
    if defect:
        with pytest.raises(ValueError, match="attribution|ownership|scalar context|connectivity gap"):
            flow.asyncio.run(call)
    else:
        job, row = flow.asyncio.run(call)
        assert job.status == "partial" and row["part_id"] == 900


@pytest.mark.parametrize("change", [None, "missing", "bad_shape", "nonfinite", "bad_corner"])
def test_paired_context_uses_ids_for_energy_and_motion(pair, change):
    deck, arrays = pair
    info, _, _ = reference(deck, arrays, "shell", 97, 9, 2)
    arrays["part_internal_energy"] = np.array([[2.75]])
    if change == "missing":
        arrays.pop("part_internal_energy")
    if change == "bad_shape":
        arrays["part_internal_energy"] = np.array([[2.75, 3.]])
    if change == "nonfinite":
        arrays["part_internal_energy"][0, 0] = np.nan
    if change == "bad_corner":
        info["node_ids"][0] = 220
    if change:
        with pytest.raises(ValueError, match="energy|corner ownership"):
            flow.expected_context(deck, arrays, info)
        return
    r = flow.expected_context(deck, arrays, info)
    assert r["part"] == dict(part_id=17, material_id=48, section_id=32, internal_energy=2.75,
                             node_count=4, element_counts={"solid": 0, "shell": 1},
                             keyword_bounds=[[0, 0, 0], [2, 1, 0]], current_bounds=[[0, 0, 0], [3, 1, 0]])
    assert [n["node_id"] for n in r["corner_nodes"]] == [11, 23, 35, 47]
    assert [n["displacement_magnitude"] for n in r["corner_nodes"]] == [0., 1., 1., 0.]
    assert all(n["part_ids"] == [17] and n["declared_material_ids"] == [48] for n in r["corner_nodes"])


@pytest.mark.parametrize("change", [None, "time", "pid", "mid", "amount", "count", "bounds", "units", "title_only"])
def test_paired_part_refuses_foreign_metadata_and_misassociated_values(monkeypatch, change):
    from examples.workflows.paired_context import verify_rows

    monkeypatch.setattr(flow.lb, "backend", lambda: "reader")
    part = dict(part_id=17, material_id=48, section_id=32, internal_energy=2.75, node_count=4,
                element_counts={"solid": 0, "shell": 1}, current_bounds=[[0, 0, 0], [3, 1, 0]])
    info = {"context": dict(corner_nodes=[], part=part, state=9, time=0.25, units="as_stored")}
    value = dict(quantity="internal_energy", state=9, time=0.25, backend="reader", units="as_stored", value=2.75)
    row = dict(entity_id=17, entity_type="part", material_id=None, section_id=None, result=value, node_count=4,
               element_counts=dict(solid=0, shell=1), bounds=[[0, 0, 0], [3, 1, 0]])
    data = dict(source_kind="d3plot", entity_type="part", state=9, read_only=True, configuration="deformed",
                validity="all", count=1, entities=[row], part_id_scope="stored_user_ids", state_time=0.25)
    job = SimpleNamespace(operation="query_entities", status="partial", backend="reader", error=None,
                          checks=[SimpleNamespace(name="input_bytes_unchanged", status="passed")],
                          data=data, warnings=[
                              "d3plot does not identify keyword material/section user IDs; no neighboring model was loaded",
                              "Material user IDs are unavailable for one or more identified Parts; no numeric fallback was used",
                          ])
    if change is None:
        verify_rows(job, info, "part", True)
        return
    if change == "time":
        value["time"] = 0.5
    if change == "pid":
        row["entity_id"] = 1
    if change == "mid":
        row["material_id"] = 48
    if change == "amount":
        value["value"] = 1.75
    if change == "count":
        row["element_counts"]["shell"] = 2
    if change == "bounds":
        row["bounds"][1][0] = 2
    if change == "units":
        value["units"] = "J"
    if change == "title_only":
        data["part_id_scope"] = "unconfirmed_title_ids"
    with pytest.raises(ValueError, match="context|user ID|ownership"):
        verify_rows(job, info, "part", True)
