"""Review repeated passive joints between the same pair of rigid bodies in a single keyword file.

This is a read-only check of instantaneous constraints in the reference configuration.
No native program or solver runs. Motor commands, active limits, stiffness, contact,
prescribed motion and constraints through other bodies are outside this local calculation.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows.engineering_request import ROOT, call, require
from examples.workflows.macro_pick import digest
from examples.workflows.mcp_macro_replay import checked_path
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck, geometry, joint_checks
from ls_prepost_mcp.domain.model.access import confined, root_guard

STRICT = 1e-8
LOOSE = 1e-3


def _unit(vector):
    length = np.linalg.norm(vector)
    require(np.isfinite(length) and length > 0, "A joint axis is undefined")
    return vector / length


def _directions(kind, points):
    """Directions of blocked relative translation at the pin and blocked angular velocity."""
    basis = np.eye(3)
    if kind == "SPHERICAL":
        return basis, ()
    if kind == "LOCKING":
        return basis, basis
    axis = _unit(points[2] - points[0])
    # The least parallel coordinate vector gives a stable perpendicular basis.
    e = _unit(np.cross(axis, basis[np.argmin(abs(axis))]))
    plane = (e, np.cross(axis, e))
    if kind == "PLANAR":
        return (axis,), plane
    if kind == "REVOLUTE":
        return basis, plane
    if kind == "CYLINDRICAL":
        return plane, plane
    if kind == "TRANSLATIONAL":
        return plane, basis
    if kind == "UNIVERSAL":
        return basis, (_unit(np.cross(axis, points[3] - points[1])),)
    raise ValueError("Expected a supported passive joint")


def rank_passive_group(group):
    """Compute the row rank in six relative velocity coordinates, one body pair at a time."""
    require(bool(group), "No passive constraints")
    prepared = []
    for kind, coords in group:
        require(kind in joint_checks.RULES, "Unknown joint type")
        required, _, count = joint_checks.RULES[kind]
        require(count is not None, "Motor commands are excluded")
        points = np.asarray(coords, dtype=float)
        require(points.shape == (len(required), 3) and np.isfinite(points).all(), "Invalid joint coordinates")
        linear, angular = _directions(kind, points)
        require(len(linear) + len(angular) == count, "Passive constraint count differs from joint definition")
        prepared.append((points[0], linear, angular))
    # Move the origin to the first joint and scale by the largest lever arm.
    # Otherwise mixing angular and linear columns would make rank depend on length units.
    origin = prepared[0][0]
    span = max(np.linalg.norm(p - origin) for p, _, _ in prepared)
    require(np.isfinite(span), "Invalid lever arm")
    matrix = []
    for p, linear, angular in prepared:
        lever = (p - origin) / (span or 1.0)
        # u dot (v + omega cross lever) = u dot v + (lever cross u) dot omega.
        for u in linear:
            matrix.append(np.concatenate((u, np.cross(lever, u))))
        for u in angular:
            matrix.append(np.concatenate((np.zeros(3), u)))
    singular = np.linalg.svd(matrix, compute_uv=False)
    require(np.isfinite(singular).all(), "Nonfinite singular values")
    rank = int((singular > STRICT).sum())
    loose = int((singular > LOOSE).sum())
    return dict(
        rows=len(matrix),
        rank=rank,
        loose_rank=loose,
        sensitive=rank != loose,
        remaining_local_dof=6 - rank if rank == loose else None,
    )


def _site(record):
    return (record["file"], record["keyword"], record["line"], record.get("jid"))


def project(report, node_ids, xyz):
    """Keep flagged groups separate from matching axes and from failed or ambiguous joints."""
    lookup = geometry._index(node_ids)
    require(xyz.shape == (len(node_ids), 3) and np.isfinite(xyz).all(), "Invalid node geometry")
    flagged = set()
    offset = set()
    for warning in report["warnings"]:
        if warning["kind"] == "joint_overconstrained":
            flagged.add(frozenset(_site(site) for site in warning["joints"]))
        if warning["kind"] == "joint_nodes_not_coincident":
            offset.add(_site(warning))
    groups = defaultdict(list)
    skipped = Counter()
    for row in report["joints"]:
        a, b = row["body_a"], row["body_b"]
        if row["constrained_dof"] is None:
            skipped["motor"] += 1
        elif not all(isinstance(body, tuple) and len(body) == 2 for body in (a, b)):
            skipped["ambiguous_owner"] += 1
        elif a == b:
            skipped["same_body"] += 1
        else:
            groups[tuple(sorted((a, b)))].append(row)
    findings = []
    for bodies, rows in groups.items():
        if len(rows) < 2:
            skipped["single"] += 1
            continue
        keys = frozenset(_site(r) for r in rows)
        require(len(keys) == len(rows), "Duplicate joint record")
        item = dict(
            bodies=bodies,
            lines=[r["line"] for r in rows],
            kinds=[r["kind"] for r in rows],
            warned=keys in flagged,
        )
        if keys & offset:
            findings.append(dict(item, status="offset_nodes"))
            continue
        block = []
        for row in rows:
            required = joint_checks.RULES[row["kind"]][0]
            ids = np.asarray([row["nodes"][f"n{i}"] for i in required], dtype=np.int64)
            require(np.all(ids > 0) and np.all(ids < lookup.size), "Node ID outside the deck")
            indexes = lookup[ids]
            require(np.all(indexes >= 0), "Undefined joint node")
            block.append((row["kind"], xyz[indexes]))
        findings.append(dict(item, status="evaluated", **rank_passive_group(block)))
    return dict(
        passive_groups=findings,
        excluded_checked=dict(skipped),
        joint_errors=dict(Counter(row["kind"] for row in report["errors"])),
        joint_warnings=dict(Counter(row["kind"] for row in report["warnings"])),
        unverified=len(report["unverified"]),
        not_checked=len(report["not_checked"]),
        tolerances=dict(strict=STRICT, loose=LOOSE),
    )


def inspect(model):
    with confined(root_guard((model.parent,))):
        deck = KeywordDeck.load(model, max_references=0)
        require(len(deck.files) == 1 and not deck.includes, "Only single-file vehicle or mechanism decks")
        report = joint_checks.check_joints(deck)
        require(report["joints"] or report["errors"] or report["unverified"] or report["not_checked"],
                "No joint requests")
        result = project(report, *geometry.nodes(deck))
    return deck.main.original_sha256, report, result


def compare(raw, report):
    """The host summary may be capped at 50 records. Verify its exact prefix and every error group."""
    job = JobResult.model_validate(raw)
    require(job.operation == "check_model" and job.backend == "keyword-engine"
            and job.status == "succeeded" and not job.error, "MCP model check did not complete")
    data = job.data
    require(data["read_only"] and data["mesh_checked"] is False, "Unexpected model-check scope")
    checked = report["joints"]
    combined = data["joints"]
    expected = json.loads(json.dumps(checked[:50], allow_nan=False))
    require(combined["checked"] == len(checked) and combined["summary"] == expected
            and combined["not_checked"] == report["not_checked"][:20], "Joint identity differs from MCP")
    errors = report["errors"]
    require(data["ok"] is (not data["errors"]), "Contradictory MCP error indicator")
    expected_warnings = Counter(
        f"{w.get('keyword', 'joints')} ({w.get('file', '')}:{w.get('line', '')}): {w['message']}"
        for w in report["warnings"][:50]
    )
    require(not (expected_warnings - Counter(data["warnings"])), "Missing MCP joint diagnostic")
    categories = {item["kind"] for item in data["errors"] if item["kind"].startswith(("joint_", "universal_"))}
    require(categories == {e["kind"] for e in errors}, "Joint error categories differ from MCP")
    for kind in {e["kind"] for e in errors}:
        rows = [e for e in errors if e["kind"] == kind]
        matches = [e for e in data["errors"] if e["kind"] == kind]
        require(len(matches) == 1 and matches[0]["count"] == len(rows)
                and matches[0]["sample"] == json.loads(json.dumps(rows[:20], allow_nan=False)),
                "Joint diagnostics differ from MCP")
    return dict(
        check_model_ok=data["ok"],
        check_model_complete=data["complete"],
        model_errors={e["kind"]: e.get("count", 1) for e in data["errors"]},
        checked=len(checked),
        summary_count=len(expected),
        local_only_count=len(checked) - len(expected),
        warnings_in_full_joint_report=len(report["warnings"]),
        warnings_compared_to_mcp=sum(expected_warnings.values()),
    )


async def run(path, profile="compact"):
    require(profile in ("full", "compact"), "Unknown profile")
    allowed = tuple(Path(p) for p in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    guard = root_guard(allowed or (Path(path).absolute().parent,))
    guard(Path(path).absolute())
    model = checked_path(path)
    with confined(guard):
        source_hash, report, result = inspect(model)
    require(digest(model) == source_hash, "Keyword file changed during analysis")
    env = {key: value for key, value in os.environ.items() if not key.startswith("LSPP_")}
    with TemporaryDirectory(prefix="joint-review-") as tmp:
        env.update(LSPP_WORKSPACE=str(Path(tmp) / "work"), LSPP_TOOL_PROFILE=profile,
                   LSPP_ALLOWED_ROOTS=str(model.parent), PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
        host = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                     cwd=tmp, env=env)
        async with stdio_client(host) as streams, ClientSession(*streams) as session:
            await session.initialize()
            raw = await call(session, profile, "check_model", model=str(model), include_mesh=False)
    require(digest(model) == source_hash, "Keyword file changed during model check")
    return dict(source_sha256=source_hash, profile=profile, **result, **compare(raw, report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", dest="path", type=Path, required=True)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    print(json.dumps(asyncio.run(run(**vars(parser.parse_args()))), indent=2, allow_nan=False))
