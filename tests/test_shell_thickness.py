"""Offline tests for shell thickness and a first-saved-state reference."""
import csv

import numpy as np
import pytest

from examples.workflows import fringe_readback as fringe
from examples.workflows import shell_thickness as client


@pytest.fixture
def arrays():
    return dict(
        timesteps=np.array([1.5, 3.]),
        part_ids=np.array([12, 400]),
        element_shell_ids=np.array([82, 91, 7, 43, 99]),
        element_shell_part_indexes=np.array([1, 1, 1, 1, 0]),
        element_shell_is_alive=np.array([[2., 2., 2., 2., 1.], [2., 2., 2., 0., 1.]]),
        element_shell_thickness=np.array([[2., 2., 1., 2., 3.], [1.5, 1., 2., 99., 100.]]),
    )


def test_changes_are_per_live_user_shell_and_relative_to_its_own_first_value(tmp_path, arrays):
    ids, rows = client.reference(arrays, 2, 400)
    assert ids == [7, 43, 82, 91]
    assert rows[2] == {82: 1.5, 91: 1., 7: 2.}
    out = tmp_path / "thickness.csv"
    changes = client.write_changes(out, 2, {1: 1.5, 2: 3.}, 400, rows[1], rows[2], rows[2])
    assert changes == dict(thinner=2, thicker=1, unchanged=0, min_percent=-100., min_percent_id=7,
                           max_percent=50., max_percent_id=91)
    with out.open(newline="", encoding="utf8") as stream:
        result = list(csv.DictReader(stream))
    assert [(int(r["element_id"]), float(r["thinning_percent"])) for r in result] == [
        (7, -100.), (82, 25.), (91, 50.),
    ]
    assert {r["first_time"] for r in result} == {"1.5"}


@pytest.mark.parametrize("problem", ["wrong_part", "duplicate", "foreign", "wrong_state", "mixed", "missing",
                                     "deleted", "mask", "bad_time", "nan", "zero", "negative", "flat"])
def test_unverifiable_pairing_or_values_fail(arrays, problem):
    if problem == "duplicate":
        arrays["element_shell_ids"][3] = 91
    elif problem == "foreign":
        arrays["element_shell_part_indexes"][1] = -1
    elif problem == "mixed":
        arrays["element_solid_part_indexes"] = np.array([1])
    elif problem == "missing":
        arrays["element_shell_is_alive"][0, 0] = 0
    elif problem == "deleted":
        arrays["element_shell_is_alive"][1, :4] = 0
    elif problem == "mask":
        arrays["element_shell_is_alive"][1, 3] = -2.
    elif problem == "bad_time":
        arrays["timesteps"][1] = 1.5
    elif problem in {"nan", "zero", "negative"}:
        arrays["element_shell_thickness"][1, 0] = {"nan": float("nan"), "zero": 0., "negative": -1.}[problem]
    elif problem == "flat":
        arrays["element_shell_thickness"][1, :3] = 2.
    with pytest.raises(ValueError):
        client.reference(arrays, 1 if problem == "wrong_state" else 2, 5 if problem == "wrong_part" else 400)


def test_native_table_needs_each_live_id_at_both_times_and_checks_interior_values(tmp_path, arrays):
    path = tmp_path / "results.csv"
    _, rows = client.reference(arrays, 2, 400)
    data = ("state,time,entity_id,thickness\n1,1.5,43,2\n1,1.5,82,2\n1,1.5,91,2\n1,1.5,7,1\n"
            "2,3,7,2\n2,3,91,1\n2,3,82,1.5\n")
    args = path, {1: 1.5, 2: 3.}, rows
    path.write_text(data, encoding="utf8")
    assert client.table_values(*args) == rows
    for wrong in (data.replace("1,1.5,43,2\n", ""), data.replace("2,3,7,2", "2,3,91,2"),
                  data.replace("82,1.5", "82,1.6"), data.replace("2,3,82", "2,4,82"),
                  data.replace("thickness", "stress_x"), data + "2,3,43,99\n"):
        path.write_text(wrong, encoding="utf8")
        with pytest.raises(ValueError):
            client.table_values(*args)


def test_element_scalar_uses_selector_zero_and_raw_positive_range():
    scl, commands = client.program(102, 5., 20, .8, 1.2, 1.2)
    assert 'SCLGetDataCenterFloatArray("thickness",SHELL,0,&v)' in scl
    assert 'SCLFringeDCToModel(SHELL,0,n,v,102,"shell thickness")' in scl
    assert "m 20\nisometric x\nac\nzoom 1.2" in commands and "range avgfrng none" in commands
    for zoom in (0., True, float("nan"), "1\nexit"):
        with pytest.raises(ValueError):
            client.program(102, 5., 20, .8, 1.2, zoom)
    with pytest.raises(ValueError):
        client.program(102, 5., 20, 0., 1.2, 1.2)


def test_rendered_rows_must_match_both_part_and_extraction(tmp_path, arrays, monkeypatch):
    files = {name: tmp_path / name for name in client.OUTPUTS}
    _, rows = client.reference(arrays, 2, 400)
    image = dict(quantity="thickness", time_digits=6, time="3", min="1", min_id=91, max="2", max_id=7,
                 ticks=[f"{v / 10:.3e}" for v in range(20, 9, -1)])
    monkeypatch.setattr("ls_prepost_mcp.fringe_thickness.read_fringe", lambda path, quantity: image)
    files["field-ready.txt"].write_text("5 3\n", encoding="utf8")
    data = "state,time,entity_id,part_id,thickness\n2,3,7,400,2\n2,3,82,400,1.5\n2,3,91,400,1\n"
    args = files, 5, 2, 3., 400, rows[2], dict(rows[2])
    files["native.csv"].write_text(data, encoding="utf8")
    assert client.check_image(*args) == image
    for wrong in (data.replace("400,1.5", "400,1.4"), data.replace("82,400", "82,12"),
                  data.replace("82,400", "43,400"), data.replace("82,400", "91,400")):
        files["native.csv"].write_text(wrong, encoding="utf8")
        with pytest.raises(ValueError):
            client.check_image(*args)
    files["native.csv"].write_text(data, encoding="utf8")
    image["ticks"][5] = "1.600e+00"
    with pytest.raises(ValueError, match=r"tick\[5\]"):
        client.check_image(*args)


def test_bolt_thickness_at_state_102_requires_matching_id_title_time_and_range():
    # Bolt_B_Explicit Part 20, thickness in stored units. Precision differs by LS-PrePost version.
    values = {200018: .8777551651000977, 200009: 1.2588708400726318}
    params = dict(time=5.00006628036499, values=values, quantity="thickness")
    img = dict(quantity="thickness", min="0.877755", min_id=200018, max="1.25887", max_id=200009,
               ticks=["1.259e+00", "1.221e+00", "1.183e+00", "1.145e+00", "1.106e+00", "1.068e+00",
                      "1.030e+00", "9.921e-01", "9.540e-01", "9.159e-01", "8.778e-01"])
    for digits, time in ((5, "5.0001"), (6, "5.00007")):
        data = dict(img, time=time, time_digits=digits)
        assert fringe.compare(data, **params) == []
        assert fringe.compare(dict(data, min_id=200005), **params) == ["min_id"]
        assert fringe.compare(dict(data, time="3.79984"), **params) == ["time"]
        with pytest.raises(ValueError, match="Unsupported field"):
            fringe.compare(dict(data, quantity="stress_x"), **params)
        for invalid in (0., -1.):
            with pytest.raises(ValueError, match="reference range"):
                fringe.compare(data, **{**params, "values": {200018: invalid, 200009: 1.25887}})


def test_public_thickness_runs_and_cross_part_controls():
    import json
    from pathlib import Path

    folder = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/q02-shell-thickness"
    runs = json.loads((folder / "workflow-evidence.json").read_bytes())["runs"]
    checks = json.loads((folder / "verified.json").read_bytes())
    assert len(checks) == 82
    assert len(runs) == 7 and sum(r["live"] for r in runs) == 2872
    by_part = {(r["file_version"], r["state"], r["part_id"]): r for r in runs}
    for row in runs:
        assert row["live"] * 2 == row["table_rows"]
        assert row["max_abs_error"] == 0
        assert row["min"] > 0 and row["max"] > row["min"]
        assert set(row["other_part_rejected"]) == {20, 110, 120} - {row["part_id"]}
        assert sum(row["thinning"][k] for k in ("thinner", "thicker", "unchanged")) == row["live"]
    plate = [by_part[f"4.{n}.0.1", 102, 20] for n in range(10, 14)]
    assert len({r["sha256"]["thickness.csv"] for r in plate}) == 1
    assert all(r["min_id"] == 200018 and r["max_id"] == 200009 for r in plate)
    assert by_part["4.13.0.1", 77, 20]["max"] > plate[-1]["max"]
    assert sum(by_part["4.13.0.1", 102, p]["live"] for p in (20, 110, 120)) == 648
