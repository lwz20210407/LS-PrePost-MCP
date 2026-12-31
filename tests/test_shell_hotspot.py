"""Synthetic centroid, identity and ranking checks for the shell hotspot example."""

from types import SimpleNamespace

import numpy as np
import pytest

from examples.workflows import shell_hotspot as workflow


@pytest.fixture
def arrays():
    xyz = np.array([[0.0, 0.0, 1.0], [3.0, 0.0, 1.0], [0.0, 3.0, 1.0], [3.0, 3.0, 1.0]])
    return dict(
        timesteps=np.array([0.0, 1.0]),
        part_ids=np.array([8, 51]),
        node_ids=np.array([41, 12, 13, 72]),
        node_coordinates=xyz,
        node_displacement=np.stack([xyz, xyz + [0.0, 0.0, 2.0]]),
        element_shell_ids=np.array([107, 19, 330, 11]),
        element_shell_node_indexes=np.array([[0, 1, 2, 2], [0, 1, 3, 2], [0, 1, 2, 2], [0, 1, 2, 2]]),
        element_shell_part_indexes=np.array([1, 1, 0, 1]),
        element_shell_is_alive=np.array([[2, 2, 1, 2], [2, 2, 1, 0]]),
        element_shell_stress=np.arange(2 * 4 * 3 * 6, dtype=float).reshape(2, 4, 3, 6),
    )


def frame(tmp_path, arrays, box=(0.0, 0.0, 0.0, 4.0, 4.0, 4.0), configuration="deformed", point=2):
    return workflow.region(tmp_path / "d3plot", arrays, 2, 51, point, box, configuration)


def test_true_tri_centroid_at_inclusive_limits_with_state_specific_deletion(tmp_path, arrays):
    pytest.importorskip("ansys.dyna.core")
    box = [1.0, 1.0, 3.0] * 2
    result = frame(tmp_path, arrays, box)
    assert result["selected"].tolist() == [107]
    assert result["deleted_in_box"] == 1 and result["total"] == 3
    assert result["ids"].tolist() == [107, 19]
    assert result["centers"].tolist() == [[1.0, 1.0, 3.0]]
    np.testing.assert_array_equal(result["tensors"], arrays["element_shell_stress"][1, :2, 1, :])
    with pytest.raises(ValueError, match="Empty live"):
        frame(tmp_path, arrays, box, "reference")
    with pytest.raises(ValueError, match="Empty live"):
        frame(tmp_path, arrays, [0.75, 1.5, 3.0] * 2)


def test_reference_selects_reference_geometry_and_the_requested_result_state(tmp_path, arrays):
    pytest.importorskip("ansys.dyna.core")
    bounds = [0.0, 0.0, 0.0, 3.0, 3.0, 1.0]
    result = frame(tmp_path, arrays, bounds, "reference")
    assert result["selected"].tolist() == [19, 107]
    assert result["corners"].tolist() == [[41, 12, 72, 13], [41, 12, 13, 13]]
    assert result["centers"].tolist() == [[1.5, 1.5, 1.0], [1.0, 1.0, 1.0]]
    assert result["state"] == 2 and result["deleted_in_box"] == 1
    with pytest.raises(ValueError, match="Empty live"):
        frame(tmp_path, arrays, bounds, "deformed")


@pytest.mark.parametrize(
    "error",
    ["absent", "wrong shape", "bad part", "invalid flag", "no flags", "duplicate", "corrupt xyz", "corner"],
)
def test_unconfirmed_or_missing_data_cannot_be_substituted(tmp_path, arrays, error):
    if error == "absent":
        del arrays["node_displacement"]
    elif error == "wrong shape":
        arrays["node_displacement"] = arrays["node_displacement"][:1]
    elif error == "bad part":
        arrays["part_titles_ids"] = arrays.pop("part_ids")
    elif error == "invalid flag":
        arrays["element_shell_is_alive"][1, 1] = 1
    elif error == "no flags":
        del arrays["element_shell_is_alive"]
    elif error == "duplicate":
        arrays["element_shell_ids"][3] = 19
    elif error == "corrupt xyz":
        arrays["node_displacement"][1, 2, 1] = np.nan
    else:
        pytest.importorskip("ansys.dyna.core")
        arrays["element_shell_node_indexes"][0, 0] = 1
    with pytest.raises(ValueError):
        frame(tmp_path, arrays)


@pytest.mark.parametrize("point", [0, 4, True, None])
def test_no_implicit_or_unavailable_sampling(tmp_path, arrays, point):
    with pytest.raises(ValueError, match="Explicit stored"):
        frame(tmp_path, arrays, point=point)


def test_peak_uses_all_exact_ties_and_lowest_id_but_no_rounding():
    ids = np.array([13, 56, 199])
    assert workflow.peak(ids, np.array([0.0, 0.0, 0.0])) == (13, 3, 0.0)
    assert workflow.peak(ids, np.array([2.0, 4.0, 4.0])) == (56, 2, 4.0)
    higher = np.nextafter(4.0, np.inf)
    assert workflow.peak(ids, np.array([2.0, 4.0, higher])) == (199, 1, higher)
    with pytest.raises(ValueError):
        workflow.peak(ids, np.array([1.0, np.nan, 100.0]))
    with pytest.raises(ValueError):
        workflow.peak(ids[::-1], np.ones(3))


@pytest.mark.parametrize(
    "error",
    [None, "wrong state", "partial warning", "id", "coordinates", "material", "part", "corners", "deleted"],
)
def test_identify_requires_exact_closure_except_missing_material_and_section(arrays, error):
    conn = arrays["element_shell_node_indexes"][[1, 0]]
    data = dict(
        selected=np.array([19, 107]),
        state=2,
        configuration="deformed",
        part_id=51,
        corners=arrays["node_ids"][conn],
        xyz=arrays["node_displacement"][1, conn],
    )
    entities = [
        dict(
            entity_id=int(uid),
            entity_type="shell",
            part_id=51,
            material_id=None,
            section_id=None,
            node_ids=data["corners"][i].tolist(),
            node_coordinates=data["xyz"][i].tolist(),
        )
        for i, uid in enumerate(data["selected"])
    ]
    job = SimpleNamespace(
        operation="query_entities",
        status="partial",
        error=None,
        backend=workflow.lb.backend(),
        checks=[SimpleNamespace(name="input_bytes_unchanged", status="passed")],
        warnings=[
            "Material user IDs are unavailable for one or more identified Parts; no numeric fallback was used",
            "d3plot does not identify keyword material/section user IDs; no neighboring model was loaded",
        ],
        data=dict(
            source_kind="d3plot",
            configuration="deformed",
            validity="alive",
            state=2,
            read_only=True,
            count=2,
            entities=entities,
        ),
    )
    if error is None:
        workflow.check_geometry(job, data, slice(0, 2))
        return
    if error == "wrong state":
        job.data["state"] = 1
    elif error == "partial warning":
        job.warnings.append("Unexpected")
    elif error == "id":
        entities[1]["entity_id"] = 19
    elif error == "coordinates":
        entities[1]["node_coordinates"][2][0] += 0.001
    elif error == "material":
        entities[0]["material_id"] = 51
    elif error == "part":
        entities[1]["part_id"] = 8
    elif error == "corners":
        entities[1]["node_ids"].reverse()
    else:
        job.data["validity"] = "all"
    with pytest.raises(ValueError):
        workflow.check_geometry(job, data, slice(0, 2))


def test_peak_band_uses_stress_scale_not_display_digits():
    ids = np.array([2, 14, 72])
    high = np.float64(90_000_000.0)
    first, near = workflow.neighborhood(ids, np.array([np.nextafter(high, 0.0), high, high - 0.001]))
    assert first["element_id"] == 14 and first["tie_count"] == 1
    assert first["near_count"] == 2 and first["near_ids_preview"] == [14, 2]
    assert near.tolist() == [True, True, False]
    assert first["runner_up"]["gap"] > 0
    zero, near = workflow.neighborhood(ids, np.zeros(3))
    assert zero["near_threshold"] == 0 and zero["tie_count"] == 3 and near.all()
    single, near = workflow.neighborhood(ids[:1], np.array([1e-12]))
    assert single["runner_up"] is None and near[0]
