"""G03. Topological solid skins on reordered result meshes, including internal cells and interfaces."""

from itertools import product

import numpy as np
import pytest

from examples.workflows.selector_states import result_selector
from ls_prepost_mcp.core.contracts import Selector
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.selectors import resolve
from ls_prepost_mcp.result_entities import select_result


def grid(first=900_000_001):
    corners = list(product(range(3), repeat=3))
    keys = {xyz: i + first for i, xyz in enumerate(corners)}
    rows, owners = [], []
    for i, j, k in product(range(2), repeat=3):
        owners.append(10 if i == 0 else 20)
        rows.append([keys[(i + x, j + y, k + z)] for z in (0, 1)
                     for x, y in ((0, 0), (1, 0), (1, 1), (0, 1))])
    return keys, np.asarray(owners), np.asarray(rows)


def tetrahedra():
    points = {(0, 0, 0): 41, (4, 0, 0): 2, (0, 4, 0): 83, (0, 0, 4): 5, (1, 1, 1): 999}
    cells = np.asarray([(41, 2, 83, 999), (41, 5, 2, 999), (2, 5, 83, 999), (41, 83, 5, 999)])
    # Rotate the repeated corner to test orientation-independent triangular face keys.
    cells = np.stack([np.roll(row, i) for i, row in enumerate(cells)])
    return points, np.full(4, 10), np.column_stack((cells, np.repeat(cells[:, 3:], 4, axis=1)))


def choose(parts):
    return Selector(entity_type="node", predicate=dict(kind="surface", part_ids=parts))


def select(mesh, selector):
    keys, owners, rows = mesh
    nids = np.asarray(list(keys.values())[::-1])
    xyz = np.asarray(list(keys)[::-1], dtype=float)
    table = (np.arange(len(rows)) + 50, owners[::-1], rows[::-1])
    return select_result(selector, nids, xyz, {"solid": table}, np.unique(owners)).tolist()


@pytest.mark.parametrize("mesh", [grid(), tetrahedra()])
def test_solid_skin_removes_every_internal_face_regardless_of_winding_and_row_order(mesh):
    keys, owners, _ = mesh
    selected = choose(np.unique(owners).tolist())
    expected = sorted(uid for point, uid in keys.items() if point != (1, 1, 1))
    assert select(mesh, selected) == expected


def test_part_boundary_is_recomputed_for_each_scope_in_a_boolean_expression():
    mesh = grid()
    one, both = choose([10]), choose([10, 20])
    assert select(mesh, one) == sorted(uid for point, uid in mesh[0].items() if point[0] <= 1)
    difference = Selector(entity_type="node", predicate=dict(kind="boolean", operator="difference",
                                                           operands=[one.predicate, both.predicate]))
    assert select(mesh, difference) == [mesh[0][(1, 1, 1)]]


def test_empty_first_operand_never_hides_an_unknown_part_or_invalid_cell():
    mesh = grid()
    predicate = dict(kind="boolean", operator="intersection", operands=[dict(kind="none"), choose([9]).predicate])
    with pytest.raises(ValueError, match="Part"):
        select(mesh, Selector(entity_type="node", predicate=predicate))
    mesh[2][0] = mesh[2][0][0]
    with pytest.raises(ValueError, match="degenerate"):
        select(mesh, choose([10]))


@pytest.mark.parametrize("mesh", [grid(90_000_001), tetrahedra()])
def test_same_selector_on_keyword_and_result_connectivity(tmp_path, mesh):
    pytest.importorskip("ansys.dyna.core")
    keys, owners, rows = mesh
    # Standard *ELEMENT_SOLID IDs must fit in eight characters.
    lines = ["*KEYWORD", "*NODE"]
    lines += [f"{uid},{x},{y},{z}" for (x, y, z), uid in keys.items()]
    for pid in sorted(set(owners.tolist())):
        lines.extend(["*PART", "solid", f"{pid},1,1"])
    lines.append("*ELEMENT_SOLID")
    lines.extend(",".join(map(str, [i + 50, owner, *row])) for i, (owner, row) in enumerate(zip(owners, rows, strict=True)))
    path = tmp_path / "skin.k"
    path.write_text("\n".join([*lines, "*END", ""]), encoding="ascii")
    deck = KeywordDeck.load(path)
    for scope in ([10], np.unique(owners).tolist()):
        selector = choose(scope)
        assert resolve(deck, selector).tolist() == select(mesh, selector)


def test_paired_selector_substitutes_only_set_members_and_rechecks_all_other_filters(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    path = tmp_path / "nodes.k"
    path.write_bytes(b"*KEYWORD\n*NODE\n1,0,0,0\n3,0,0,1\n*SET_NODE_LIST\n7\n3,1\n*END\n")
    deck = KeywordDeck.load(path)
    surface = dict(kind="surface", part_ids=[10])
    plane = dict(kind="plane", origin=[0, 0, 1], normal=[0, 0, 1], tolerance=0, side="positive")
    members = dict(kind="sets", ids=[7], set_type="node")
    chosen = Selector(entity_type="node", predicate=dict(kind="boolean", operator="intersection",
                                                      operands=[surface, members, plane]))
    expected = chosen.model_dump(mode="json")
    expected["predicate"]["operands"][1] = dict(kind="ids", ids=[1, 3])
    assert result_selector(deck, chosen).model_dump(mode="json") == expected
    expected.update(configuration="deformed", state=8)
    assert result_selector(deck, chosen, 8).model_dump(mode="json") == expected
    assert chosen.predicate.operands[1].kind == "sets"
    with pytest.raises(ValueError):
        result_selector(deck, chosen, 0)
