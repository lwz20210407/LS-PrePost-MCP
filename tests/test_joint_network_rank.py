"""Coupled constraints in connected rigid-body networks, checked by hand counts and exact arithmetic."""

import asyncio
import itertools
import random
from dataclasses import replace
from fractions import Fraction

import numpy as np
import pytest

from examples.workflows import joint_constraint_rank as pairwise
from examples.workflows import joint_network_rank as network
from ls_prepost_mcp.domain.model import joint_checks

X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)
TURN = np.array([[2, -1, 2], [2, 2, -1], [-1, 2, 2]])  # Three times a proper rotation.


def joint(a, b, kind, pin, axis=Z, other=None, label=None):
    pin, axis = np.asarray(pin), np.asarray(axis)
    if other is None:
        other = next(np.cross(axis, e) for e in np.eye(3, dtype=int) if np.cross(axis, e).any())
    points = [pin, pin, pin + axis, pin + (other if kind == "UNIVERSAL" else axis), pin + other, pin + other]
    return network.Joint((a, b), kind, np.array(points[:len(joint_checks.RULES[kind][0])]), label or f"{a}-{b}")


def ring(kinds, pins, axes):
    n = len(kinds)
    return [joint(i, (i + 1) % n, *item) for i, item in enumerate(zip(kinds, pins, axes))]


SQUARE = [(0, 0, 0), (0, 2, 0), (4, 3, 0), (5, 0, 0)]
FOUR_BAR = ring(["REVOLUTE"] * 4, SQUARE, [Z] * 4)
RSSR = ring(["REVOLUTE", "SPHERICAL", "SPHERICAL", "REVOLUTE"],
            [(0, 0, 0), (0, 2, 1), (4, 3, 5), (5, 0, 0)], [Z, Z, Z, X])
TRIANGLE = ring(["REVOLUTE"] * 3, SQUARE[:3], [Z] * 3)
SKEW = ([(0, 0, 0), (3, 1, 0), (5, 4, 2), (4, 6, 5), (1, 5, 7), (-2, 2, 4), (-3, -1, 1)],
        [(1, 0, 2), (0, 1, 1), (3, 1, 0), (1, -2, 1), (2, 1, 1), (-1, 1, 3), (1, 4, -1)])


def only(joints, **options):
    row, = network.analyze(joints, **options)["networks"]
    return row


def exact(joints):
    """Rank over the rationals from unreduced 6n coordinates. Shares no code with the workflow."""
    bodies = sorted({b for j in joints for b in j.bodies})
    rows = []
    for item in joints:
        p = [[int(v) for v in point] for point in item.points]

        def cross(u, v):
            return [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]

        full, none = [list(X), list(Y), list(Z)], []
        if item.kind in ("SPHERICAL", "LOCKING"):
            shift, spin = full, full if item.kind == "LOCKING" else none
        else:
            axis = [b - a for a, b in zip(p[0], p[2])]
            e = next(c for c in (cross(axis, u) for u in full) if any(c))
            plane = [e, cross(axis, e)]
            shift, spin = {
                "REVOLUTE": (full, plane), "CYLINDRICAL": (plane, plane), "TRANSLATIONAL": (plane, full),
                "PLANAR": ([axis], plane),
                "UNIVERSAL": (full, [cross(axis, [b - a for a, b in zip(p[1], p[3])])]),
            }[item.kind]
        for u, w in [(u, cross(p[0], u)) for u in shift] + [([0] * 3, u) for u in spin]:
            row = [Fraction(0)] * (6 * len(bodies))
            for body, sign in zip(item.bodies, (1, -1)):
                start = 6 * bodies.index(body)
                row[start:start + 6] = [Fraction(sign * v) for v in u + w]
            rows.append(row)
    rank = 0
    for column in range(6 * len(bodies)):
        pivot = next((i for i in range(rank, len(rows)) if rows[i][column]), None)
        if pivot is None:
            continue
        rows[rank], rows[pivot] = rows[pivot], rows[rank]
        for i in range(rank + 1, len(rows)):
            if rows[i][column]:
                factor = rows[i][column] / rows[rank][column]
                rows[i] = [a - factor * b for a, b in zip(rows[i], rows[rank])]
        rank += 1
    return rank


# Hand counts: internal DOF, redundant equations.
@pytest.mark.parametrize("joints,free,extra", [
    # Open chain: every joint keeps its own freedom, 1 + 3 + 2.
    ([joint(0, 1, "REVOLUTE", (0, 0, 0)), joint(1, 2, "SPHERICAL", (3, 0, 0)),
      joint(2, 3, "UNIVERSAL", (5, 1, 0))], 6, 0),
    # Planar four-bar: 3 * 3 - 4 * 2 = 1. Out of plane, three equations repeat.
    (FOUR_BAR, 1, 3),
    # Slider-crank with parallel hinges has the same count.
    (ring(["REVOLUTE"] * 3 + ["TRANSLATIONAL"], [(0, 0, 0), (1, 2, 0), (6, 0, 0), (6, 0, 0)], [Z, Z, Z, X]), 1, 3),
    # Concurrent hinges: the spherical four-bar has 3 * 3 - 4 * 2 = 1.
    (ring(["REVOLUTE"] * 4, [(0, 0, 0)] * 4, [Z, (1, 0, 3), (1, 2, 2), (0, 2, 1)]), 1, 3),
    # RSSR: crank motion and coupler spin, 18 - 16 = 2.
    (RSSR, 2, 0),
    # Generic closed loops of n hinges: 6 (n - 1) - 5 n = n - 6 for n of at least 6.
    (ring(["REVOLUTE"] * 7, *SKEW), 1, 0),
    (ring(["REVOLUTE"] * 6, SKEW[0][:6], SKEW[1][:6]), 0, 0),
    # Three parallel hinges form a rigid planar truss, 12 relative DOF against 15 equations.
    (TRIANGLE, 0, 3),
    (ring(["LOCKING"] * 3, SQUARE[:3], [Z] * 3), 0, 6),
    # Flat four-bar: one more instantaneous freedom that a finite motion does not have.
    (ring(["REVOLUTE"] * 4, [(0, 0, 0), (1, 0, 0), (3, 0, 0), (7, 0, 0)], [Z] * 4), 2, 4),
])
def test_analytic_counts(joints, free, extra):
    row = only(joints)
    assert row["status"] == "evaluated" and row["common_rigid_dof"] == 6
    assert (row["internal_dof"], row["redundancy"]) == ([free] * 2, [extra] * 2)
    assert (row["immobilized"], row["redundant"]) == (free == 0, extra > 0)
    assert row["coupled_redundancy"] == extra and row["rank"] == [exact(joints)] * 2
    assert row["equations"] - extra == row["relative_dof"] - free


def test_every_two_body_result_matches_the_pair_workflow():
    kinds = [kind for kind, rule in joint_checks.RULES.items() if rule[2] is not None]
    for first, second in itertools.product(kinds, repeat=2):
        joints = [joint(0, 1, first, (1, 2, 3), (1, 2, 2), label="a"),
                  joint(1, 0, second, (5, 1, -2), (2, -1, 0), label="b")]
        row, old = only(joints), pairwise.rank_passive_group([(j.kind, j.points) for j in joints])
        assert row["status"] == "evaluated" and row["rank"] == [old["rank"]] * 2 == [exact(joints)] * 2
        assert row["coupled_redundancy"] == 0 and row["internal_dof"][0] == old["remaining_local_dof"]
        assert not row["blocks"][0]["loop"]


def test_random_networks_match_exact_rational_rank():
    rng, evaluated, redundant = random.Random(12), 0, 0
    kinds = [kind for kind, rule in joint_checks.RULES.items() if rule[2] is not None]
    for _ in range(60):
        n = rng.randint(3, 6)
        links = [(rng.randrange(i), i) for i in range(1, n)]
        links += [tuple(rng.sample(range(n), 2)) for _ in range(rng.randint(0, 3))]
        flat = rng.random() < .5
        joints = []
        for k, (a, b) in enumerate(links):
            pin = [rng.randint(-4, 4) for _ in range(2)] + [0 if flat else rng.randint(-4, 4)]
            axis = Z if flat else rng.choice([X, Y, Z, (1, 2, 2), (1, -1, 0)])
            joints.append(joint(a, b, rng.choice(kinds), pin, axis, label=f"j{k}"))
        row = only(joints)
        # These small integer layouts are well separated, so no case may hide behind sensitivity.
        assert row["status"] == "evaluated"
        rank = exact(joints)
        assert row["rank"] == [rank] * 2 and row["internal_dof"][0] == 6 * (n - 1) - rank
        evaluated += 1
        redundant += row["redundant"]
        # A joint is involved exactly when removing it loses fewer ranks than its own equations.
        listed = {label for block in row["blocks"] for label in block["redundant_joints"]}
        assert listed == {j.label for j in joints if rank - exact([i for i in joints if i is not j])
                          < joint_checks.RULES[j.kind][2]}
    assert evaluated == 60 and 10 < redundant < 60


@pytest.mark.parametrize("joints", [FOUR_BAR, RSSR, TRIANGLE])
@pytest.mark.parametrize("scale,shift", [(1., 0.), (1e-3, 2.), (2e4, -3e5), (1., 4e4)])
def test_rotation_translation_scale_and_order_do_not_change_the_count(joints, scale, shift):
    expected = only(joints)
    rng = random.Random(3)
    for _ in range(4):
        order = list(range(4))
        rng.shuffle(order)
        moved = []
        for item in joints:
            a, b = (order[body] for body in item.bodies)
            flip = rng.random() < .5
            points = item.points @ (TURN.T / 3.) * scale + np.array([shift, -shift, shift / 3])
            moved.append(replace(item, bodies=(b, a) if flip else (a, b), points=points))
        rng.shuffle(moved)
        row = only(moved)
        for key in ("status", "rank", "internal_dof", "redundancy", "coupled_redundancy", "immobilized"):
            assert row[key] == expected[key]
        assert set(row["blocks"][0]["redundant_joints"]) == set(expected["blocks"][0]["redundant_joints"])


def test_disconnected_networks_stay_separate_and_free_bodies_are_not_immobilized():
    other = [replace(j, bodies=tuple(b + 10 for b in j.bodies)) for j in TRIANGLE]
    result = network.analyze(FOUR_BAR + other, bodies=[0, 10, 99])
    assert result["unconnected_bodies"] == ["99"]
    assert [(r["internal_dof"][0], r["immobilized"], r["common_rigid_dof"]) for r in result["networks"]] == [
        (1, False, 6), (0, True, 6)]
    assert network.analyze([], bodies=[7]) == dict(networks=[], unconnected_bodies=["7"])


def test_redundancy_is_located_in_its_loop_and_pair_redundancy_is_kept_apart():
    # A rigid triangle, a mechanism sharing body 0, and a doubled hinge on a tail.
    second = [replace(j, bodies=tuple(b and b + 10 for b in j.bodies), label=f"s{j.label}") for j in RSSR]
    tail = [joint(2, 30, "REVOLUTE", (0, 9, z), label=f"t{z}") for z in (0, 4)]
    row = only(TRIANGLE + second + tail)
    found = {len(b["bodies"]): b for b in row["blocks"]}
    assert (found[3]["redundancy"], found[4]["redundancy"], found[2]["redundancy"]) == ([3, 3], [0, 0], [5, 5])
    assert found[3]["immobilized"] and not found[4]["immobilized"]
    assert set(found[3]["redundant_joints"]) == {j.label for j in TRIANGLE}
    assert found[4]["redundant_joints"] == [] and set(found[2]["redundant_joints"]) == {"t0", "t4"}
    assert (row["coupled_redundancy"], row["redundancy"], row["internal_dof"]) == (3, [8, 8], [3, 3])
    assert row["rank"] == [exact(TRIANGLE + second + tail)] * 2
    # Doubling one hinge inside a loop adds five equations that the pair review already reports.
    double = FOUR_BAR + [joint(0, 1, "REVOLUTE", (0, 0, 5), label="twin")]
    row = only(double)
    assert (row["redundancy"], row["coupled_redundancy"], row["internal_dof"]) == ([8, 8], 3, [1, 1])


def test_near_degeneracy_reports_ranges_and_no_verdict():
    tilted = list(FOUR_BAR)
    tilted[1] = replace(tilted[1], points=tilted[1].points + np.outer([0, 0, 1, 1], [1e-5, 0, 0]))
    row = only(tilted)
    assert row["status"] == "sensitive" and row["internal_dof"] == [0, 1] and row["redundancy"][1] == 3
    assert not {"redundant", "immobilized", "coupled_redundancy"} & row.keys()
    values = row["blocks"][0]["singular_values"]
    assert values["smallest_kept"] > network.LOOSE >= values["largest_dropped"] > network.STRICT
    clear = list(FOUR_BAR)
    clear[1] = replace(clear[1], points=clear[1].points + np.outer([0, 0, 1, 1], [.2, 0, 0]))
    assert only(clear)["status"] == "evaluated" and only(clear)["immobilized"]


def test_nearly_concurrent_pins_are_not_rescaled_into_a_definite_answer():
    def spheres(gap):
        return [joint(0, 1, "SPHERICAL", (0., 0., 0.), label="a"),
                joint(0, 1, "SPHERICAL", (gap, 0., 0.), label="b"),
                joint(1, 2, "REVOLUTE", (0., 0., 0.))]
    assert only(spheres(1.))["internal_dof"] == [2, 2]
    joints = ring(["REVOLUTE"] * 4, [(0, 0, 0)] * 4, [Z, (1, 0, 3), (1, 2, 2), (0, 2, 1)])
    for gap, status in [(1e-15, "evaluated"), (1e-6, "sensitive"), (.5, "evaluated")]:
        moved = list(joints)
        moved[2] = replace(moved[2], points=moved[2].points + np.array([gap, 0., 0.]))
        assert only(moved)["status"] == status
    far = [replace(j, points=j.points * 1e-9 + 1e6) for j in FOUR_BAR]
    with pytest.raises(ValueError, match="too coarse"):
        network.analyze(far)


def test_long_chains_keep_definite_ranks_and_limits_stop_large_blocks(monkeypatch):
    chain = [joint(i, i + 1, "REVOLUTE", (i, i % 3, i % 5), Z if i % 2 else X) for i in range(1500)]
    row = only(chain)
    assert row["status"] == "evaluated" and row["internal_dof"] == [1500, 1500] and not row["redundant"]
    monkeypatch.setattr(network, "_rank", lambda *a, **k: pytest.fail("matrix was allocated"))
    big = ring(["SPHERICAL"] * 200, [(i, i * i, 0) for i in range(200)], [Z] * 200)
    row = only(big)
    assert row["status"] == "not_evaluated" and row["blocks"][0]["status"] == "size_limit"
    assert not {"rank", "internal_dof", "redundancy"} & row.keys()
    many = [joint(0, 1, "LOCKING", (i, 0, 0), label=i) for i in range(1, 260)]
    assert only(many)["blocks"][0]["status"] == "size_limit"
    with pytest.raises(ValueError, match="More than"):
        network.analyze([chain[0]] * (network.MAX_JOINTS + 1))


def test_motors_and_offset_nodes_withhold_only_the_affected_results():
    motor = joint(0, 1, "ROTATIONAL_MOTOR", SQUARE[0], label="drive")
    row = only(FOUR_BAR + [motor] + [joint(3, 9, "SPHERICAL", (8, 0, 0))])
    states = {b["status"]: b for b in row["blocks"]}
    assert row["status"] == "not_evaluated" and set(states) == {"unsupported_motion", "evaluated"}
    assert states["unsupported_motion"]["motors"] == ["drive"] and "rank" not in states["unsupported_motion"]
    loose = [replace(FOUR_BAR[0], offset=True), *FOUR_BAR[1:]]
    row = only(loose)
    assert row["blocks"][0]["status"] == "offset_nodes" and "internal_dof" not in row


@pytest.mark.parametrize("bad", [
    joint(0, 0, "SPHERICAL", (0, 0, 0)), network.Joint((0, 1), "GEARS", [[0, 0, 0]]),
    network.Joint((0, 1), "SPHERICAL", [[0, 0, float("nan")]] * 2),
    network.Joint((0, 1), "REVOLUTE", [[1, 1, 1]] * 4), network.Joint((0, 1), "REVOLUTE", [[1, 1, 1]] * 2),
])
def test_unusable_joints_fail_closed(bad):
    with pytest.raises(ValueError):
        network.analyze([bad])


def deck(tmp_path, joints, *, extra=(), parts=False):
    """Write a small deck. Each joint owns its nodes, and every body collects its side of them."""
    nodes, members, cards = [], {}, []
    for item in joints:
        ids = []
        for slot, point in enumerate(item.points):
            ids.append(len(nodes) + 1)
            nodes.append(f"{ids[-1]},{','.join(f'{float(v):.10g}' for v in TURN @ point)}")
            members.setdefault(item.bodies[slot % 2], []).append(ids[-1])
        cards += [f"*CONSTRAINED_JOINT_{item.kind}", ",".join(map(str, ids))]
    text = ["*KEYWORD", "*NODE", *nodes]
    for body, ids in sorted(members.items()):
        text += ["*SET_NODE_LIST", str(500 + body)]
        text += [",".join(map(str, ids[k:k + 8])) for k in range(0, len(ids), 8)]
        if parts:
            text += ["*PART", f"body {body}", f"{100 + body},1,7", "*CONSTRAINED_EXTRA_NODES_SET",
                     f"{100 + body},{500 + body}"]
        else:
            text += ["*CONSTRAINED_NODAL_RIGID_BODY", f"{100 + body},0,{500 + body}"]
    if parts:
        text += ["*MAT_RIGID", "7,7.8E-9,210000.,.3", "", "", "*SECTION_SHELL", "1,2", "1.,1.,1.,1."]
    file = tmp_path / "network.k"
    file.write_text("\n".join([*text, *cards, *extra, "*END", ""]), encoding="ascii")
    return file


def test_mcp_path_finds_loop_redundancy_that_the_pair_review_cannot_see(tmp_path):
    source = deck(tmp_path, FOUR_BAR)
    before = source.read_bytes()
    result = asyncio.run(network.run(source))
    row, = result["networks"]
    assert row["bodies"] == [f"cnrb:{100 + i}" for i in range(4)]
    assert (row["internal_dof"], row["coupled_redundancy"], row["immobilized"]) == ([1, 1], 3, False)
    assert len(row["blocks"][0]["redundant_joints"]) == 4 and result["joint_warnings"] == {}
    review = result["pair_review"]
    assert review["check_model_ok"] and review["checked"] == 4
    assert review["passive_groups"] == [] and review["excluded_checked"] == {"single": 4}
    assert source.read_bytes() == before and list(tmp_path.iterdir()) == [source]


def test_rigid_parts_and_merges_define_the_network(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    chain = [replace(j, bodies=(i, i + 1)) for i, j in enumerate(FOUR_BAR)]
    _, result = network.inspect(deck(tmp_path, chain, parts=True))
    row, = result["networks"]
    assert (len(row["bodies"]), row["internal_dof"], row["redundancy"]) == (5, [4, 4], [0, 0])
    # Merging the two end bodies closes the same joints into the four-bar.
    _, result = network.inspect(deck(tmp_path, chain, parts=True, extra=["*CONSTRAINED_RIGID_BODIES", "100,104"]))
    row, = result["networks"]
    assert row["bodies"] == [f"part:{100 + i}" for i in range(4)]
    assert (row["internal_dof"], row["redundancy"]) == ([1, 1], [3, 3])


def test_native_export_precision_does_not_establish_a_locked_slider():
    # The four joint frames as written by both 4.10 and 4.13 on the rotated fixture.
    # Keep their decimal coordinates; rebuilding exact parallel axes hides the ambiguity.
    a = (0., 0., 0.)
    b = (6.666667, 46.66667, 16.66667)
    c = (100., 100., -50.)
    def axis_pair(left, right, pin, tip):
        return network.Joint((left, right), "REVOLUTE", [pin, pin, tip, tip])

    guide = (106.6667, 106.6667, -53.33333)
    normal = (102.357, 102.357, -40.57191)
    mechanism = [
        axis_pair(1, 2, a, (6.666667, -3.333333, 6.666667)),
        axis_pair(2, 3, b, (13.33333, 43.33333, 23.33333)),
        axis_pair(3, 4, c, (106.6667, 96.66666, -43.33333)),
        network.Joint((1, 4), "TRANSLATIONAL", [c, c, guide, guide, normal, normal]),
    ]
    row, = network.analyze(mechanism)["networks"]
    assert row["status"] == "sensitive" and row["rank"] == [17, 18]
    assert row["internal_dof"] == [0, 1] and row["redundancy"] == [2, 3]
    assert row.get("immobilized") is None


def slider_crank(tmp_path, turn, motor=False):
    """Four rigid boxes joined by the production add_joint edit: frame, crank, rod and slider."""
    pytest.importorskip("ansys.dyna.core")
    from ls_prepost_mcp.domain.model.operations import edit_deck

    corners = np.array([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)])
    text = ["*KEYWORD", "*MAT_RIGID", "7,7.8E-9,210000.,.3", "", "", "*SECTION_SOLID", "1,1"]
    for pid in range(1, 5):
        text += ["*PART", f"body {pid}", f"{pid},1,7", "*NODE"]
        text += [f"{10 * pid + k},{x + 10 * pid},{y},{z + 20}" for k, (x, y, z) in enumerate(corners)]
        text += ["*ELEMENT_SOLID", ",".join(map(str, [pid, pid, *range(10 * pid, 10 * pid + 8)]))]
    source = tmp_path / "boxes.k"
    source.write_text("\n".join([*text, "*END", ""]), encoding="ascii")

    def edit(kind, a, b, origin, axis, **options):
        return dict(op="add_joint", kind=kind, a={"part": a}, b={"part": b}, length=10.,
                    origin=(turn @ origin).tolist(), axis=(turn @ axis).tolist(), **options)

    edits = [edit("revolute", 1, 2, (0, 0, 0), Z), edit("revolute", 2, 3, (30, 40, 0), Z),
             edit("revolute", 3, 4, (150, 0, 0), Z), edit("translational", 1, 4, (150, 0, 0), X)]
    if motor:
        edits.append(edit("rotational_motor", 1, 2, (0, 0, 0), Z, motor={"curve": {"points": [[0, 1], [1, 1]]}}))
    edit_deck(str(source), edits, output_dir=str(tmp_path / "joined"))
    return tmp_path / "joined" / "boxes.k"


@pytest.mark.parametrize("turn", [np.eye(3), TURN / 3.])
def test_production_edits_build_a_slider_crank_with_three_repeated_equations(tmp_path, turn):
    _, result = network.inspect(slider_crank(tmp_path, turn))
    row, = result["networks"]
    assert row["bodies"] == [f"part:{i}" for i in range(1, 5)] and result["joint_warnings"] == {}
    assert (row["internal_dof"], row["redundancy"]) == ([1, 1], [3, 3])
    assert row["coupled_redundancy"] == 3 and not row["immobilized"]


def test_production_motor_blocks_the_verdict_for_its_loop(tmp_path):
    _, result = network.inspect(slider_crank(tmp_path, np.eye(3), motor=True))
    row, = result["networks"]
    assert row["status"] == "not_evaluated" and row["blocks"][0]["status"] == "unsupported_motion"
    assert "internal_dof" not in row and len(row["blocks"][0]["motors"]) == 1


@pytest.mark.parametrize("extra,match", [
    (["*CONSTRAINED_JOINT_GEARS", "1,2,3,4,5,6,1.0"], "Unsupported joint types"),
    (["*CONSTRAINED_JOINT_SPHERICAL", "1,900"], "not verified"),
    (["*NODE", "900,0,0,0", "*CONSTRAINED_JOINT_SPHERICAL", "1,900"], "Joint errors"),
    (["*NODE", "900,0,0,0", "*CONSTRAINED_JOINT_CYLINDRICAL", "900,2,0,4"], "does not join two rigid bodies"),
    (["*SET_NODE_LIST", "600", "1,16", "*CONSTRAINED_NODAL_RIGID_BODY", "300,0,600"], "several independent"),
    (["*INCLUDE", "missing.k"], None),
])
def test_unsupported_or_unconfirmed_connections_are_rejected(tmp_path, extra, match):
    with pytest.raises(ValueError, match=match):
        network.inspect(deck(tmp_path, FOUR_BAR, extra=extra))


def beam_deck(tmp_path, keyword, n1, n3, *extra, n2=902):
    pytest.importorskip("ansys.dyna.core")
    row = "".join(f"{v:>8}" for v in (1, 300, n1, n2, n3))
    beam = ["*NODE", "901,0,0,900", "902,0,9,900", "*PART", "beam", "300,1,7", keyword, row, *extra]
    return deck(tmp_path, FOUR_BAR, parts=True, extra=beam)


@pytest.mark.parametrize("n1", [1, 901])
def test_unread_beam_body_cannot_disappear_from_network(tmp_path, monkeypatch, n1):
    thickness = "".join(f"{v:16}" for v in (1., 1., 1., 1., 0.))
    source = beam_deck(tmp_path, "*ELEMENT_BEAM_THICKNESS", n1, 0, thickness)
    monkeypatch.setattr(network, "analyze", lambda *args: pytest.fail("incomplete graph reached rank analysis"))
    with pytest.raises(ValueError, match=r"ELEMENT_BEAM_THICKNESS line \d+: beam ownership not verified"):
        network.inspect(source)


@pytest.mark.parametrize("n1,n2", [
    (0, 0), ("", ""), (0, 902), (901, 0), ("", 902), (901, ""), (901, 901),
    (-1, 902), (901, -2), (999, 902), (901, 999), (901.5, 902), (901, 902.5),
])
def test_invalid_rigid_beam_endpoints_stop_the_network(tmp_path, monkeypatch, n1, n2):
    source = beam_deck(tmp_path, "*ELEMENT_BEAM", n1, 0, n2=n2)
    monkeypatch.setattr(network, "analyze", lambda *args: pytest.fail("rank reached with invalid beam ends"))
    with pytest.raises(ValueError, match="beam ownership not verified"):
        network.inspect(source)


def test_later_invalid_beam_row_cannot_hide_behind_a_good_row(tmp_path):
    source = beam_deck(tmp_path, "*ELEMENT_BEAM", 901, 0, "2,300,901,999,0")
    with pytest.raises(ValueError, match="beam ownership not verified"):
        network.inspect(source)


def test_offset_shell_cannot_hide_a_shared_corner(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    extra = ["*NODE", "901,0,0,900", "902,0,9,900", "903,0,9,0", "*PART", "offset", "300,1,7",
             "*ELEMENT_SHELL_OFFSET", "1,300,1,901,902,903", "0.1"]
    with pytest.raises(ValueError, match="ELEMENT_SHELL_OFFSET.*ownership not verified"):
        network.inspect(deck(tmp_path, FOUR_BAR, parts=True, extra=extra))


def test_rigid_beam_orientation_is_not_proof_of_ownership(tmp_path):
    with pytest.raises(ValueError, match="beam ownership not verified.*orientation node"):
        network.inspect(beam_deck(tmp_path, "*ELEMENT_BEAM", 901, 1))
    with pytest.raises(ValueError, match="several independent"):
        network.inspect(beam_deck(tmp_path, "*ELEMENT_BEAM", 1, 0))
    _, result = network.inspect(beam_deck(tmp_path, "*ELEMENT_BEAM", 901, 0))
    assert result["unconnected_bodies"] == dict(count=1, first=["part:300"])
    assert result["networks"][0]["internal_dof"] == [1, 1]


def test_oversized_files_are_rejected_before_loading(tmp_path, monkeypatch):
    source = deck(tmp_path, FOUR_BAR)
    monkeypatch.setattr(network, "MAX_BYTES", source.stat().st_size - 1)
    monkeypatch.setattr(network.KeywordDeck, "load", lambda *a, **k: pytest.fail("file was loaded"))
    with pytest.raises(ValueError, match="size limit"):
        network.inspect(source)


def test_restraints_outside_the_count_and_no_effect_joints_are_named(tmp_path):
    extra = ["*NODE", "900,0,0,0", "901,0,0,0", "*SET_NODE_LIST", "700", "900,901",
             "*CONSTRAINED_NODAL_RIGID_BODY", "400,0,700", "*CONSTRAINED_JOINT_SPHERICAL", "900,901",
             "*BOUNDARY_SPC_NODE", "1,0,1,1,1,1,1,1"]
    _, result = network.inspect(deck(tmp_path, FOUR_BAR, extra=extra))
    assert result["not_included"] == {"*BOUNDARY_SPC_NODE": 1}
    assert result["unconnected_bodies"] == dict(count=1, first=["cnrb:400"])
    assert len(result["same_body_joints"]) == 1 and result["joint_warnings"] == {"joint_same_body": 1}
    assert result["networks"][0]["internal_dof"] == [1, 1]


@pytest.mark.parametrize("cards,expected", [
    ("\n\n", {}), ("0\n0\n", {}), ("1.,7,7\n\n", {"*MAT_RIGID CMO": 1}), ("-1.,4,7\n\n", {"*MAT_RIGID CMO": 1}),
    # Codes decide, not CMO. The first case is on every rigid material of the public Econoline model.
    ("1.0,0.0,0.0\n\n", {}), ("1.\n\n", {}), ("0,7,7\n\n", {}),
    ("1.,4,0\n\n", {"*MAT_RIGID CMO": 1}), ("1.,0,4\n\n", {"*MAT_RIGID CMO": 1}),
    # For CMO=-1 the first code field is only a coordinate system ID.
    ("-1.,4,0\n\n", {}), ("-1.,0,111\n\n", {"*MAT_RIGID CMO": 1}), ("-1.,4,000111\n\n", {"*MAT_RIGID CMO": 1}),
    ("&fixed,7,7\n\n", None),  # An unresolved parameter leaves the rigid material itself unverified.
])
def test_rigid_material_restraints_are_named(tmp_path, cards, expected):
    pytest.importorskip("ansys.dyna.core")
    source = deck(tmp_path, FOUR_BAR, parts=True)
    text = source.read_text()
    assert text.count("210000.,.3\n\n\n") == 1
    source.write_text(text.replace("210000.,.3\n\n\n", "210000.,.3\n" + cards), encoding="ascii")
    if expected is None:
        with pytest.raises(ValueError, match="not verified"):
            network.inspect(source)
    else:
        assert network.inspect(source)[1]["not_included"] == expected


@pytest.mark.parametrize("card", ["&fixed,7,7", "1.,&fixed,0", "1.,0,&fixed", "-1.,4,&fixed", "1.,abc,0"])
def test_unreadable_restraint_cards_stay_visible(tmp_path, card):
    pytest.importorskip("ansys.dyna.core")
    source = tmp_path / "material.k"
    source.write_text(f"*KEYWORD\n*MAT_RIGID\n7,7.8E-9,210000.,.3\n{card}\n\n*END\n", encoding="ascii")
    deck = network.KeywordDeck.load(source)
    assert network._outside(deck) == {"*MAT_RIGID CMO not read": 1}
