"""Physical result identity across the overview, scalar/tensor extraction and histories."""

import numpy as np
import pytest

from ls_prepost_mcp.domain.results import lasso_backend as lb


def model():
    return dict(
        timesteps=np.array([0., 1., 2.]),
        part_ids=np.array([2, 1, 3]),
        part_titles_ids=np.array([2, 1, 3]),
        part_titles=np.array(["second", "first", "third"]),
        part_internal_energy=np.arange(9.).reshape(3, 3),
        element_solid_ids=np.array([29, 6]),
        element_solid_part_indexes=np.array([0, 1]),
        element_solid_stress=np.arange(36.).reshape(3, 2, 6),
        element_solid_is_alive=np.array([[2., 1.], [2., 1.], [0., 7.]]),
    )


@pytest.mark.parametrize("title_ids", [[2, 1, 3], [3, 2, 1], [3, 1, 2]])
def test_ambiguous_title_numbering_does_not_relabel_stored_user_ids(tmp_path, monkeypatch, title_ids):
    arrays = model()
    arrays["part_titles_ids"] = np.array(title_ids)
    monkeypatch.setattr(lb, "_arrays", lambda *a, **kw: arrays)
    info = lb.overview(tmp_path / "d3plot")
    assert info["part_id_scope"] == "stored_user_ids"
    assert info["part_title_mapping"] == "unconfirmed"
    assert info["parts"] == [dict(id=i, title=None) for i in (2, 1, 3)]
    assert any("ambiguous" in s.lower() for s in info["warnings"])
    record, = lb._history_from_arrays(arrays, "part", "internal_energy", [1])
    assert record["entity"] == 1 and record["values"] == [1., 4., 7.]
    field = lb.field(tmp_path / "d3plot", "solid", "sxx", mask="all", part_ids=[2])
    assert field["ids"].tolist() == [29] and field["alive"].tolist() == [False]


def test_verified_sequential_ordinal_table_and_stored_titles_keep_existing_mapping():
    arrays = model()
    arrays["part_titles_ids"] = np.array([1, 2, 3])
    expected = {1: "first", 2: "second", 3: "third"}
    assert lb._part_title_association(arrays) == (expected, [], "internal_ordinal")
    arrays["part_ids"] = np.array([1, 2, 3])
    arrays["part_titles_ids"] = np.array([2, 1, 3])
    assert lb._part_title_association(arrays) == (expected, [], "stored_user_ids")


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -1., .75])
@pytest.mark.parametrize("reader", ["overview", "sxx", "stress", "history"])
def test_invalid_stored_material_codes_cannot_become_living_elements(tmp_path, monkeypatch, value, reader):
    arrays = model()
    arrays["element_solid_is_alive"][-1, 1] = value
    monkeypatch.setattr(lb, "_arrays", lambda *a, **kw: arrays)
    source = tmp_path / "d3plot"
    with pytest.raises(lb.ResultsError, match="material codes"):
        if reader == "history":
            lb.history(source, "solid", "sxx", [6])
        elif reader == "overview":
            lb.overview(source)
        else:
            lb.field(source, "solid", reader, mask="all")


@pytest.mark.parametrize("bad", [np.ones((1, 2)), np.ones((3, 2, 1)), np.ones((2, 3)), np.ones(3)])
@pytest.mark.parametrize("reader", ["overview", "sxx", "history"])
def test_mask_axes_must_match_both_states_and_entity_registry(tmp_path, monkeypatch, bad, reader):
    arrays = model()
    arrays["element_solid_is_alive"] = bad
    monkeypatch.setattr(lb, "_arrays", lambda *a, **kw: arrays)
    source = tmp_path / "d3plot"
    with pytest.raises(lb.ResultsError, match="axes"):
        if reader == "history":
            lb.history(source, "solid", "sxx", [6])
        elif reader == "overview":
            lb.overview(source)
        else:
            lb.field(source, "solid", reader)


def test_non_boolean_positive_material_codes_remain_active_and_zero_is_deleted(tmp_path, monkeypatch):
    arrays = model()
    monkeypatch.setattr(lb, "_arrays", lambda *a, **kw: arrays)
    source = tmp_path / "d3plot"
    info = lb.overview(source)
    assert info["elements"]["solid"]["deleted_at_last_state"] == 1
    field = lb.field(source, "solid", "sxx")
    assert field["alive"].tolist() == [False, True] and field["extrema"]["count"] == 1
    first, second = lb.history(source, "solid", "sxx", [29, 6])
    assert first["alive"] == [True, True, False] and second["alive"] == [True, True, True]


def test_geometry_only_metadata_cannot_claim_a_deletion_count(tmp_path, monkeypatch):
    arrays = model()
    arrays["timesteps"] = np.empty(0)
    arrays["element_solid_is_alive"] = np.empty((0, 2))
    monkeypatch.setattr(lb, "_arrays", lambda *a, **kw: arrays)
    info = lb.overview(tmp_path / "d3plot")
    assert info["states"] == 0 and info["elements"]["solid"].get("deleted_at_last_state") is None


@pytest.mark.parametrize("quantity", ["stress", "sxx"])
def test_adaptive_epoch_sibling_refused_even_for_explicit_field_points(tmp_path, monkeypatch, quantity):
    source = tmp_path / "d3plot"
    source.touch()
    (tmp_path / "d3plotAA01").touch()
    monkeypatch.setattr(lb, "_arrays", lambda *a, **kw: pytest.fail("adaptive family reached the decoder"))
    with pytest.raises(ValueError, match="Adaptive mesh"):
        lb.field(source, "solid", quantity, stored_point=1)


@pytest.mark.parametrize("values", [
    np.ones((3, 1)), np.ones((2, 3)), np.ones((3, 3, 1)), np.ones((3, 3, 3)), np.ones(3),
    np.full((3, 3), np.nan), np.full((3, 3), np.inf),
])
def test_part_history_needs_numeric_finite_scalar_for_every_requested_part_and_state(values):
    arrays = model()
    arrays["part_internal_energy"] = values
    with pytest.raises(lb.ResultsError, match="Part history"):
        lb._history_from_arrays(arrays, "part", "internal_energy", [2])
