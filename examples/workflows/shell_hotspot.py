"""Find a shell stress peak inside a reference or deformed centroid box via read-only stdio MCP.

Use an explicit user Part, 1-based state and 1-based storage point. The box
is inclusive in model coordinates. Only the geometry changes with --configuration.
The shell tensor and deletion flags always belong to the selected state.
"""

import argparse
import asyncio
import csv
import json
import math
import os
import sys
from pathlib import Path

import numpy as np
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows import shell_state_pair as fields
from examples.workflows import wide_shell
from examples.workflows.engineering_request import ROOT, call, require
from examples.workflows.paired_identify import history_value
from examples.workflows.selector_states import select_result
from examples.workflows.solid_fringe import artifact_paths, digest
from ls_prepost_mcp.core.contracts import JobResult, Selector
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.model.blocks import SourceFile
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.domain.results.export import read_field
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.entity_query import _binary_tables
from ls_prepost_mcp.result_validity import reject_adaptive_family


def region(source, arrays, state, part_id, point, box, configuration):
    require(
        type(part_id) is int and part_id > 0 and configuration in ("reference", "deformed"),
        "A user Part and coordinate configuration are required",
    )
    time, total, ids, stored = wide_shell.population(arrays, state, part_id)
    require(type(point) is int and 1 <= point <= stored.shape[1], "Explicit stored shell point required")
    predicate = dict(
        kind="boolean",
        operator="intersection",
        operands=[dict(kind="parts", ids=[part_id]), dict(kind="box", minimum=box[:3], maximum=box[3:])],
    )
    selector = Selector(entity_type="shell", predicate=predicate)
    nodes = arrays["node_ids"]
    lb._index(nodes, [], "node")
    tables = _binary_tables(arrays, nodes, lb._part_ids(arrays))
    all_ids, _, conn = tables["shell"]
    xyz = arrays["node_coordinates"]
    if configuration == "deformed":
        current = arrays.get("node_displacement")
        require(
            current is not None and current.shape == (len(arrays["timesteps"]), len(nodes), 3),
            "Stored current coordinates are required",
        )
        # LASSO's node_displacement contains current coordinates, not increments.
        xyz = current[state - 1]
    xyz = xyz.astype(float)
    # No keyword file is read. The empty deck supplies only the virtual projection's parent path.
    anchor = KeywordDeck(SourceFile(source, b"", []), [])
    chosen, _ = select_result(anchor, selector, nodes, xyz, tables)
    active = np.intersect1d(chosen, ids)
    require(len(active), "Empty live shell selection")
    corners = conn[lb._index(all_ids, active.tolist(), "shell")]
    indices = lb._index(nodes, corners.ravel().tolist(), "node").reshape(corners.shape)
    coords = xyz[indices]
    _, triangle = geometry._shell_corners(corners)
    require(
        all(
            len(set(row)) == 3 if tri else len(set(row)) == 4
            for row, tri in zip(corners, triangle, strict=True)
        ),
        "Unsupported shell corner layout",
    )
    centers = coords.mean(axis=1)
    centers[triangle] = coords[triangle, :3].mean(axis=1)
    require(np.all((centers >= box[:3]) & (centers <= box[3:])), "Centroid outside requested box")
    tensors = stored[:, point - 1, :]
    return dict(
        state=state,
        time=time,
        total=total,
        ids=ids,
        tensors=tensors,
        values=fields.equivalent(tensors),
        points=stored.shape[1],
        sampling=lb._sampling(arrays, "shell", "stress", point),
        selected=active,
        deleted_in_box=len(chosen) - len(active),
        corners=corners,
        xyz=coords,
        centers=centers,
        configuration=configuration,
        part_id=part_id,
    )


def check_geometry(job, frame, group):
    expected = frame["selected"][group]
    data = job.data
    allowed = {
        "Material user IDs are unavailable for one or more identified Parts; no numeric fallback was used",
        "d3plot does not identify keyword material/section user IDs; no neighboring model was loaded",
    }
    require(
        job.operation == "query_entities"
        and job.status == "partial"
        and not job.error
        and job.backend == lb.backend()
        and set(job.warnings) == allowed
        and any(c.name == "input_bytes_unchanged" and c.status == "passed" for c in job.checks),
        f"Unexpected identification status or warnings: {job.error or job.warnings}",
    )
    rows = data["entities"]
    require(
        data["source_kind"] == "d3plot"
        and data["state"] == frame["state"]
        and data["configuration"] == frame["configuration"]
        and data["validity"] == "alive"
        and data["read_only"]
        and data["count"] == len(expected)
        and [r["entity_id"] for r in rows] == expected.tolist(),
        "Wrong state, selection or IDs",
    )
    require(
        all(
            r["entity_type"] == "shell"
            and r["part_id"] == frame["part_id"]
            and r["material_id"] is None
            and r["section_id"] is None
            for r in rows
        )
        and np.array_equal([r["node_ids"] for r in rows], frame["corners"][group])
        and np.array_equal([r["node_coordinates"] for r in rows], frame["xyz"][group]),
        "Wrong shell ownership, connectivity or coordinates",
    )


def peak(ids, values):
    require(
        ids.shape == values.shape
        and ids.ndim == 1
        and len(ids)
        and np.isfinite(values).all()
        and np.all(np.diff(ids) > 0),
        "Sorted unique nonempty peak rows required",
    )
    winners = ids[values == values.max()]
    return int(winners[0]), int(len(winners)), float(values.max())


def neighborhood(ids, values):
    """Mark candidates at the Q03 scalar NPZ cross-check tolerance, preserving the exact order."""
    uid, count, top = peak(ids, values)
    tolerance = 2e-12 * abs(top)
    close = (top - values) <= tolerance
    ordered = np.argsort(-values, kind="stable")
    other = int(ordered[1]) if len(ordered) > 1 else None
    ranking = dict(
        element_id=uid,
        tie_count=count,
        von_mises=top,
        near_count=int(close.sum()),
        near_threshold=tolerance,
        near_rtol=2e-12,
        near_ids_preview=ids[ordered[close[ordered]][:20]].tolist(),
        runner_up=None
        if other is None
        else dict(element_id=int(ids[other]), von_mises=float(values[other]), gap=top - float(values[other])),
    )
    return ranking, close


async def sample(session, profile, source, work, snapshot, frame):
    state, part_id, point = frame["state"], frame["part_id"], frame["sampling"]["index"]
    jobs = []
    selected = frame["selected"]
    for group in wide_shell.groups(selected, 1000):
        configuration = frame["configuration"]
        selector = Selector(
            entity_type="shell",
            predicate=dict(kind="ids", ids=selected[group].tolist()),
            configuration=configuration,
            state=state if configuration == "deformed" else None,
            validity="alive",
        )
        snapshot.verify()
        job = JobResult.model_validate(
            await call(
                session,
                profile,
                "query_entities",
                source_kind="d3plot",
                path=str(source),
                state=state,
                selector=selector.model_dump(mode="json"),
            )
        )
        check_geometry(job, frame, group)
        jobs.append(
            dict(
                operation=job.operation,
                job_id=job.job_id,
                status=job.status,
                count=len(selected[group]),
                warnings=list(job.warnings),
            )
        )
    common = dict(path=str(source), units="as_stored", stored_point=point, native_check=False)
    result = {}
    for quantity in ("stress", "von_mises"):
        snapshot.verify()
        job = JobResult.model_validate(
            await call(
                session,
                profile,
                "extract_field",
                **common,
                family="shell",
                quantity=quantity,
                state=state,
                part_ids=[part_id],
                mask="alive",
                output_format="both",
            )
        )
        stem = "stress" if quantity == "stress" else f"shell_von_mises_state_{state}"
        paths = artifact_paths(job, work, {stem + "." + fmt: fmt for fmt in ("csv", "npz")})
        fields.audit(job.data, frame, paths, part_id, point, quantity)
        saved = read_field(paths[stem + ".npz"])
        result[quantity] = saved["values"][lb._index(saved["ids"], selected.tolist(), "shell")]
        jobs.append(
            dict(
                operation=job.operation,
                job_id=job.job_id,
                status=job.status,
                quantity=quantity,
                outputs={name: digest(p) for name, p in paths.items()},
            )
        )
    ranking, result["near_peak"] = neighborhood(selected, result["von_mises"])
    uid, value = ranking["element_id"], ranking["von_mises"]
    snapshot.verify()
    job = JobResult.model_validate(
        await call(
            session,
            profile,
            "extract_history",
            **common,
            domain="shell",
            entity_ids=[uid],
            quantity="von_mises",
            time_units="as_stored",
            source_kind="d3plot",
        )
    )
    info = dict(family="shell", element_id=uid, sampling=frame["sampling"], state=state, time=frame["time"])
    history = history_value(job, work, info)
    require(math.isclose(value, history, rel_tol=1e-12), "Peak disagrees with same-state Q05 history")
    jobs.append(
        dict(
            operation=job.operation,
            job_id=job.job_id,
            status=job.status,
            outputs={Path(a.path).name: a.sha256 for a in job.artifacts},
        )
    )
    pos = int(np.searchsorted(selected, uid))
    high = dict(
        **ranking,
        history=history,
        nodes=frame["corners"][pos].tolist(),
        node_coordinates=frame["xyz"][pos].tolist(),
        centroid=frame["centers"][pos].tolist(),
        stress=result["stress"][pos].tolist(),
    )
    return jobs, result, high


async def run(source, output, *, state, part_id, point, box, configuration, profile="compact"):
    require(profile in ("full", "compact"), "Unknown MCP profile")
    roots = tuple(Path(x) for x in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if x)
    snapshot = plan_family(source, guard=root_guard(roots or (source.absolute().parent,))).capture()
    source, output = source.resolve(strict=True), output.resolve()
    require(
        not output.is_relative_to(source.parent) and os.pathsep not in str(source.parent),
        "Choose separate local result and output directories",
    )
    reject_adaptive_family(source)
    with reading_family(source, snapshot=snapshot) as reader:
        db = reader.open(
            state_array_filter=[
                "timesteps",
                "node_displacement",
                "element_shell_stress",
                "element_shell_is_alive",
            ]
        )
        require(
            db.header.has_element_deletion_data and not db.header.n_adapted_element_pairs,
            "Ordinary result family with deletion flags required",
        )
        arrays = {str(getattr(k, "value", k)): v for k, v in db.arrays.items()}
        frame = region(source, arrays, state, part_id, point, box, configuration)
        del db, arrays
    output.mkdir(parents=True)
    work = output / "work"
    env = dict(
        os.environ,
        LSPP_WORKSPACE=str(work),
        LSPP_ALLOWED_ROOTS=str(source.parent),
        LSPP_TOOL_PROFILE=profile,
        PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))),
    )
    for key in ("LSPP_EXECUTABLE", "LSPP_EXECUTABLES"):
        env.pop(key, None)
    host = StdioServerParameters(
        command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"], cwd=str(output), env=env
    )
    async with stdio_client(host) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        jobs, result, high = await sample(session, profile, source, work, snapshot, frame)
    snapshot.verify()
    require(
        len(set(job["job_id"] for job in jobs)) == len(jobs) and not list(work.rglob("engine-result.json")),
        "Repeated job or unexpected native execution",
    )
    for job in jobs:
        for name, sha in job.get("outputs", {}).items():
            path = work / "jobs" / job["job_id"] / name
            require(
                path.resolve(strict=True) == path and digest(path) == sha, "Changed field or history export"
            )
    path = output / "selection.csv"
    with path.open("x", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "element_id",
                "n1",
                "n2",
                "n3",
                "n4",
                "center_x",
                "center_y",
                "center_z",
                *fields.COMPONENTS,
                "von_mises",
                "is_peak",
                "near_peak",
            ]
        )
        for i, uid in enumerate(frame["selected"]):
            value = result["von_mises"][i]
            writer.writerow(
                [
                    uid,
                    *frame["corners"][i],
                    *frame["centers"][i],
                    *result["stress"][i],
                    value,
                    int(value == high["von_mises"]),
                    int(result["near_peak"][i]),
                ]
            )
    summary = dict(
        profile=profile,
        state=state,
        time=frame["time"],
        sampling=frame["sampling"],
        part_id=part_id,
        box=box,
        configuration=configuration,
        units="as_stored",
        mask="alive",
        active=len(frame["ids"]),
        part_total=frame["total"],
        selected=len(frame["selected"]),
        deleted_in_box=frame["deleted_in_box"],
        peak=high,
        components=list(fields.COMPONENTS),
        jobs=jobs,
        selection_sha256=digest(path),
        sources={Path(r["path"]).name: r["sha256"] for r in snapshot.records},
        limits="Partial identity: material and section unknown. Peak ties use exact NPZ values and "
        "the lowest user ID. Near-peak flags use the scalar NPZ check tolerance, not uncertainty bounds. "
        "Stored stress frame. No native or universal layer comparison.",
    )
    with (output / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(summary, stream, indent=2, allow_nan=False)
    return summary


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("--state", type=int, required=True)
    cli.add_argument("--part-id", type=int, required=True)
    cli.add_argument("--point", type=int, required=True)
    cli.add_argument(
        "--box", type=float, nargs=6, metavar=("XMIN", "YMIN", "ZMIN", "XMAX", "YMAX", "ZMAX"), required=True
    )
    cli.add_argument("--configuration", choices=("reference", "deformed"), required=True)
    cli.add_argument("--profile", choices=("full", "compact"), default="compact")
    cli.add_argument("--output", type=Path, required=True)
    answer = asyncio.run(run(**vars(cli.parse_args())))
    print(json.dumps(dict(selected=answer["selected"], peak=answer["peak"])))
