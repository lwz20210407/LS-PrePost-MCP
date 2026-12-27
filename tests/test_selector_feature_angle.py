"""G03. Verify the typed shell propagation path independently of the client-side ID planner."""
from types import SimpleNamespace

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import Selector
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.selectors import resolve, selector
from ls_prepost_mcp.result_entities import result_geometry, select_result
from ls_prepost_mcp.service import Service
from tests.test_feature_angle import MODEL
from tests.test_feature_angle_states import pair as pair


def angle(limit=45., seeds=(101,), parts=(10, 20)):
    return dict(kind="feature_angle", feature_angle_degrees=limit, seed_shell_ids=list(seeds), part_ids=list(parts))


def request(predicate, entity="shell", **options):
    return dict(entity_type=entity, predicate=predicate, **options)


def result(arrays, selection, deformed=False):
    db = SimpleNamespace(header=SimpleNamespace(n_parts=2), arrays=dict(arrays, node_displacement=arrays["node_displacement"][1:]))
    if deformed:
        selection = dict(selection, configuration="deformed", state=2)
    chosen = Selector.model_validate(selection)
    _, nodes, xyz, parts, scope, tables = result_geometry(db, chosen.configuration)
    assert scope == "stored_user_ids"
    return select_result(chosen, nodes, xyz, tables, parts).tolist()


@pytest.mark.parametrize("field,bad", [
    ("seed_shell_ids", []), ("part_ids", []), ("seed_shell_ids", [True]), ("part_ids", ["10"]),
    ("seed_shell_ids", [101.]), ("part_ids", [1.5]), ("part_ids", [0]), ("part_ids", [10, 10]),
    ("seed_shell_ids", [101, 101]), ("seed_shell_ids", "101"), ("seed_shell_ids", {"101": True}),
    ("feature_angle_degrees", -1), ("feature_angle_degrees", 181), ("feature_angle_degrees", True),
    ("feature_angle_degrees", float("nan")), ("feature_angle_degrees", "1.5"),
])
def test_no_truncation_or_inferred_seeds(field, bad):
    predicate = angle()
    predicate[field] = bad
    nested = request(dict(kind="boolean", operator="union", operands=[{"kind": "all"}, predicate]))
    for parse in (Selector.model_validate, selector):
        with pytest.raises(ValueError):
            parse(nested)


@pytest.mark.parametrize("entity,validity", [("part", "all"), ("solid", "all"), ("shell", "alive"), ("shell", "deleted")])
def test_no_implicit_alive_traversal_or_non_shell_geometry(entity, validity):
    with pytest.raises(ValueError, match="Feature angle"):
        Selector.model_validate(request(dict(kind="boolean", operator="difference", operands=[{"kind": "all"}, angle()]),
                                        entity, validity=validity))


@pytest.mark.parametrize("predicate,reference,current", [
    (angle(0), [101], [101, 202]),
    (angle(44.999), [101], [101, 202]),
    (angle(45), [101, 202, 303, 304], [101, 202]),
    (angle(90), [101, 202, 303, 304], [101, 202, 303, 304]),
    (angle(180, parts=[10]), [101, 202], [101, 202]),
    (angle(0, seeds=[303], parts=[20]), [303, 304], [303, 304]),
    (angle(0, seeds=[303, 101, 559]), [101, 303, 304, 559], [101, 202, 303, 304, 559]),
    (dict(kind="boolean", operator="intersection", operands=[
        angle(45), dict(kind="box", minimum=[1, 0, .4], maximum=[2, 1, .6])
    ]), [202], []),
])
def test_shared_edges_acute_turns_reversed_winding_and_part_boundary(pair, predicate, reference, current):
    deck, arrays = pair
    s = request(predicate)
    assert resolve(deck, s).tolist() == result(arrays, s) == reference
    assert result(arrays, s, deformed=True) == current


def test_projection_and_very_small_and_large_lengths(pair):
    deck, arrays = pair
    s = request(angle(45), "node")
    assert resolve(deck, s).tolist() == result(arrays, s) == list(range(1, 9))
    for factor in (1.e200, 1.e-200):
        scaled = dict(arrays, node_coordinates=arrays["node_coordinates"] * factor)
        assert result(scaled, s) == list(range(1, 9))
    assert result(arrays, s, deformed=True) == list(range(1, 7))


def test_sparse_registry_and_missing_part_evidence(pair):
    _, arrays = pair
    shifted = dict(arrays, node_ids=arrays["node_ids"] + 1_900_000_000)
    assert result(shifted, request(angle(0), "node")) == [1_900_000_000 + i for i in (1, 2, 4, 5)]
    db = SimpleNamespace(header=SimpleNamespace(n_parts=2), arrays={k: v for k, v in arrays.items() if k != "part_ids"})
    _, nodes, xyz, parts, scope, tables = result_geometry(db, "reference")
    assert parts is None
    with pytest.raises(ValueError, match="confirmed Part"):
        select_result(Selector.model_validate(request(angle())), nodes, xyz, tables, parts)


@pytest.mark.parametrize("predicate", [angle(parts=[20]), angle(parts=[10, 99]), angle(seeds=[101, 999])])
def test_missing_ids_fail_even_in_empty_intersection(pair, predicate):
    deck, arrays = pair
    s = request(dict(kind="boolean", operator="intersection", operands=[dict(kind="none"), predicate]))
    with pytest.raises(ValueError):
        resolve(deck, s)
    with pytest.raises(ValueError):
        result(arrays, s)


@pytest.mark.parametrize("row", [
    "101,10,1,2,5,4,13", "101,10,1,2.9,5,4", "101,10,1,2,999,4", "101,10,1,2,1,4",
    "101,10,1,5,2,4", "101,10,1,2,5,4\n700,10,4,5,2,1", "101,10,1,2,5,4\n700,10,2,5,15,15",
])
def test_do_not_cross_malformed_topology(tmp_path, row):
    pytest.importorskip("ansys.dyna.core")
    path = tmp_path / "invalid.k"
    path.write_text(MODEL.replace("101,10,1,2,5,4", row), encoding="ascii")
    with pytest.raises(ValueError):
        resolve(KeywordDeck.load(path), request(angle()))


def test_same_typed_selector_drives_identification_and_set_creation(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    source = tmp_path / "panels.k"
    raw = MODEL.encode("ascii")
    source.write_bytes(raw)
    service = Service(Settings(tmp_path))
    selection = request(angle(45, parts=[10]))
    before = service.query_entities(str(source), selection)
    assert before["status"] in {"succeeded", "partial"}, before.get("error")
    assert service.jobs.get(before["job_id"])["parameters"]["selector"]["predicate"] == selection["predicate"]
    assert [item["entity_id"] for item in before["data"]["entities"]] == [101, 202]
    out = service.create_entities(str(source), [
        dict(op="create_set", kind="shell", selector=selection, sid=900),
        dict(op="create_set", kind="node", selector=request(selection["predicate"], "node"), sid=901),
    ])
    assert out["status"] == "succeeded", out.get("error")
    deck = KeywordDeck.load(out["data"]["main"])
    for entity, sid, ids in [("shell", 900, [101, 202]), ("node", 901, [1, 2, 3, 4, 5, 6])]:
        assert resolve(deck, request(dict(kind="sets", set_type=entity, ids=[sid]), entity)).tolist() == ids
    assert source.read_bytes() == raw
    assert geometry.nodes(deck)[0].tolist() == list(range(1, 16))
