"""Find redundant passive joints across connected networks of three or more rigid bodies.

This extends joint_constraint_rank.py from one body pair to whole mechanisms in a single keyword
file. It is a read-only, first-order count in the reference configuration. No native program or
solver runs, and the result is not a prediction of solver behaviour.

Bodies are graph vertices and joints are edges. A network is split at the bodies that alone connect
its parts. Relative motions of the resulting blocks are independent, so their ranks add up, and each
block can use its own length scale. Every block removes exactly one common rigid motion.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from examples.workflows import joint_constraint_rank as pairwise
from examples.workflows.engineering_request import require
from examples.workflows.mcp_macro_replay import checked_path
from ls_prepost_mcp.domain.model import KeywordDeck, geometry, joint_checks
from ls_prepost_mcp.domain.model._identity import exact_integer
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.layouts import RowMap

STRICT, LOOSE = pairwise.STRICT, pairwise.LOOSE
MAX_BYTES = 512 * 1024**2
MAX_JOINTS = 5000
MAX_BLOCK_BODIES = 120
MAX_BLOCK_ROWS = 1500
# Rounding of stored coordinates, in units of the last place of the largest coordinate.
COINCIDENT_ULP, RESOLVED_ULP = 8, 1e4
# Squared participation in a dependent combination. Rounding stays near 1e-14.
INVOLVED = 1e-9
OWNERSHIP = ("*CONSTRAINED_NODAL_RIGID_BODY", "*CONSTRAINED_EXTRA_NODES", "*CONSTRAINED_RIGID_BODIES")
OUTSIDE = ("*CONSTRAINED_", "*BOUNDARY_SPC", "*BOUNDARY_PRESCRIBED", "*CONTACT", "*DEFORMABLE_TO_RIGID",
           "*RIGID_DEFORMABLE")


@dataclass(frozen=True)
class Joint:
    """One joint between two distinct, confirmed rigid bodies. Points follow RULES node order."""

    bodies: tuple
    kind: str
    points: object
    label: object = None
    offset: bool = False


def _blocks(pairs):
    """Biconnected blocks of a simple graph, grouped by connected component, without recursion."""
    near = defaultdict(list)
    for a, b in sorted(pairs):
        near[a].append(b)
        near[b].append(a)
    depth, low, components = {}, {}, []
    for root in sorted(near):
        if root in depth:
            continue
        depth[root] = low[root] = 0
        found, edges, stack = [], [], [(root, None, iter(near[root]))]
        while stack:
            node, parent, others = stack[-1]
            for other in others:
                if other == parent:
                    continue
                if other not in depth:
                    depth[other] = low[other] = depth[node] + 1
                    edges.append((node, other))
                    stack.append((other, node, iter(near[other])))
                    break
                if depth[other] < depth[node]:
                    edges.append((node, other))
                    low[node] = min(low[node], depth[other])
            else:
                stack.pop()
                if parent is None:
                    continue
                low[parent] = min(low[parent], low[node])
                if low[node] >= depth[parent]:
                    cut = edges.index((parent, node))
                    found.append([tuple(sorted(edge)) for edge in edges[cut:]])
                    del edges[cut:]
        components.append(found)
    return components


def _count(joint):
    return joint_checks.RULES[joint.kind][2]


def _prepare(joint):
    """Validate one joint through the pair workflow and return its pin and blocked directions."""
    alone = pairwise.rank_passive_group([(joint.kind, joint.points)])
    require(alone["rank"] == alone["loose_rank"] == _count(joint), "A joint has dependent rows of its own")
    points = np.asarray(joint.points, dtype=float)
    linear, angular = pairwise._directions(joint.kind, points)
    axes = [np.linalg.norm(points[2] - points[0])] if len(points) > 2 else []
    if joint.kind == "UNIVERSAL":
        axes.append(np.linalg.norm(points[3] - points[1]))
    return points, linear, angular, axes


def _values(joints, prepared, levers, vectors=False):
    """SVD in relative velocities only. Differences of an orthonormal basis drop the common motion."""
    bodies = sorted({body for joint in joints for body in joint.bodies})
    n = len(bodies)
    # Rows are bodies. Columns are orthonormal and each sums to zero over the bodies.
    basis = np.zeros((n, n - 1))
    for k in range(1, n):
        basis[:k, k - 1] = 1 / np.sqrt(k * (k + 1))
        basis[k, k - 1] = -k / np.sqrt(k * (k + 1))
    row = dict(zip(bodies, basis))
    matrix = []
    for joint, (_, linear, angular, _), lever in zip(joints, prepared, levers):
        local = [np.concatenate((u, np.cross(lever, u))) for u in linear]
        local += [np.concatenate((np.zeros(3), u)) for u in angular]
        # Dividing by sqrt(2) makes a two-body block match rank_passive_group.
        relative = (row[joint.bodies[0]] - row[joint.bodies[1]]) / np.sqrt(2)
        matrix.append(np.kron(relative, np.asarray(local)))
    matrix = np.concatenate(matrix)
    if vectors:
        u, singular, _ = np.linalg.svd(matrix, full_matrices=False)
    else:
        u, singular = None, np.linalg.svd(matrix, compute_uv=False)
    require(np.isfinite(singular).all(), "Nonfinite singular values")
    return u, singular


def _rank(joints, involved=False):
    """Strict and loose rank of one block, in one frame with one origin and one length scale."""
    prepared = [_prepare(joint) for joint in joints]
    pins = np.asarray([points[0] for points, *_ in prepared])
    noise = np.spacing(max(abs(points).max() for points, *_ in prepared))
    axes = [length for *_, lengths in prepared for length in lengths]
    require(not axes or min(axes) > RESOLVED_ULP * noise, "Coordinates are too coarse for a joint axis")
    # The box centre does not depend on joint order.
    centre = pins.min(axis=0) + (pins.max(axis=0) - pins.min(axis=0)) / 2
    levers = pins - centre
    span = np.linalg.norm(levers, axis=1).max()
    require(np.isfinite(span), "Invalid lever arm")
    together = np.zeros_like(levers)
    levers = together if span <= COINCIDENT_ULP * noise else levers / span
    u, singular = _values(joints, prepared, levers, vectors=involved)
    rank, loose = int((singular > STRICT).sum()), int((singular > LOOSE).sum())
    # Pins closer than the coincidence tolerance of the joint check may be meant as one point.
    if levers is not together and span < max([RESOLVED_ULP * noise] + [joint_checks.WARN * a for a in axes]):
        _, merged = _values(joints, prepared, together)
        loose = min(loose, int((merged > LOOSE).sum()))
    members = None
    if involved and rank == loose:
        members, start = [], 0
        share = 1 - (u[:, :rank]**2).sum(axis=1)
        for joint in joints:
            stop = start + _count(joint)
            if share[start:stop].sum() > INVOLVED:
                members.append(joint.label)
            start = stop
    return rank, loose, singular, members


def _name(body):
    return f"{body[0]}:{body[1]}" if isinstance(body, tuple) else str(body)


def _block(edges, by_pair):
    joints = [joint for edge in edges for joint in by_pair[edge]]
    bodies = sorted({body for edge in edges for body in edge})
    item = dict(bodies=[_name(body) for body in bodies], joints=[joint.label for joint in joints],
                kinds=dict(sorted(Counter(joint.kind for joint in joints).items())),
                loop=len(bodies) > 2)
    motors = [joint.label for joint in joints if _count(joint) is None]
    if motors:
        return dict(item, status="unsupported_motion", motors=motors)
    if any(joint.offset for joint in joints):
        return dict(item, status="offset_nodes", offset=[joint.label for joint in joints if joint.offset])
    rows, space = sum(map(_count, joints)), 6 * (len(bodies) - 1)
    item.update(equations=rows, relative_dof=space)
    if len(bodies) > MAX_BLOCK_BODIES or rows > MAX_BLOCK_ROWS:
        return dict(item, status="size_limit")
    rank, loose, singular, members = _rank(joints, involved=True)
    item.update(rank=[loose, rank], internal_dof=[space - rank, space - loose],
                redundancy=[rows - rank, rows - loose])
    kept, dropped = singular[singular > LOOSE], singular[singular <= LOOSE]
    item["singular_values"] = dict(smallest_kept=float(kept.min()) if kept.size else None,
                                   largest_dropped=float(dropped.max()) if dropped.size else None)
    if rank != loose:
        return dict(item, status="sensitive")
    # The pair workflow already sees dependence inside one pair. The remainder needs the loop.
    local = [_rank(by_pair[edge]) for edge in edges if len(by_pair[edge]) > 1] if len(edges) > 1 else []
    coupled = 0 if len(edges) == 1 else None
    if len(edges) > 1 and all(a == b for a, b, *_ in local):
        inside = sum(sum(map(_count, by_pair[edge])) for edge in edges if len(by_pair[edge]) > 1)
        coupled = rows - rank - (inside - sum(a for a, *_ in local))
    return dict(item, status="evaluated", redundant=rows > rank, immobilized=space == rank,
                coupled_redundancy=coupled, redundant_joints=members)


def analyze(joints, bodies=()):
    """Evaluate every connected network. ``bodies`` may add rigid bodies that no joint reaches."""
    joints = list(joints)
    require(len(joints) <= MAX_JOINTS, f"More than {MAX_JOINTS} joints")
    by_pair = defaultdict(list)
    for joint in joints:
        require(joint.kind in joint_checks.RULES, "Unknown joint type")
        a, b = joint.bodies
        require(a != b, "A joint needs two distinct rigid bodies")
        by_pair[tuple(sorted((a, b)))].append(joint)
    for rows in by_pair.values():
        rows.sort(key=lambda joint: (str(joint.label), joint.kind, np.asarray(joint.points).tolist()))
    networks = []
    for blocks in _blocks(by_pair):
        parts = [_block(sorted(edges), by_pair) for edges in sorted(map(sorted, blocks))]
        names = {body for edges in blocks for edge in edges for body in edge}
        network = dict(bodies=[_name(body) for body in sorted(names)], joints=sum(len(p["joints"]) for p in parts),
                       common_rigid_dof=6, blocks=parts)
        states = {part["status"] for part in parts}
        if states <= {"evaluated", "sensitive"}:
            for key in ("equations", "relative_dof"):
                network[key] = sum(part[key] for part in parts)
            for key in ("rank", "internal_dof", "redundancy"):
                network[key] = [sum(part[key][i] for part in parts) for i in (0, 1)]
        if states == {"evaluated"}:
            coupled = [part["coupled_redundancy"] for part in parts]
            network.update(status="evaluated", redundant=network["redundancy"][0] > 0,
                           immobilized=network["internal_dof"][0] == 0,
                           coupled_redundancy=None if None in coupled else sum(coupled))
        else:
            network["status"] = "sensitive" if states <= {"evaluated", "sensitive"} else "not_evaluated"
        networks.append(network)
    linked = {body for pair in by_pair for body in pair}
    return dict(networks=networks, unconnected_bodies=[_name(body) for body in sorted(set(bodies) - linked)])


def _reject(items, reason):
    if items:
        first = items[0]
        place = f"{first.get('keyword', '')} line {first.get('line', '?')}: " if first.get("line") else ""
        detail = first.get("message") or first.get("reason") or first.get("kind")
        raise ValueError(f"{reason} ({len(items)}). First: {place}{detail}")


def network_joints(report, owners, node_ids, xyz):
    """Turn a complete joint report into edges. Anything that hides a connection stops the review."""
    _reject(report["errors"], "Joint errors leave the network undefined")
    _reject(report["unverified"], "Rigid-body ownership or joints were not verified")
    _reject(report["not_checked"], "Unsupported joint types couple the network")
    lookup = geometry._index(node_ids)
    require(xyz.shape == (len(node_ids), 3) and np.isfinite(xyz).all(), "Invalid node geometry")
    offset = {pairwise._site(w) for w in report["warnings"] if w["kind"] == "joint_nodes_not_coincident"}
    joints, same = [], []
    for row in report["joints"]:
        pair = row["body_a"], row["body_b"]
        site = pairwise._site(row)
        where = f"{row['keyword']} line {row['line']}"
        require(row["kind"] != "CYLINDRICAL" or "n3" in row["nodes"],
                f"{where}: a point on a cylindrical axis does not join two rigid bodies")
        require(all(isinstance(body, tuple) and len(body) == 2 for body in pair), f"{where}: ambiguous owner")
        label = dict(line=row["line"], jid=row.get("jid"))
        if pair[0] == pair[1]:
            same.append(label)
            continue
        ids = np.asarray([row["nodes"][f"n{i}"] for i in joint_checks.RULES[row["kind"]][0]], dtype=np.int64)
        require(np.all(ids > 0) and np.all(ids < lookup.size), f"{where}: node ID outside the deck")
        indexes = lookup[ids]
        require(np.all(indexes >= 0), f"{where}: undefined joint node")
        joints.append(Joint(pair, row["kind"], xyz[indexes], label, site in offset))
    linked = {body for joint in joints for body in joint.bodies}
    # A node on two independent bodies connects them without any joint card.
    shared = sorted(node for node, found in owners.items() if len(found) > 1 and found & linked)
    require(not shared, f"Nodes belong to several independent rigid bodies: {shared[:10]}")
    return joints, same


def _restrained(deck, block):
    """Whether a rigid material holds its centre of mass. CMO alone restrains nothing."""
    def value(key):
        return deck.get(block, key).value or 0

    cmo = value("cmo")
    # CON1 and CON2 are codes for CMO=1. For CMO=-1, CON1 is a coordinate system ID and CON2 the code.
    codes = {1: ("con1", "con2"), -1: ("con2",)}.get(cmo)
    return bool(cmo) and (codes is None or any(value(key) for key in codes))


def _outside(deck):
    """Name common restraints this count leaves out. The list is a reminder, not an inventory."""
    found = Counter()
    for block in deck.iter_blocks():
        name = block.name
        if name.startswith(OUTSIDE) and not name.startswith(OWNERSHIP) and joint_checks.joint_kind(name) is None:
            found[name] += 1
        if name.startswith(("*MAT_RIGID", "*MAT_020")):
            try:
                restrained = _restrained(deck, block)
            except (ValueError, KeyError):
                # The engine has no CMO field when the second card is blank or absent.
                cards = sum(bool(line.strip()) for _, line in block.data()) - ("_TITLE" in name)
                found[f"{name} CMO not read"] += cards > 1
            else:
                found[f"{name} CMO"] += restrained
    return {name: count for name, count in sorted(found.items()) if count}


def _check_element_ownership(deck, rigid_parts, node_ids):
    """Check for skipped part cards and incomplete rigid beams before using the owner map."""
    defined = None
    for block in deck.iter_blocks():
        if not block.name.startswith("*ELEMENT_"):
            continue
        if not block.name.startswith("*ELEMENT_BEAM"):
            if rigid_parts:
                layout = deck.layout(block)
                if not isinstance(layout.rows, RowMap) and any(f.name == "pid" for f in layout.fields):
                    raise ValueError(f"{block.name} line {block.line_number}: element ownership not verified "
                                     "(part card missing from the shared element table)")
            continue
        where = f"{block.name} line {block.line_number}: beam ownership not verified"
        try:
            rows = deck.layout(block).rows
            if not isinstance(rows, RowMap) or not rows or any(
                    rows.locate(key) is None for key in ("pid", "n1", "n2")):
                raise ValueError("no complete beam endpoint table")
            # The current shared reader counts a positive N3 as a rigid member.
            # Do not accept or reject a mechanism on the strength of that assignment.
            for eid in rows:
                pid = exact_integer(deck.get(block, "pid", row=eid).value, "Beam PID")
                if pid not in rigid_parts:
                    continue
                if defined is None:
                    defined = set(node_ids)
                ends = []
                for key in ("n1", "n2"):
                    field = deck.get(block, key, row=eid)
                    if field.error or not field.raw.strip():
                        raise ValueError(f"rigid beam {eid} missing {key}")
                    node = exact_integer(field.value, key)
                    if node <= 0 or node not in defined or node in ends:
                        raise ValueError(f"rigid beam {eid} has invalid {key}={node}")
                    ends.append(node)
                if rows.locate("n3") is not None:
                    direction = deck.get(block, "n3", row=eid)
                    if direction.error or direction.value:
                        raise ValueError(f"rigid beam {eid} has an orientation node")
        except (KeyError, ValueError) as exc:
            raise ValueError(f"{where} ({exc})") from exc


def inspect(model):
    """Offline path: shared keyword engine and ownership checks, one file, no includes."""
    model = Path(model)
    require(model.stat().st_size <= MAX_BYTES, "Keyword file exceeds the size limit")
    with confined(root_guard((model.parent,))):
        deck = KeywordDeck.load(model, max_references=0)
        require(len(deck.files) == 1 and not deck.includes, "Only single-file mechanism decks")
        found = joint_checks.rigid_bodies(deck, read_only=True)
        node_ids, xyz = geometry.nodes(deck)
        _check_element_ownership(deck, found.rigid_parts, node_ids)
        report = joint_checks.check_joints(deck)
        require(report["joints"] or report["errors"] or report["unverified"] or report["not_checked"],
                "No joint requests")
        joints, same = network_joints(report, found.owner, node_ids, xyz)
        bodies = set().union(*found.owner.values())
        result = analyze(joints, bodies)
        outside = _outside(deck)
    free = result["unconnected_bodies"]
    result["unconnected_bodies"] = dict(count=len(free), first=free[:20])
    return deck.main.original_sha256, dict(
        result, same_body_joints=same, not_included=outside,
        joint_warnings=dict(Counter(row["kind"] for row in report["warnings"])),
        tolerances=dict(strict=STRICT, loose=LOOSE), scope="instantaneous reference configuration",
    )


async def run(path, profile="compact"):
    """Add the pair workflow and its MCP comparison to the network result for the same bytes."""
    allowed = tuple(Path(p) for p in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    root_guard(allowed or (Path(path).absolute().parent,))(Path(path).absolute())
    model = checked_path(path)
    source_hash, network = inspect(model)
    checked = await pairwise.run(model, profile)
    require(checked["source_sha256"] == source_hash, "Keyword file changed during analysis")
    return dict(source_sha256=source_hash, profile=profile, **network, pair_review={
        key: checked[key] for key in ("check_model_ok", "check_model_complete", "model_errors", "checked",
                                      "summary_count", "passive_groups", "excluded_checked")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", dest="path", type=Path, required=True)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    print(json.dumps(asyncio.run(run(**vars(parser.parse_args()))), indent=2, allow_nan=False))
