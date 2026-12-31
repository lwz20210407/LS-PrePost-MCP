"""Compare a local solid contact surface before and after explicit translations, without a solver."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
from pathlib import Path

import numpy as np

from examples.workflows.engineering_request import call, require
from examples.workflows.include_impact import _local, _sha, _tree, _write
from examples.workflows.installation_audit import connect_inventory
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard

RECIPES = ("automatic_surface_to_surface", "eroding_surface_to_surface")
SCOPE = (
    "Local keyword geometry estimates only. Each translation starts from the same reference copy. "
    "The extra contact is diagnostic and can overlap existing contacts. Do not solve these copies."
)


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def positive(value):
    return type(value) is int and value > 0


def validate(slave, master, box, moves, recipe, friction, tolerance):
    require(positive(slave) and positive(master) and slave != master, "Use distinct positive Part IDs")
    require(
        recipe in RECIPES and all(finite(n) and n >= 0 for n in (friction, tolerance)),
        "Provide a supported recipe, nonnegative friction and tolerance",
    )
    require(
        len(box) == 6 and all(map(finite, box)) and all(a < b for a, b in zip(box[:3], box[3:], strict=True)),
        "Use an ordered 3D centroid box",
    )
    require(
        0 < len(moves) <= 10 and all(len(m) == 3 and all(map(finite, m)) and any(m) for m in moves),
        "Supply one to ten nonzero translations",
    )


def reference(deck, slave, master, box):
    """Mover and target must be independent. Never move a shared interface by accident."""
    require(
        not deck.includes
        and not deck.warnings
        and all(b.name in {"*ELEMENT_SOLID", "*ELEMENT_SHELL"} for b in deck.blocks("*ELEMENT_*")),
        "Requires an ordinary single-file shell/solid model",
    )
    ids, xyz = geometry.nodes(deck)
    require(
        0 < len(ids) <= 100_000 and np.isfinite(xyz).all() and len(np.unique(ids)) == len(ids),
        "Expected unique, finite geometry of up to 100000 nodes",
    )
    _, solid, conn = geometry.elements(deck, "*ELEMENT_SOLID", 8)
    _, shell, surf = geometry.elements(deck, "*ELEMENT_SHELL", 4)
    moving = np.unique(conn[solid == slave])
    require(
        len(moving)
        and slave not in shell
        and not np.intersect1d(moving, conn[solid != slave]).size
        and not np.intersect1d(moving, surf).size
        and np.isin(moving, ids).all(),
        "Expected a distinct solid mover without shared nodes",
    )
    faces = geometry.exterior_segments(deck, parts=[slave], box=box)
    require(0 < len(faces) <= 5000, "Select 1 to 5000 solid exterior faces by centroid")
    require((master in solid) != (master in shell), "Expected a solid or shell target")
    if master in solid:
        target = geometry.exterior_segments(deck, parts=[master])
    else:
        target = surf[shell == master].copy()
        target[target[:, 3] == 0, 3] = target[target[:, 3] == 0, 2]
        ((part, row),) = deck.find("*PART", pid=master)
        ((section, _),) = deck.find("*SECTION_SHELL", secid=deck.get(part, "secid", row=row).value)
        t = deck.get(section, "t1").value
        require(
            finite(t)
            and t > 0
            and all(deck.get(section, k).value in (t, None, 0) for k in ("t2", "t3", "t4")),
            "Expected uniform positive shell T1",
        )
    require(len(target) and np.isin(target, ids).all(), "Missing target nodes")
    for pid in [slave, master] if master in solid else [slave]:
        ((part, row),) = deck.find("*PART", pid=pid)
        require(
            len(deck.find("*SECTION_SOLID", secid=deck.get(part, "secid", row=row).value)) == 1,
            "Solid Part has no unique solid section",
        )
    return dict(
        ids=ids,
        xyz=xyz,
        mask=np.isin(ids, moving),
        faces=faces.tolist(),
        nodes=set(int(i) for i in np.unique(faces)),
        target=set(map(tuple, target.tolist())),
    )


def edited(result, work, model, edits):
    """Match the on-disk job and verified single output to this exact invocation."""
    job = result.job_id
    require(
        job and re.fullmatch("[0-9a-f]{32}", job) and not result.warnings, "Missing edit identity or warnings"
    )
    root = work / "jobs" / job
    log = root / "job.json"
    path = root / "deck" / model.name
    require(path.resolve(strict=True) == path and log.resolve(strict=True) == log, "Redirected job")
    record = json.loads(log.read_bytes())
    (artifact,) = result.artifacts
    require(
        record["parameters"] == {"model": str(model), "edits": edits}
        and record["action"] == result.operation
        and record["job_id"] == job
        and record["status"] == "succeeded"
        and record["result"] == result.model_dump(mode="json")
        and result.data["main"] == artifact.path == str(path)
        and artifact.kind == "keyword"
        and artifact.verification == "verified"
        and artifact.sha256 == _sha(path)
        and artifact.size_bytes == path.stat().st_size
        and {c.name: c.status for c in result.checks}
        == dict(edits_applied="passed", no_new_dangling_references="passed", saved_deck_reloads="passed"),
        "Inconsistent edit job or unverified deck",
    )
    return path, dict(job_id=job, sha256=artifact.sha256, receipt_sha256=_sha(log))


def read_copy(original, path, ref, delta, site, master, friction):
    """Confirm the generated contact, connectivity, all node coordinates and unchanged pre-existing cards."""
    deck = KeywordDeck.load(path)
    require(not deck.includes and not deck.warnings, "Unexpected derived model")
    (block,) = [
        b for b in deck.blocks("*CONTACT_*") if b.name == site["keyword"] and b.line_number == site["line"]
    ]
    (segment,) = [b for b in deck.blocks("*SET_SEGMENT*") if deck.get(b, "sid").value == site["sid"]]
    require(
        [deck.get(block, k).value for k in ("surfa", "surfb", "surfatyp", "surfbtyp", "fs")]
        == [site["sid"], master, 0, 3, friction],
        "Unexpected side, type or friction",
    )
    require(
        [[deck.get(segment, f"n{i}", row=j).value for i in range(1, 5)] for j in deck.layout(segment).rows]
        == ref["faces"],
        "Segment membership changed",
    )
    require(
        [b.text() for b in original.iter_blocks() if b.name != "*NODE"]
        == [
            b.text() for b in deck.iter_blocks() if b is not segment and b is not block and b.name != "*NODE"
        ],
        "Unexpected edit to existing cards",
    )
    ids, xyz = geometry.nodes(deck)
    expected = ref["xyz"].copy()
    expected[ref["mask"]] += delta
    require(
        np.array_equal(ids, ref["ids"])
        and np.array_equal(xyz[~ref["mask"]], expected[~ref["mask"]])
        and np.allclose(xyz, expected, rtol=0, atol=1e-9),
        "Wrong translation or changed target",
    )
    return float(np.abs(xyz - expected).max())


def coverage(result, tolerance):
    data = result.data
    g = data["contact_geometry"]
    c = g["coverage"]
    checks = {q.name: q.status for q in result.checks}
    refs = data["references"]
    require(
        not any(
            refs[k]
            for k in ("dangling", "duplicates", "unchecked_blocks", "unverified_dangling", "unverified_kinds")
        ),
        "Unresolved model references",
    )
    require(
        data["read_only"] is True
        and data["mesh_checked"] is True
        and not data["errors"]
        and not data["unchecked"]
        and checks["all_blocks_read"] == checks["objective_defects"] == "passed"
        and checks["contact_geometry_coverage"] == c["status"]
        and g["native_verified"] is False
        and g["method"] == "keyword_triangle_gap"
        and g["tolerance"] == tolerance
        and g["units"] == "model_coordinates"
        and len(g["evaluated"]) == c["evaluated_contacts"]
        and len(g["not_checked"]) == c["not_checked_contacts"]
        and c["total_contacts"] == len(g["evaluated"]) + len(g["not_checked"])
        and c["status"]
        == ("missing" if g["not_checked"] else "passed" if g["evaluated"] else "not_applicable")
        and c["candidate_nodes_reported"] == len(g["candidates"])
        and c["candidate_nodes_found"]
        == sum(r["penetrating"] for r in g["evaluated"])
        + sum(r.get("partial_penetrating", 0) for r in g["not_checked"])
        and c["complete"] is (not g["not_checked"])
        and data["complete"] is c["complete"],
        "Unresolved model checks or inconsistent contact coverage",
    )
    return dict(
        status=c["status"],
        complete=c["complete"],
        total=c["total_contacts"],
        evaluated=c["evaluated_contacts"],
        candidate_count=c["candidate_nodes_found"] if c["complete"] else None,
        candidates_observed=c["candidate_nodes_found"],
        missing=[{k: r[k] for k in ("line", "keyword", "reason")} for r in g["not_checked"]],
    )


def local(g, path, site, master, ref):
    """Distinguish missing/truncated contact data from evaluated zero for this one segment set."""
    rows = [r for r in g["evaluated"] if r["keyword"] == site["keyword"] and r["line"] == site["line"]]
    require(len(rows) == 1, "Requested local surface not fully evaluated")
    row = rows[0]
    n = len(ref["nodes"])
    hits = row["nodes"]
    observed = [
        {k: r[k] for k in ("node", "depth", "master_face")}
        for r in g["candidates"]
        if r["file"] == str(path) and r["line"] == site["line"] and r["keyword"] == site["keyword"]
    ]
    require(observed == hits, "Contact candidates differ from the requested site")
    require(
        row["checked"] is True
        and row["file"] == str(path)
        and row["slave"] == dict(segment_set=site["sid"])
        and row["master"] == dict(parts=[master])
        and positive(row["master_faces"])
        and row["master_faces"] == len(ref["target"])
        and positive(row["slave_nodes"])
        and row["slave_nodes"] == n
        and row["coverage"] == dict(slave_nodes=n, nearest_feature_evaluated=n, unsearched_slave_nodes=0)
        and type(row["penetrating"]) is int
        and row["penetrating"] == len(hits) == len({r["node"] for r in hits})
        and finite(row["max_depth"])
        and row["max_depth"] == max((r["depth"] for r in hits), default=0),
        "Wrong scope or truncated local candidates",
    )
    for r in hits:
        require(
            positive(r["node"])
            and r["node"] in ref["nodes"]
            and all(map(positive, r["master_face"]))
            and tuple(r["master_face"]) in ref["target"]
            and finite(r["depth"])
            and r["depth"] > g["tolerance"],
            "Invalid local candidate",
        )
    return dict(candidates=hits, max_depth=row["max_depth"], slave_nodes=n, master_faces=row["master_faces"])


async def run(
    model, output, *, slave, master, box, moves, recipe, friction, tolerance=0.0, profile="compact"
):
    validate(slave, master, box, moves, recipe, friction, tolerance)
    roots = tuple(Path(r) for r in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if r)
    if roots:
        root_guard(roots)(Path(model))
    model, output = _local(model), _local(output)
    require(
        profile in ("full", "compact") and model.is_file(), "Expected a local file and supported MCP profile"
    )
    _, files, edges = _tree(model.parent, model)
    require(
        len(files) == 1 and not edges and model.stat().st_size <= 32 * 1024 * 1024,
        "Expected one keyword file up to 32 MiB without includes",
    )
    before = files[model.name]
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    with confined(root_guard((model.parent,))):
        original = KeywordDeck.load(model)
        ref = reference(original, slave, master, box)

    async with connect_inventory(work, profile, output, model) as session:

        async def invoke(operation, path, **params):
            digest = _sha(path)
            payload = await call(session, profile, operation, model=str(path), **params)
            result = JobResult.model_validate(payload)
            require(
                result.operation == operation
                and result.status == "succeeded"
                and result.backend == "keyword-engine"
                and not result.error
                and _sha(path) == digest,
                "Failed operation or changed model",
            )
            return result

        async def check(path):
            result = await invoke("check_model", path, contact_geometry={"tolerance": tolerance})
            return coverage(result, tolerance), result.data["contact_geometry"]

        source, g = await check(model)
        edit = dict(
            op="add_contact",
            recipe=recipe,
            a=dict(exterior=dict(parts=[slave], box=box)),
            b=dict(part=master),
            params=dict(fs=friction),
        )
        created = await invoke("create_entities", model, entities=[edit])
        base, identity = edited(created, work, model, [edit])
        (summary,) = created.data["summaries"]
        (target,) = summary["created_sets"]
        sid = target["id"]
        require(
            positive(sid)
            and target == dict(side="A", kind="segment_set", id=sid)
            and summary["sides"] == dict(a=[sid, 0], b=[master, 3])
            and summary["keyword"] == "*CONTACT_" + recipe.upper(),
            "Wrong created contact",
        )
        site = dict(keyword=summary["keyword"], line=summary["line"], sid=sid)
        digests = {model: before, base: identity["sha256"]}
        frames = []
        for offset in [[0.0, 0.0, 0.0], *moves]:
            path, job = base, identity
            if any(offset):
                move = dict(op="transform_nodes", select=dict(parts=[slave]), translate=offset)
                moved = await invoke("mesh_ops", base, operations=[move])
                path, job = edited(moved, work, base, [move])
                require(path not in digests, "Reused edit path")
                digests[path] = job["sha256"]
            with confined(root_guard((work,))):
                err = read_copy(original, path, ref, offset, site, master, friction)
            whole, geo = await check(path)
            require(whole["total"] == source["total"] + 1, "Missing existing or new contact")
            frames.append(
                dict(
                    translation=list(offset),
                    job=job,
                    max_coordinate_error=err,
                    whole_copy=whole,
                    local=local(geo, path, site, master, ref),
                )
            )

    require(all(_sha(p) == digest for p, digest in digests.items()), "Input or diagnostic copy changed")
    report = dict(
        profile=profile,
        source_sha256=before,
        source_contacts=source,
        scope=SCOPE,
        units=g["units"],
        assumptions=g["assumptions"],
        native_verified=False,
        recipe=recipe,
        friction=friction,
        tolerance=tolerance,
        slave=slave,
        master=master,
        box=box,
        site=site,
        moving_nodes=int(ref["mask"].sum()),
        segment_count=len(ref["faces"]),
        frames=frames,
    )
    _write(output / "contact.json", report)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("model", "output"):
        p.add_argument("--" + key, required=True, type=Path)
    for key in ("slave", "master"):
        p.add_argument("--" + key, required=True, type=int)
    p.add_argument(
        "--box",
        required=True,
        nargs=6,
        type=float,
        help="Initial solid face centroid bounds xmin ymin zmin xmax ymax zmax",
    )
    p.add_argument(
        "--move",
        required=True,
        action="append",
        dest="moves",
        nargs=3,
        type=float,
        help="Independent translation in model coordinates",
    )
    p.add_argument("--recipe", required=True, choices=RECIPES)
    p.add_argument("--friction", required=True, type=float)
    p.add_argument("--tolerance", type=float, default=0.0)
    p.add_argument("--profile", default="compact", choices=["compact", "full"])
    report = asyncio.run(run(**vars(p.parse_args())))
    print(
        json.dumps(
            dict(scope=SCOPE, source=report["source_contacts"], local=[f["local"] for f in report["frames"]])
        )
    )


if __name__ == "__main__":
    main()
