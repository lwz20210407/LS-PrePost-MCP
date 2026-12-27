"""Result-side G04 selectors and identity guarantees, with no LS-PrePost launch."""

from types import SimpleNamespace

import numpy as np
import pytest

from ls_prepost_mcp import entity_query
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service


@pytest.fixture
def scene(tmp_path, monkeypatch):
    source = tmp_path / "d3plot"
    source.write_bytes(b"result-family identity, decoder mocked")
    service = Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,)))
    xyz = np.array(
        [[0, 0, 0], [2, 0, 0], [2, 2, 0], [0, 2, 0], [0, 0, 2], [2, 0, 2], [2, 2, 2], [0, 2, 2]], dtype=float
    )
    arrays = dict(
        timesteps=np.array([0.125]),
        node_ids=np.array([105, 2, 9, 900000001, 21, 22, 23, 24]),
        node_coordinates=xyz,
        node_displacement=xyz[None] + [5, 0, 0],
        node_velocity=xyz[None] + [0, 2, 0],
        part_ids=np.array([901, 131, 333, 57]),
        part_titles_ids=np.arange(1, 5),
        part_kinetic_energy=np.array([[10.0, 20.0, 30.0, 40.0]]),
        element_beam_ids=np.array([501, 4]),
        element_beam_node_indexes=np.array([[0, 1, 6, 119999, -1], [3, 2, 5, 119999, 1]]),
        element_beam_part_indexes=np.array([1, 0]),
        element_beam_axial_force=np.array([[10.25, -1.75]]),
        element_beam_is_alive=np.array([[2.0, 0.0]]),
        element_shell_ids=np.array([802, 888]),
        element_shell_node_indexes=np.array([[0, 1, 2, 2], [4, 5, 6, 7]]),
        element_shell_part_indexes=np.array([2, 2]),
        element_shell_is_alive=np.array([[3, 3]]),
        element_shell_stress=np.arange(12, dtype=float).reshape(1, 2, 1, 6),
        element_tshell_ids=np.array([123]),
        element_tshell_node_indexes=np.arange(8)[None],
        element_tshell_part_indexes=np.array([3]),
        element_tshell_stress=np.arange(6, dtype=float).reshape(1, 1, 1, 6),
    )
    db = SimpleNamespace(arrays=arrays, header=SimpleNamespace(n_parts=4))

    def read(path, states, keys):
        assert path == source and states == [3]
        return db, {3: 0}

    monkeypatch.setattr(entity_query, "selected_database", read)

    def query(kind, predicate=None, quantity=None, units=None, **extra):
        selector = dict(entity_type=kind, predicate=predicate or {"kind": "all"}, **extra)
        return service.query_entities(
            str(source), selector, source_kind="d3plot", state=3, quantity=quantity, units=units
        )

    return db, query


def partial(result):
    assert result["status"] == "partial", result.get("error")
    assert result["warnings"] and result["data"]["read_only"]
    assert result["data"]["state_time"] == 0.125
    return result["data"]["entities"]


def rejected(result, message):
    assert result["status"] == "failed" and result["data"] == {}
    assert message.casefold() in result["error"]["message"].casefold(), result["error"]


def test_beam_sorted_ids_endpoints_and_stored_force(scene):
    _, query = scene
    result = query("beam", quantity="axial_force", units="N")
    first, second = partial(result)
    assert result["data"]["part_id_scope"] == "stored_user_ids"
    assert "N1/N2" in result["data"]["beam_scope"]
    assert (first["entity_id"], first["part_id"], first["node_ids"]) == (4, 901, [900000001, 9])
    assert (second["entity_id"], second["part_id"], second["node_ids"]) == (501, 131, [105, 2])
    assert first["node_coordinates"] == [[0, 2, 0], [2, 2, 0]]
    for row, expected, alive in [(first, -1.75, False), (second, 10.25, True)]:
        value = row["result"]
        assert value["state"] == 3 and value["units"] == "N" and value["time"] == 0.125
        assert value["value"] == expected and value["alive"] is alive
        assert value["stored_sampling"]["kind"] == "stored_scalar"
        assert row["material_id"] is row["section_id"] is None
    assert partial(query("beam", validity="alive")) == [{k: v for k, v in second.items() if k != "result"}]
    assert partial(query("beam", validity="deleted"))[0]["entity_id"] == 4


@pytest.mark.parametrize("representation", ["absent", "empty", "title_only", "bad_titles"])
def test_no_ordinal_or_guess_for_unconfirmed_parts(scene, representation):
    db, query = scene
    db.arrays.pop("part_ids")
    if representation == "absent":
        db.arrays.pop("part_titles_ids")
    if representation == "empty":
        db.arrays["part_ids"] = np.array([], dtype=int)
    if representation == "bad_titles":
        db.arrays["part_titles_ids"] = np.array([1, 1])
    for kind in ("shell", "beam", "tshell"):
        result = query(kind)
        row = partial(result)[0]
        assert row["part_id"] is row["material_id"] is row["section_id"] is None
        assert row["node_ids"] and row["node_coordinates"]
        assert result["data"]["part_id_scope"] == (
            "unavailable" if representation == "absent" else "unconfirmed_title_ids"
        )
        assert any("Part user IDs unavailable" in w for w in result["warnings"])
    row = partial(query("node"))[0]
    assert row["part_ids"] is row["material_ids"] is None
    assert partial(query("beam", quantity="axial_force", units="N"))[0]["result"]["value"] == -1.75
    assert partial(query("shell", quantity="sxy", units="Pa"))[0]["result"]["value"] == 3
    rejected(query("part"), "unconfirmed")
    rejected(query("shell", dict(kind="parts", ids=[3])), "confirmed user IDs")
    rejected(
        query(
            "node",
            dict(
                kind="boolean",
                operator="intersection",
                operands=[dict(kind="none"), dict(kind="parts", ids=[1])],
            ),
        ),
        "confirmed user IDs",
    )


def test_parts_nodes_and_sparse_ids_exclude_beam_orientation_and_auxiliary_slots(scene):
    _, query = scene
    by_part = dict(kind="parts", ids=[131])
    assert [r["entity_id"] for r in partial(query("node", by_part))] == [2, 105]
    assert [r["entity_id"] for r in partial(query("beam", by_part))] == [501]
    (part,) = partial(query("part", by_part, "kinetic_energy", "J"))
    assert part["entity_id"] == 131 and part["element_counts"] == {
        "solid": 0,
        "shell": 0,
        "beam": 1,
        "tshell": 0,
    }
    assert part["node_count"] == 2 and part["bounds"] == [[0, 0, 0], [2, 0, 0]]
    assert part["result"]["value"] == 20
    (node,) = partial(query("node", dict(kind="ids", ids=[23])))
    assert node["part_ids"] == [57, 333] and node["material_ids"] is None
    rejected(query("node", dict(kind="parts", ids=[1])), "Part IDs not in the result")


@pytest.mark.parametrize("normal", [[1.0, 0.0, 0.0], [1e300, 0.0, 0.0], [1e-300, 0.0, 0.0]])
def test_geometry_boolean_reference_deformed_and_independent_displacement(scene, normal):
    _, query = scene
    part = dict(kind="parts", ids=[131])
    plane = dict(kind="plane", origin=[5, 0, 0], normal=normal, tolerance=0, side="positive")
    predicate = dict(kind="boolean", operator="intersection", operands=[plane, part])
    assert partial(query("node", predicate)) == []
    (row,) = partial(query("node", predicate, "displacement_x", "mm", configuration="deformed", state=3))
    assert row["coordinates"] == [7, 0, 0] and row["entity_id"] == 2
    assert row["result"]["value"] == 5 and row["result"]["time"] == 0.125
    assert (
        partial(query("node", predicate, "velocity_y", "m/s", configuration="deformed", state=3))[0][
            "result"
        ]["value"]
        == 2
    )
    subtract = dict(kind="boolean", operator="difference", operands=[part, dict(kind="ids", ids=[2])])
    assert [r["entity_id"] for r in partial(query("node", subtract))] == [105]
    union = dict(kind="boolean", operator="union", operands=[subtract, part, dict(kind="ids", ids=[9])])
    assert [r["entity_id"] for r in partial(query("node", union))] == [2, 9, 105]


def test_spatial_element_predicates_weight_the_correct_corners(scene):
    _, query = scene
    box = dict(kind="box", minimum=[1, 0, 0], maximum=[1, 0, 0])
    assert [r["entity_id"] for r in partial(query("beam", box))] == [501]
    triangle = dict(kind="sphere", center=[4 / 3, 2 / 3, 0], radius=1e-8)
    assert [r["entity_id"] for r in partial(query("shell", triangle))] == [802]
    plane = dict(kind="plane", origin=[0, 1, 0], normal=[0, 1, 0], tolerance=0)
    (row,) = partial(query("tshell", plane, "syz", "Pa"))
    assert row["node_ids"] == [105, 2, 9, 900000001, 21, 22, 23, 24]
    assert row["result"]["value"] == 4 and row["result"]["alive"] is None
    assert row["result"]["deletion_status"] == "unknown"
    rejected(query("tshell", validity="alive"), "No stored deletion flags")
    rejected(query("part", box), "no unambiguous spatial position")
    rejected(query("node", dict(kind="sets", ids=[1], set_type="node")), "explicit paired keyword")
    rejected(query("node", dict(kind="surface", part_ids=[1])), "Part IDs not in the result")
    assert partial(query("node", dict(kind="surface", part_ids=[57, 333]))) == []


def test_solid_surface_query_uses_all_stored_cells_and_the_requested_coordinate_configuration(scene):
    db, query = scene
    db.arrays["element_solid_ids"] = np.array([1024])
    db.arrays["element_solid_node_indexes"] = np.arange(8)[None]
    db.arrays["element_solid_part_indexes"] = np.array([0])
    surface = dict(kind="surface", part_ids=[901])
    plane = dict(kind="plane", origin=[5, 0, 0], normal=[1, 0, 0], tolerance=0, side="positive")
    predicate = dict(kind="boolean", operator="intersection", operands=[surface, plane])
    assert partial(query("node", predicate)) == []
    result = query("node", predicate, "displacement_x", "mm", configuration="deformed", state=3)
    records = partial(result)
    assert [r["entity_id"] for r in records] == [2, 9, 22, 23]
    assert all(r["result"]["value"] == 5 and r["coordinates"][0] == 7 for r in records)
    rejected(query("solid", surface), "nodes")
    rejected(query("node", dict(surface, feature_angle_degrees=30)), "feature angle")
    db.arrays.pop("part_ids")
    rejected(query("node", surface), "confirmed")


@pytest.mark.parametrize(
    "key,bad,why",
    [
        ("part_ids", [1, 1, 3, 4], "unique"),
        ("part_ids", [1], "header"),
        ("node_ids", [1, 1, 1], "unique"),
        ("node_coordinates", [[0, 0, np.nan]] * 8, "coordinates must be finite"),
        ("element_shell_ids", [], "missing shell user IDs"),
        ("element_beam_ids", [1, 1], "unique"),
        ("element_beam_part_indexes", [0, 4], "Part-index axis"),
        ("element_beam_part_indexes", [-1, 0], "Part-index axis"),
        ("element_beam_node_indexes", [[0, 1], [2, 3]], "layout"),
        ("element_beam_node_indexes", [[-1, 7, 2, 3, 4], [3, 8, 0, 0, 2]], "connectivity"),
        ("element_tshell_node_indexes", [[1] * 7], "layout"),
    ],
)
def test_corrupt_connectivity_and_inconsistent_registries_are_not_partial(scene, key, bad, why):
    db, query = scene
    db.arrays[key] = np.array(bad, dtype=int if bad == [] else None)
    rejected(query("beam"), why)


def test_unavailable_or_incompatible_quantities_fail_closed(scene):
    db, query = scene
    rejected(query("beam", quantity="sxx", units="Pa"), "axial_force")
    rejected(query("beam", quantity="axial_force", units="MPa"), "force unit")
    rejected(query("beam", dict(kind="none"), "axial_force", "N"), "no entities")
    rejected(query("beam", dict(kind="ids", ids=[999])), "IDs not in the result")
    db.arrays["element_beam_axial_force"] = np.array([[1.0]])
    rejected(query("beam", quantity="axial_force", units="N"), "field axis")
    db.arrays["element_beam_is_alive"] = np.array([[np.nan, 1]])
    rejected(query("beam", validity="alive"), "stored deletion flags are invalid")
    db.arrays["node_displacement"] = np.array([[[1, 2, 3]]])
    rejected(query("node", configuration="deformed", state=3), "No stored deformed")
    rejected(query("node", quantity="displacement_x", units="mm"), "field axis")
    db.arrays["part_kinetic_energy"] = np.zeros((1, 4, 3))
    rejected(query("part", quantity="kinetic_energy", units="J"), "one scalar")
    db.arrays["element_shell_stress"] = np.zeros((1, 2, 5, 6))
    rejected(query("shell", quantity="sxx", units="MPa"), "specify stored_point")


def test_result_selection_and_q03_match_on_a_real_written_family(tmp_path):
    pytest.importorskip("lasso.dyna")
    from tests.test_field_metrics import write_synthetic

    source = write_synthetic(tmp_path / "d3plot")
    service = Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,)))
    selected = dict(entity_type="shell", predicate=dict(kind="parts", ids=[300]), validity="alive")
    query = service.query_entities(
        str(source), selected, source_kind="d3plot", state=3, quantity="sxx", units="MPa"
    )
    (row,) = query["data"]["entities"]
    field = service.extract_field(
        str(source), "shell", "sxx", state=3, mask="alive", units="MPa", output_format="none", part_ids=[300]
    )
    assert query["status"] == "partial" and field["status"] == "succeeded"
    assert row["entity_id"] == 101 and row["result"]["value"] == field["data"]["values"][0] == 300
