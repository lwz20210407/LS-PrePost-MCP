"""Strict controls for paired-color verification of densely projected shells."""

import hashlib
from types import SimpleNamespace

import numpy as np
import pytest

from ls_prepost_mcp import fringe_dense_control as control
from ls_prepost_mcp import fringe_dense_projection as projection
from ls_prepost_mcp import fringe_dense_window as dense
from ls_prepost_mcp.fringe_shell import PatchError


def grid():
    y, x = np.mgrid[:6, :9]
    points = np.stack([25 + 13*x - 2*y + .15*x*y, 12 + 3*x + 11*y + .03*x*x], axis=2)
    faces = np.stack([points[:-1, :-1], points[:-1, 1:], points[1:, 1:], points[1:, :-1]], axis=2)
    xy = faces.reshape(-1, 4, 2)
    center = (xy.min(axis=(0, 1)) + xy.max(axis=(0, 1))) / 2
    offset = (xy - center) / abs(xy - center).max() / 16
    vertices = np.rint((xy + [1/16, -1/16] + offset) * 256).astype(np.int64)
    return xy, projection.raster(vertices, (120, 150))


def test_known_subpixel_mesh_registration_reproduces_all_strokes():
    xy, line = grid()
    assert line.sum() == 1100
    solved = projection.register(xy, line)
    vertices = np.rint(solved * 256).astype(np.int64)
    assert np.array_equal(projection.raster(vertices, line.shape), line)
    assert abs(xy - solved).max() < 1


@pytest.mark.parametrize("change", ["missing", "extra", "shifted", "empty"])
def test_every_mesh_stroke_is_required(change):
    xy, line = grid()
    if change == "missing":
        y, x = np.argwhere(line)[30]
        line[y, x] = False
    elif change == "extra":
        line[110, 100] = True
    elif change == "shifted":
        line = np.roll(line, 2, axis=0)
    else:
        line[:] = False
    with pytest.raises(PatchError):
        projection.register(xy, line)


@pytest.mark.parametrize("change", ["hole", "foreign", "overlap", "reversed", "obscured"])
def test_subpixel_intersection_and_complete_fill_ownership(change):
    xy = np.array([[[4, 4], [14, 4], [14, 14], [4, 14]]], dtype=float)
    line = projection.raster((xy * 256).astype(np.int64), (18, 18))
    assert line.sum() == 40
    fill = np.zeros_like(line)
    fill[5:14, 5:14] = True
    cells = dense._cells(xy, line, fill)
    assert len(cells[0][0]) == 81
    if change == "hole":
        fill[8, 9] = False
    elif change == "foreign":
        fill[16, 14] = True
    elif change == "overlap":
        xy = np.concatenate([xy, xy + [0.1, 0.1]])
    elif change == "reversed":
        xy[:, [1, 2]] = xy[:, [2, 1]]
    else:
        line[9, 9], fill[9, 9] = True, False
    with pytest.raises(PatchError):
        dense._cells(xy, line, fill)


@pytest.mark.parametrize("value", [[202, 4, 4], [201, 5, 5], [201, 9, 4], [108, 4, 201]])
def test_control_locks_offset_and_gain_before_matching_colors(value):
    rgb = np.zeros((105, 165, 3), dtype=np.uint8)
    mask = np.zeros((5, 5), dtype=bool)
    rgb[102, 162] = [201, 4, 4]
    mask[2, 2] = True
    reference = rgb.copy()
    reference[102, 162] = [4, 201, 4]
    palette = np.eye(3) * 255
    seen, depth = dense._paired_colors(rgb, palette, reference, palette, mask)
    assert (seen[2, 2], depth[2, 2]) == (0, 1)
    rgb[102, 162] = [201, 5, 4]
    assert dense._paired_colors(rgb, palette, reference, palette, mask)[0][2, 2] == 0
    rgb[102, 162] = value
    with pytest.raises(PatchError):
        dense._paired_colors(rgb, palette, reference, palette, mask)


@pytest.mark.parametrize("change", ["diagonal", "conflicts", "centers", "witnesses"])
def test_classification_requires_three_way_and_spatial_evidence(change):
    data = np.array([[30, 40, 1, 3, 4, 4], [80, 30, 4, 7, 8, 8]])
    interior = np.array([[2, 3, 0], [4, 5, 0]])
    conflicts = np.array([6, 8, 0])
    coherent = conflicts.copy()
    assert dense._classify("minmax", data, interior, conflicts, coherent)["status"] == "succeeded"
    assert dense._classify("nodal", data, interior, conflicts, coherent)["status"] == "rejected"
    if change == "diagonal":
        coherent[2] = 1
    elif change == "conflicts":
        conflicts[2] = 1
    elif change == "centers":
        data[:, 3] = data[:, 4]
    else:
        interior[1, 1] = 1
    with pytest.raises(PatchError):
        dense._classify("minmax", data, interior, conflicts, coherent)


@pytest.mark.parametrize("change", [
    {"time": 1.01}, {"state": 3}, {"part_id": 11}, {"zoom": 1}, {"family_sha256": "foreign"},
    {"min": 3}, {"deleted": 1}, {"averaging": "nodal"}, {"file_version": "4.13.0.1"},
])
def test_control_bound_to_frame_profile_table_and_input(tmp_path, change):
    summary = dict(state=2, time=1.0, part_id=10, zoom=1.2, family="shell", family_files=2, deleted=0,
                   total_in_scope=2, alive=2, native_rows=2, file_version="4.14.0.1", family_sha256="family")
    path = tmp_path / "thickness.csv"
    path.write_bytes(b"element_id,part_id,state,time,thickness,native_thickness\n"
                     b"14,10,2,1.,2,2\n15,10,2,1.,1,1\n")
    hashes = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()}
    frame = dict(summary, quantity="thickness", averaging="none", status="succeeded", reference_state=1,
                 min=1, max=2, sha256=hashes)
    assert control._read_control(path, summary, frame) == {14: 2.0, 15: 1.0}
    with pytest.raises(PatchError):
        control._read_control(path, summary, frame | change)
    path.write_bytes(path.read_bytes().replace(b"15,10", b"16,10"))
    with pytest.raises(PatchError):
        control._read_control(path, summary, frame)


@pytest.mark.parametrize("dense_path", [False, True])
def test_no_fallback_when_selected_proof_fails(tmp_path, monkeypatch, dense_path):
    summary = dict(state=2, time=1.0, part_id=10, zoom=1.2, family="shell", view="isometric",
                   averaging="minmax", file_version="4.14.0.1", jobs={}, image={})
    calls = []

    def reject(*args, **kwargs):
        calls.append("jobs" in kwargs)
        if "jobs" in kwargs:
            kwargs["jobs"]["overview"] = "a" * 32
        raise ValueError("refused")

    monkeypatch.setattr(control, "needs_dense", lambda _: dense_path)
    monkeypatch.setattr(control.fringe_thickness, "run_frame", reject)
    monkeypatch.setattr(control.fringe_window_shell, "inspect_display", reject)
    with pytest.raises(ValueError, match="refused"):
        control.inspect_part(SimpleNamespace(), None, tmp_path, None, summary, None, (None, None), None, None)
    assert calls == [dense_path]
    assert summary["jobs"] == ({"control_overview": "a" * 32} if dense_path else {})
