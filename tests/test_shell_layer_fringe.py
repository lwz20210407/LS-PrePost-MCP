"""Check per-user-ID agreement, refusal of ambiguous layers and changed evidence."""

import json

import numpy as np
import pytest

from examples.workflows import shell_layer_fringe as workflow


def proof():
    return dict(status="matched", family="shell", quantity="stress", units="as_stored",
                components=list(workflow.tensor.STRESS), requested_selectors=["outer"],
                mapping={"outer": 5}, selected_user_ids=[801, 4], active=2, stored_points=5,
                reader=[dict(point=i) for i in range(1, 6)], native=[dict(matches=[5], selector="outer")])


@pytest.mark.parametrize("point", [1, 3, 5])
def test_point_is_measured_not_assumed(point):
    report = proof()
    report["mapping"]["outer"] = point
    report["native"][0]["matches"] = [point]
    assert workflow.select(report, "outer") == point


@pytest.mark.parametrize("changes", [
    dict(status="rejected"), dict(family="solid"), dict(units="MPa"), dict(quantity="von_mises"),
    dict(components=["sxx"]), dict(requested_selectors=["mid"]), dict(stored_points=3),
    dict(selected_user_ids=[4, 4]), dict(selected_user_ids=[0, 5]), dict(active=4),
    dict(mapping={"outer": 2}), dict(mapping={"mid": 5}), dict(reader=[]),
    dict(native=[dict(matches=[], selector="outer")]), dict(native=[dict(matches=[1, 2, 5], selector="outer")]),
    dict(native=[dict(matches=[1], selector="inner")]), dict(native=[]),
])
def test_unbound_or_ambiguous_point_refused(changes):
    with pytest.raises(ValueError):
        workflow.select(proof() | changes, "outer")


def records():
    raw = np.array([[3., 0, 0, 0, 0, 0], [0., 0, 0, 0, -2, 0], [8., 8, 8, 0, 0, 0]])
    live = {44: 0., 81: 3., 3: float(np.sqrt(12))}
    extrema = dict(count=3, min=dict(id=44, value=0.), max=dict(id=3, value=live[3]))
    return [81, 3, 44], raw, raw.copy(), live, extrema


def test_tensor_invariants_by_user_id_include_hydrostatic_and_shear():
    values = workflow.crosscheck(*records())
    for vector in values:
        np.testing.assert_allclose(vector, [3, np.sqrt(12), 0], rtol=1e-12, atol=0)


@pytest.mark.parametrize("error", ["id", "count", "permutation", "tie", "minimum", "maximum", "scalar", "tensor"])
def test_silent_mismatches_refused(error):
    ids, raw, measured, live, extrema = records()
    if error == "id":
        ids[0] = 1
    elif error == "count":
        extrema["count"] += 1
    elif error == "permutation":
        ids.reverse()
    elif error == "tie":
        extrema["max"]["id"] = 81
    elif error == "minimum":
        extrema["min"]["value"] = 1e-16
    elif error == "maximum":
        extrema["max"]["value"] = 3.
    elif error == "scalar":
        live[44] = 1e-22
    else:
        raw[0, 3] = -10.
    with pytest.raises(ValueError):
        workflow.crosscheck(ids, raw, measured, live, extrema)


def test_id_bound_job_record(tmp_path):
    job = "a" * 32
    path = tmp_path / "jobs" / job
    path.mkdir(parents=True)
    data = dict(job_id=job, status="succeeded")
    manifest = path / "job.json"
    manifest.write_text(json.dumps(data))
    assert workflow.checked_job(tmp_path, job) == (path, data)
    for invalid in ("../" + job, 0, "a" * 31, job.upper()):
        with pytest.raises(ValueError, match="job ID"):
            workflow.checked_job(tmp_path, invalid)
    for changed in (data | dict(status="failed"), data | dict(job_id="b"*32)):
        manifest.write_text(json.dumps(changed))
        with pytest.raises(ValueError, match="failed job"):
            workflow.checked_job(tmp_path, job)


@pytest.mark.parametrize("options", [dict(state=False), dict(state=0), dict(layer="guess"),
                                      dict(zoom=True), dict(zoom=float("nan")), dict(zoom=11)])
def test_input_before_launch(tmp_path, options):
    kwargs = dict(state=1, layer="mid", native_executable=tmp_path / "unused")
    target = tmp_path / "output"
    with pytest.raises(ValueError, match="Invalid shell"):
        workflow.run(tmp_path / "d3plot", target, **(kwargs | options))
    assert not target.exists()


def test_output_must_not_be_inside_original(tmp_path):
    args = dict(state=1, layer="mid", native_executable=tmp_path / "unused")
    with pytest.raises(ValueError, match="outside"):
        workflow.run(tmp_path / "d3plot", tmp_path / "render", **args)


def plot(work, rows, total=2):
    ident = "b" * 32
    directory = work / "jobs" / ident
    directory.mkdir(parents=True)
    (directory / "job.json").write_text(json.dumps(dict(job_id=ident, status="succeeded")))
    path, marker = directory / "native.csv", directory / "field-ready.txt"
    path.write_text("state,time,entity_id,part_id,von_mises\n" + "".join(rows), encoding="utf8")
    marker.write_text(f"{total} {len(rows)}")
    return dict(jobs=dict(render=ident), time=1.25, state=3, total_in_scope=2, native_rows=len(rows),
                part_id=8, max_abs_error=0, sha256={p.name: workflow.digest(p) for p in (path, marker)})


def test_native_fringe_comparison_is_by_id(tmp_path):
    data = plot(tmp_path, ["3,1.25,47,8,3.5\n", "3,1.25,2,8,0.0\n"])
    args = (tmp_path, data, [2, 47], np.array([0., 3.5]), np.array([0., 3.5]))
    assert workflow.native_plot_values(*args).tolist() == [0, 3.5]
    with pytest.raises(ValueError, match="tensor"):
        workflow.native_plot_values(*args[:-1], np.array([1e-24, 3.5]))
    data["sha256"]["native.csv"] = "0" * 64
    with pytest.raises(ValueError, match="Changed"):
        workflow.native_plot_values(*args)


@pytest.mark.parametrize("second", [
    "3,1.25,47,8,3.5", "3,1.25,2,9,0", "3,1.25,2,8,NaN", "3,1.25,2,8,1e-24",
    "4,1.25,2,8,0", "3,1.26,2,8,0", "3,1.25,21,8,0", "3,1.25,2,8,3.5,extra",
])
def test_bad_render_rows_are_rejected(tmp_path, second):
    data = plot(tmp_path, ["3,1.25,47,8,3.5\n", second+"\n"])
    values = np.array([0., 3.5])
    with pytest.raises(ValueError):
        workflow.native_plot_values(tmp_path, data, [2, 47], values, values)


def test_deleted_ids_do_not_participate_in_extrema(tmp_path):
    data = plot(tmp_path, ["3,1.25,47,8,3.5\n", "3,1.25,2,8,0\n", "3,1.25,44,8,99999\n"], total=3)
    data["total_in_scope"] = 3
    v = np.array([0., 3.5])
    assert workflow.native_plot_values(tmp_path, data, [2, 47], v, v).tolist() == [0, 3.5]
