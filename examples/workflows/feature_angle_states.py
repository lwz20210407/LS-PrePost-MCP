"""G03. Follow a shell feature on a verified deck/d3plot pair, then compare Q03 and Q05 over stdio.

The client propagates across edges. MCP rechecks the Part filter, grown IDs and optional
centroid box, and returns geometry, a stored stress component and the node histories.
"""

import argparse
import asyncio
import csv
import json
import os
import sys
from pathlib import Path

import numpy as np
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows import feature_angle as feature
from examples.workflows.engineering_request import ROOT, call, require
from examples.workflows.macro_pick import digest
from examples.workflows.selector_states import history, paired_mesh
from ls_prepost_mcp.core.contracts import JobResult, Selector
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.selectors import resolve
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.post_backend import selected_database
from ls_prepost_mcp.result_entities import select_result

COMPONENTS = ("sxx", "syy", "szz", "sxy", "syz", "szx")
ALLOWED = {
    "keyword": feature.ALLOWED | {"Ownership/bounds omit unsupported element connectivity"},
    "d3plot": {
        "Material user IDs are unavailable for one or more identified Parts; no numeric fallback was used",
        "d3plot does not identify keyword material/section user IDs; no neighboring model was loaded",
    },
}


def plan(deck, arrays, state, seed_id, angle, part_ids, box=None):
    """Propagate on keyword coordinates and both stored configurations before clipping."""
    require(type(seed_id) is int and 1 <= seed_id <= 2_000_000_000, "Expected a shell user ID")
    require(type(angle) in (int, float) and 0 <= angle <= 180, "Angle must be in [0,180] degrees")
    require(isinstance(part_ids, (tuple, list)) and all(type(n) is int for n in part_ids), "Explicit Part IDs required")
    scope = Selector(entity_type="shell", predicate=dict(kind="parts", ids=part_ids))
    if box is not None:
        require(isinstance(box, (list, tuple)) and len(box) == 6, "Expected a six-coordinate centroid box")
    times = lb._times(arrays)
    require(times.ndim == 1 and np.isfinite(times).all() and type(state) is int and 1 <= state <= times.size,
            "State must be a stored 1-based index")
    tables, mesh = paired_mesh(deck, arrays)
    require(0 < mesh["shells"] <= 100_000 and mesh["nodes"] <= 200_000, "Requires 1-100000 shells and <=200000 nodes")
    feature.validate_linear_shells(deck)
    move = mesh["part_move"]
    require(not move or move["part_id"] not in part_ids, "Cannot select a translated Part in raw keyword coordinates")
    nodes = arrays["node_ids"]
    current = arrays.get("node_displacement")
    require(np.shape(current) == (times.size, len(nodes), 3), "Missing deformed coordinates")
    k_ids, k_xyz = geometry.nodes(deck)
    keyword = k_xyz[lb._index(k_ids, nodes.tolist(), "node")]
    eids, pids, conn = tables["shell"]
    faces = dict(zip(eids.tolist(), conn.tolist(), strict=True))
    parts = dict(zip(eids.tolist(), pids.tolist(), strict=True))
    require(set(part_ids) <= set(parts.values()), "Part absent or has no shells")
    eligible = {uid: face for uid, face in faces.items() if parts[uid] in part_ids}
    require(seed_id in eligible, "Seed absent from the requested shell Part scope")
    require(sorted(eligible) == resolve(deck, scope).tolist(), "Part membership differs")
    frames = {}
    for name, points in (("keyword", keyword), ("reference", arrays["node_coordinates"]), ("deformed", current[state-1])):
        require(np.isfinite(points).all(), "Non-finite shell coordinates")
        xyz = dict(zip(nodes.tolist(), points.tolist(), strict=True))
        neighbors = feature.check_faces(faces, xyz)
        grown = feature.topology_shell_ids(eligible, xyz, [seed_id], "propagate", 1, angle)
        require(0 < len(grown) <= 20_000, "Narrow the propagation to <=20000 shells")
        operands = [scope.predicate, dict(kind="ids", ids=grown)]
        if box is not None:
            operands.append(dict(kind="box", minimum=box[:3], maximum=box[3:]))
        deformed = name == "deformed"
        request = Selector(entity_type="shell", predicate=dict(kind="boolean", operator="intersection", operands=operands),
                           configuration="deformed" if deformed else "reference", state=state if deformed else None)
        if name == "keyword":
            selected = resolve(deck, request).tolist()
        else:
            selected = select_result(request, nodes, points.astype(float), tables, lb._part_ids(arrays)).tolist()
        selected_nodes = sorted({nid for eid in selected for nid in faces[eid]})
        require(len(selected) <= 1000 and (not deformed or len(selected_nodes) <= 100),
                "Narrow the centroid box to <=1000 shells per selection and <=100 deformed nodes for Q05")
        frames[name] = dict(
            selector=request.model_dump(mode="json"), shell_ids=selected, node_ids=selected_nodes,
            scope_count=len(eligible), grown_count=len(grown), time=float(times[state-1]) if deformed else None,
            edges=feature.boundary_info(neighbors, eligible.keys(), set(grown)),
            faces=faces, parts=parts, xyz=xyz,
        )
    for key in ("selector", "shell_ids", "node_ids", "edges"):
        require(frames["keyword"][key] == frames["reference"][key], "Selection changes at stored coordinate precision")
    return frames, mesh


def stored_values(frame, arrays, sample, quantity, point):
    """Bind each scoped slot to its actual EID. No physical shell layer is inferred."""
    require(quantity in COMPONENTS and type(point) is int and point > 0, "Explicit 1-based stored point required")
    require(lb._times(sample).tolist() == [frame["time"]], "Result state time differs")
    for key in ("element_shell_ids", "element_shell_node_indexes", "element_shell_part_indexes", "part_ids"):
        require(key in sample and np.array_equal(sample[key], arrays[key]), "Stored shell identity differs")
    ids = sample["element_shell_ids"]
    values = np.asarray(sample.get("element_shell_stress"))
    alive = np.asarray(sample.get("element_shell_is_alive"))
    require(values.ndim == 4 and values.shape[:2] == (1, len(ids)) and values.shape[-1] == 6
            and point <= values.shape[2], "Missing shell stress slots or incomplete shell axis")
    require(alive.shape == (1, len(ids)) and alive.dtype.kind in "biuf" and np.isfinite(alive).all(),
            "Missing or unaligned deletion flags")
    wanted = frame["selector"]["predicate"]["operands"][0]["ids"]
    scoped = {int(uid): (float(v), bool(flag)) for uid, v, flag in
              zip(ids, values[0, :, point-1, COMPONENTS.index(quantity)], alive[0], strict=True)
              if frame["parts"][int(uid)] in wanted}
    require(len(scoped) == frame["scope_count"] and all(np.isfinite(v) for v, _ in scoped.values()),
            "Incomplete or non-finite Part field")
    return dict(values=scoped, point=point, slots=values.shape[2], quantity=quantity)


async def identify(session, profile, source, kind, frame, stored=None):
    """Confirm every selected corner and its Part. Keep partial material coverage explicit."""
    request = frame["selector"]
    options = (dict(quantity=stored["quantity"], stored_point=stored["point"], units="as_stored")
               if stored and frame["shell_ids"] else {})
    reply = await call(session, profile, "query_entities", path=str(source), source_kind=kind, selector=request, **options)
    job = JobResult.model_validate(reply)
    data = job.data
    require(job.operation == "query_entities" and not job.error and job.job_id
            and job.status == ("partial" if job.warnings else "succeeded") and set(job.warnings) <= ALLOWED[kind]
            and job.backend == ("keyword-engine" if kind == "keyword" else lb.backend())
            and any(c.name == "input_bytes_unchanged" and c.status == "passed" for c in job.checks),
            f"Identification failed: {job.error or job.warnings}")
    require(data["source_kind"] == kind and data["read_only"] and data["validity"] == "all"
            and data["configuration"] == request["configuration"] and data["state"] == request["state"]
            and data["entity_type"] == "shell" and data["count"] == len(frame["shell_ids"])
            and [r["entity_id"] for r in data["entities"]] == frame["shell_ids"], "MCP selection differs")
    if kind == "d3plot":
        require(data["part_id_scope"] == "stored_user_ids" and data["predicate"] == request["predicate"]
                and data["state_time"] == frame["time"], "MCP geometry context differs")
    for row in data["entities"]:
        eid = row["entity_id"]
        face = frame["faces"][eid]
        require(type(eid) is int and type(row["part_id"]) is int and row["part_id"] == frame["parts"][eid]
                and all(type(n) is int for n in row["node_ids"]) and row["node_ids"] == face
                and row["node_coordinates"] == [frame["xyz"][uid] for uid in face], "Changed shell geometry")
        if options:
            result = row["result"]
            sample = result["stored_sampling"]
            require(result["quantity"] == stored["quantity"] and result["units"] == "as_stored"
                    and result["state"] == request["state"] and result["time"] == frame["time"]
                    and result["deletion_status"] == "stored" and sample["index"] == stored["point"]
                    and sample["count"] == stored["slots"] and type(result["alive"]) is bool
                    and type(result["value"]) in (float, int)
                    and (result["value"], result["alive"]) == stored["values"][eid], "G04 stored result differs")
    return dict(job_id=job.job_id, count=data["count"], status=job.status, warnings=list(job.warnings))


async def field(session, profile, source, frame, stored, output):
    """Q03 accepts Part IDs. Check the entire scoped field, then join to the propagated EIDs."""
    if not frame["shell_ids"]:
        return dict(status="empty_selection", job_id=None, rows=[])
    state = frame["selector"]["state"]
    parts = frame["selector"]["predicate"]["operands"][0]["ids"]
    reply = await call(session, profile, "extract_field", path=str(source), family="shell", state=state,
                       quantity=stored["quantity"], part_ids=parts, stored_point=stored["point"],
                       mask="all", output_format="none", units="as_stored", native_check=False)
    job = JobResult.model_validate(reply)
    data = job.data
    require(job.operation == "extract_field" and job.status == "succeeded" and job.backend == lb.backend()
            and not job.error and not job.warnings and job.job_id and not job.artifacts
            and {"inputs_unchanged", "mask_policy_applied"} <= {c.name for c in job.checks if c.status == "passed"},
            f"Q03 failed: {job.error or job.warnings}")
    require(data["family"] == "shell" and data["quantity"] == stored["quantity"] and data["units"] == "as_stored"
            and data["state"] == state and data["time"] == frame["time"] and data["mask"] == "all"
            and sorted(data["part_ids"]) == sorted(parts) and data["sampling"]["index"] == stored["point"]
            and data["sampling"]["count"] == stored["slots"] and data["alive"] is not None
            and data["row_count"] == len(data["ids"]) == len(stored["values"]), "Q03 field context differs")
    require(all(type(n) is int for n in data["ids"]) and all(type(v) in (int, float) for v in data["values"])
            and all(type(v) is bool for v in data["alive"]), "Invalid Q03 identifiers, scalars or deletion flags")
    rows = {uid: (v, flag) for uid, v, flag in zip(data["ids"], data["values"], data["alive"], strict=True)}
    require(rows == stored["values"], "Q03 field differs by user ID, stored component or deletion flag")
    selected = [dict(shell_id=eid, part_id=frame["parts"][eid], value=rows[eid][0], alive=rows[eid][1])
                for eid in frame["shell_ids"]]
    path = output / "selected-shells.csv"
    with path.open("x", newline="", encoding="utf8") as file:
        writer = csv.DictWriter(file, fieldnames=list(selected[0]))
        writer.writeheader()
        writer.writerows(selected)
    return dict(status=job.status, job_id=job.job_id, part_rows=len(rows), rows=selected,
                csv=path.name, sha256=digest(path), quantity=stored["quantity"], stored_point=stored["point"])


async def run(model, d3plot, output, state, seed_id, angle, part_ids, stored_point,
              quantity="sxx", axis="z", box=None, profile="compact"):
    require(profile in ("full", "compact") and axis in ("x", "y", "z"), "Unknown MCP profile or axis")
    require(quantity in COMPONENTS and type(stored_point) is int and stored_point > 0, "Invalid shell stress slot")
    roots = tuple(Path(p) for p in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    guard = root_guard(roots or (model.absolute().parent, d3plot.absolute().parent))
    for path in (model, d3plot):
        guard(path.absolute())
    model, d3plot, output = model.resolve(strict=True), d3plot.resolve(strict=True), output.resolve()
    require(all(os.pathsep not in str(p.parent) for p in (model, d3plot)), "Invalid input directory")
    with confined(guard):
        with confined(root_guard((model.parent,))):
            deck = KeywordDeck.load(model, max_references=1000)
        sources = {f.path: f.original_sha256 for f in deck.files.values()}
        family = plan_family(d3plot, guard).capture()
        with reading_family(d3plot, snapshot=family):
            arrays = lb._arrays(d3plot, ["timesteps", "node_displacement"])
            frames, mesh = plan(deck, arrays, state, seed_id, angle, part_ids, box)
            current = frames["deformed"]
            stored = None
            if current["shell_ids"]:
                db, _ = selected_database(d3plot, [state], ["element_shell_stress", "element_shell_is_alive"])
                stored = stored_values(current, arrays, lb._reader_arrays(db), quantity, stored_point)
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    env = {k: v for k, v in os.environ.items() if not k.startswith("LSPP_")}
    env.update(LSPP_WORKSPACE=str(work), LSPP_TOOL_PROFILE=profile,
               LSPP_ALLOWED_ROOTS=os.pathsep.join(map(str, (model.parent, d3plot.parent))),
               PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    host = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                 cwd=str(output), env=env)
    queries = {}
    async with stdio_client(host) as streams, ClientSession(*streams) as session:
        await session.initialize()
        for name, frame in frames.items():
            kind, path = ("keyword", model) if name == "keyword" else ("d3plot", d3plot)
            queries[name] = await identify(session, profile, path, kind, frame, stored if name == "deformed" else None)
        scalar = await field(session, profile, d3plot, current, stored, output)
        curves = await history(session, profile, d3plot, work, current["node_ids"], arrays, axis)
    family.verify()
    with confined(root_guard((model.parent,))):
        after = KeywordDeck.load(model, max_references=1000)
        require(not after.warnings and sources == {f.path: f.original_sha256 for f in after.files.values()},
                "Keyword family changed")
    summary = dict(
        seed_id=seed_id, feature_angle_degrees=angle, part_ids=part_ids, centroid_box=box, state=state,
        profile=profile, units="as_stored", mesh=mesh, requested_quantity=quantity, requested_point=stored_point,
        keyword_files={p.relative_to(model.parent).as_posix(): h for p, h in sources.items()},
        results={Path(f["path"]).name: f["sha256"] for f in family.records},
        frames={name: {k: v for k, v in frame.items() if k not in ("faces", "parts", "xyz")}
                for name, frame in frames.items() if name != "keyword"},
        identification=queries, field=scalar, history=curves,
        scope="Unoriented edge propagation in each configuration before clipping. All stored geometry, "
              "including deleted shells. Q03 uses the explicit Part scope, then a local user-ID join. "
              "No GUI, native validation, layer inference or coordinate transformation.",
    )
    with (output / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(summary, stream, indent=2, allow_nan=False)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("model", "d3plot", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    for key in ("seed-id", "state", "stored-point"):
        parser.add_argument("--" + key, type=int, required=True)
    parser.add_argument("--angle", type=float, required=True)
    parser.add_argument("--part-id", dest="part_ids", type=int, action="append", required=True)
    parser.add_argument("--box", type=float, nargs=6, help="Optional xmin ymin zmin xmax ymax zmax after propagation")
    parser.add_argument("--quantity", choices=COMPONENTS, default="sxx")
    parser.add_argument("--axis", choices=("x", "y", "z"), default="z")
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    result = asyncio.run(run(**vars(parser.parse_args())))
    print(json.dumps({k: len(v["shell_ids"]) for k, v in result["frames"].items()}))
