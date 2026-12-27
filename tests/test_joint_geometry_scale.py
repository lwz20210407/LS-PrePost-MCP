"""Check joint geometry at extreme scales without overflowing squared distances."""

import json
import math

import numpy as np
import pytest

from ls_prepost_mcp.domain.model import KeywordDeck, joint_checks


def geometry(kind, points, size):
    required, coincident, _ = joint_checks.RULES[kind]
    positions = {i: np.array(p, dtype=float) for i, p in enumerate(points, 1)}
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        results = joint_checks._geometry(kind, {i: i for i in required}, required, coincident,
                                         positions, size, {})
    json.dumps(results, allow_nan=False)
    return results


ORIGIN = (0., 0., 0.)
END = (5e199, 0., 0.)


def test_large_model_extent_never_makes_a_valid_hinge_axis_zero(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    text = ("*KEYWORD\n*NODE\n1,0,0,0\n2,0,0,0\n3,5e199,0,0\n4,5e199,0,0\n"
            "*SET_NODE_LIST\n10\n1,3\n*SET_NODE_LIST\n11\n2,4\n"
            "*CONSTRAINED_NODAL_RIGID_BODY\n101,0,10\n102,0,11\n*CONSTRAINED_JOINT_REVOLUTE\n1,2,3,4\n*END\n")
    path = tmp_path / "large.k"
    path.write_bytes(text.encode("ascii"))
    with np.errstate(over="raise", invalid="raise"):
        report = joint_checks.check_joints(KeywordDeck.load(path))
    assert len(report["joints"]) == 1 and report["joints"][0]["kind"] == "REVOLUTE"
    assert not report["errors"] and not report["unverified"]
    assert path.read_bytes() == text.encode("ascii")


@pytest.mark.parametrize("offset,severity", [(1e198, "errors"), (1e197, "warnings")])
def test_revolute_retains_finite_gap_and_severity(offset, severity):
    item, = geometry("REVOLUTE", [ORIGIN, (0., offset, 0.), END, END], 6e199)
    assert item[0] == severity
    assert item[1]["kind"] == "joint_nodes_not_coincident" and item[1]["gap"] == offset


def test_universal_axes_are_classified_by_direction_before_forming_products():
    assert not geometry("UNIVERSAL", [ORIGIN, ORIGIN, END, (0., 5e199, 0.)], 8e199)
    for other, expected in [(END, 1.), (ORIGIN, 0.)]:
        (severity, result), = geometry("UNIVERSAL", [ORIGIN, ORIGIN, END, other], 8e199)
        assert severity == "errors" and result["kind"] == "universal_axes_not_perpendicular"
        assert result["cos"] == expected


def test_large_offset_not_mistaken_for_collinearity():
    assert not geometry("TRANSLATIONAL", [ORIGIN, ORIGIN, END, END, (0., 1e199, 0.), (0., 1e199, 0.)], 6e199)
    (level, result), = geometry("TRANSLATIONAL", [ORIGIN, ORIGIN, END, END, END, END], 6e199)
    assert level == "errors" and result["kind"] == "joint_collinear_nodes"


def test_unrepresentable_geometry_reports_unverified_without_fake_findings():
    (level, result), = geometry("SPHERICAL", [ORIGIN, END], math.inf)
    assert level == "unverified" and "range" in result["reason"]


def test_line_check_handles_large_parallel_offsets():
    first = ("REVOLUTE", np.array(END), np.zeros(3), {})
    with np.errstate(over="raise", invalid="raise"):
        assert joint_checks._on_one_line([first, ("REVOLUTE", np.array(END), np.array(END), {})])
        assert not joint_checks._on_one_line([first, ("REVOLUTE", np.array(END), np.array([0., 1e199, 0.]), {})])
