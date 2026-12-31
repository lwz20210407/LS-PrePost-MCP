"""Strict, literal ASCII force-group keys and complete global/local rigid body rows."""

import pytest

from ls_prepost_mcp.domain.results import ascii_force_motion as reader
from ls_prepost_mcp.domain.results.lasso_backend import ResultsError

HEADER = "fixture\n ls-dyna ls971d R6.1.0 date 06/26/2012\n"
LEGEND = """{BEGIN LEGEND}
 Entity #  Title
  5    Group from set   5 (number  2 in input order)
  6    Group from set   6 (number  1 in input order)
{END LEGEND}
"""


def group(number, set_id, force, total, node=77):
    return f"""
 nodal group output number {number}
 nd# {node} xforce= 1.0 yforce= 2.0 zforce= {force} energy= 4.0 setid = {set_id}
 xtotal= 1 ytotal= 2 ztotal= {total} etotal= 4
"""


def forces():
    return (HEADER + LEGEND + reader.FORCE_CLOCK + " 1D-03\n" + group(1, 6, 3, 3.01) + group(2, 5, 5, 5.01)
            + reader.FORCE_CLOCK + " 0.002\n" + group(2, 5, 7, 7.01) + group(1, 6, 4, 4.01))


def body(identifier, z=7):
    return f"""rigid body {identifier}
global x y z x-rot y-rot z-rot
coordinates: 1000 2000 3000
displacements: 1 2 3 4 5 6
velocities: 9 8 {z} 6 5 4
accelerations: 8 9 10 11 12 13

principal or user defined local coordinate direction vectors
a b c
row 1 1 0 0
row 2 0 -1 0
row 3 0 0 -1

output in principal or user defined local coordinate directions
a b c a-rot b-rot c-rot
displacements: 1 -2 -3 4 -5 -6
velocities: 9 -8 -{z} 6 -5 -4
accelerations: 8 -9 -10 11 -12 -13
"""


def motion():
    return (HEADER + "1\nr i g i d b o d y m o t i o n a t cycle= 1 time= 0\n" + body(100) + body(98, 9)
            + "1\nr i g i d b o d y m o t i o n a t cycle= 5 time= 0.1\n" + body(98, 5) + body(100, 1))


def write(tmp_path, name, content):
    path = tmp_path / name
    path.write_bytes(content.replace("fixture", "caf\xe9").encode("latin1"))
    return path


def test_force_topology_keys_keep_overlapping_membership_and_written_totals(tmp_path):
    path = write(tmp_path, "nodfor", forces())
    d = reader.read(path, "z_force")
    assert d["ids"] == [77, 77] and d["time"] == [.001, .002]
    assert d["entity_metadata"]["set_ids"] == [6, 5]
    assert d["entity_metadata"]["node_rows"] == 4
    assert d["values"] == [[3, 5], [4, 7]]
    assert d["source_column_names"]["value"] == ["zforce="]
    totals = reader.read(path, "z_total")
    assert totals["ids"] == [6, 5] and totals["source_column_names"]["value"] == ["ztotal="]
    assert totals["values"] == [[3.01, 5.01], [4.01, 7.01]]
    for field in reader.NODE + reader.TOTAL:
        data = reader.read(path, field)
        assert data["entity_metadata"]["deletion_validity"] == "unknown"
        assert not data["entity_metadata"]["alive_mask_available"] and data["repeated_times_dropped"] == 0


@pytest.mark.parametrize("old,new", [
    ("energy= 4.0", "energy= *****"), ("ytotal= 2", "ytotal= NaN"), ("xforce= 1.0", "xforce= 1e999"),
    ("xforce= 1.0", "xforce= 1e-999"), ("xtotal= 1", "xtotal= -"), ("yforce=", "xforce="),
    ("setid = 6", "setid = 5"), ("6 (number  1", "6 (number  2"), ("6 (number  1", "7 (number  1"),
    ("0.002", "0.001"), ("output number 1", "output number 2"), ("nd# 77", "nd# 76"),
    (group(1, 6, 3, 3.01), group(1, 6, 3, 3.01).replace(" xtotal", " nd# 77 xforce= 1 yforce= 2 zforce= 3 "
                                                        "energy= 4 setid = 6\n xtotal")),
])
@pytest.mark.parametrize("field", ["z_force", "z_total"])
def test_force_refuses_wrong_legend_missing_overlap_and_unselected_invalid_fields(tmp_path, old, new, field):
    text = forces()
    assert old in text
    with pytest.raises(ResultsError):
        reader.read(write(tmp_path, "nodfor", text.replace(old, new, 1)), field)


def test_rigid_bodies_preserve_global_and_local_values_and_follow_printed_ids(tmp_path):
    path = write(tmp_path, "rbdout", motion())
    for component in reader.MOTION:
        d = reader.read(path, component)
        assert d["ids"] == [100, 98] and d["time"] == [0., .1]
        assert d["source_format"] == "rbdout" and not d["entity_metadata"]["coordinate_transform"]
    assert len(reader.MOTION) == 39
    z = reader.read(path, "z_velocity")
    assert z["values"] == [[7, 9], [1, 5]]
    assert z["source_column_names"]["value"] == ["velocities:", "z"]
    assert z["entity_metadata"]["frame"] == "global"
    c = reader.read(path, "c_velocity")
    assert c["values"] == [[-7, -9], [-1, -5]]
    assert c["entity_metadata"]["frame"] == "principal or user defined local"
    assert reader.read(path, "z_rotation_acceleration")["values"] == [[13, 13], [13, 13]]
    assert reader.read(path, "a_rotation_displacement")["values"] == [[4, 4], [4, 4]]
    assert reader.read(path, "y_coordinate")["values"] == [[2000, 2000], [2000, 2000]]


@pytest.mark.parametrize("old,new", [
    ("cycle= 5", "cycle= 1"), ("time= 0.1", "time= 0"), ("time= 0.1", "time= NaN"),
    ("accelerations: 8 -9", "accelerations: ***** -9"), ("row 2 0 -1 0", "row 2 0 0"),
    ("row 3 0 0 -1", "row 3 NaN 0 -1"), ("rigid body 100", "rigid body 98"),
    ("rigid body 100", "rigid body 111"), ("coordinates:", "velocity:"), ("x-rot", "z-rot"),
    ("a b c a-rot b-rot c-rot", "a b c c-rot b-rot a-rot"),
])
def test_motion_requires_complete_blocks_and_stable_body_membership(tmp_path, old, new):
    text = motion()
    assert old in text
    with pytest.raises(ResultsError):
        reader.read(write(tmp_path, "rbdout", text.replace(old, new, 1)), "z_displacement")


@pytest.mark.parametrize("name,source,field", [("nodfor", forces, "energy"), ("rbdout", motion, "x_coordinate")])
def test_unexpected_footer_partial_files_unknown_fields_and_resource_limits(tmp_path, monkeypatch, name, source, field):
    for text in ("", HEADER, source().rstrip()[:-15], source() + "unexpected\n",
                 source() + (" " * 17000) + "\n"):
        with pytest.raises(ResultsError):
            reader.read(write(tmp_path, name, text), field)
    path = write(tmp_path, name, source())
    with pytest.raises(ResultsError, match="component"):
        reader.read(path, "unknown")
    with monkeypatch.context() as guard:
        guard.setattr(reader, "MAX_ROWS", 3)
        with pytest.raises(ResultsError):
            reader.read(path, field)
    monkeypatch.setattr(reader, "MAX_BYTES", path.stat().st_size - 1)
    with pytest.raises(ResultsError):
        reader.read(path, field)
