"""Exercise the 026 verification logic on a generated node grid, without a third-party model."""

import asyncio

import numpy as np
import pytest

from examples.workflows import surface_sets as sets


def lattice():
    return np.array([[-.06 + x*.0046, .04 + y*.0046, .14 + z*.005]
                     for z in range(5) for y in range(6) for x in range(6)])


def test_independent_grid_layout_and_member_lists():
    xyz = lattice()
    expected = sets.expected_ids(xyz)
    assert expected[901] == expected[905] == list(range(145, 181))
    assert expected[904] == [145, 146, 147, 151, 152, 157]
    assert len(expected[902]) == 30 and expected[902][:4] == [51, 52, 53, 56]
    grid = sets.grid_segments(expected[901], xyz)
    assert grid[0] == [145, 146, 152, 151] and grid[-1] == [173, 174, 180, 179]
    sets.verify_segments(grid, xyz, grid)
    rotated = [row[-1:] + row[:-1] for row in grid]
    sets.verify_segments(rotated, xyz, grid)
    assert sets.digest(grid) != sets.digest(rotated)


@pytest.mark.parametrize("change", ["drop", "add", "swap", "reverse", "bowtie", "wrong_node"])
def test_bad_member_or_normal_is_not_hidden_by_a_matching_count(change):
    xyz = lattice()
    expected = sets.grid_segments(list(range(145, 181)), xyz)
    broken = [row[:] for row in expected]
    if change == "drop":
        del broken[0]
    if change == "add":
        broken.append(broken[-1])
    if change == "swap":
        broken[0], broken[1] = broken[1], broken[0]
    if change == "reverse":
        broken[-1].reverse()
    if change == "bowtie":
        broken[3][0], broken[3][1] = broken[3][1], broken[3][0]
    if change == "wrong_node":
        broken[-1][0] = 172
    with pytest.raises(ValueError):
        sets.verify_segments(broken, xyz, expected)


@pytest.mark.parametrize("change", ["partial", "wrong_id", "skew", "reorder", "plane"])
def test_only_the_complete_pinned_plane_can_generate_faces(change):
    xyz = lattice()
    selected = list(range(145, 181))
    if change == "partial":
        selected.pop()
    if change == "wrong_id":
        selected[0] = 144
    if change == "skew":
        xyz[179, 0] += .0001
    if change == "reorder":
        selected.reverse()
    if change == "plane":
        xyz[159, 2] += .0001
    with pytest.raises(ValueError):
        sets.grid_segments(selected, xyz)


def test_same_filename_and_length_do_not_authorize_another_deck(tmp_path):
    source = tmp_path / "mesh_dummy.k"
    source.write_bytes(b" " * 21884)
    with pytest.raises(ValueError, match="unmodified"):
        asyncio.run(sets.run(source, tmp_path.parent / "unpublished"))


def test_set_identity_and_sequence_are_checked_independently(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    xyz = lattice()
    values = sets.expected_ids(xyz)
    rows = sets.grid_segments(values[901], xyz)
    lines = ["*KEYWORD"]
    for sid, kind in sets.KINDS.items():
        lines.extend([sets.NAMES[kind], f"{sid:10d}"])
        if kind == "segment":
            lines.extend("".join(f"{i:10d}" for i in row) for row in rows)
        else:
            ids = values[sid]
            lines.extend("".join(f"{i:10d}" for i in ids[j:j+8]) for j in range(0, len(ids), 8))
    raw = "\n".join([*lines, "*END", ""])
    path = tmp_path / "sets.k"
    path.write_text(raw, encoding="ascii")
    assert sets.read_sets(path, xyz) == {**values, 905: rows, 906: rows}
    for bad in (raw.replace("       904\n", "       903\n"),
                raw.replace("       145       146", "       146       145", 1),
                raw.replace("*SET_PART_LIST", "*SET_NODE_LIST")):
        path.write_text(bad, encoding="ascii")
        with pytest.raises(ValueError):
            sets.read_sets(path, xyz)
