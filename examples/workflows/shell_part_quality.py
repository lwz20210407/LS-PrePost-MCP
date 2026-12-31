"""A08. Check one shell part and join four headless MCP recipes by user ID."""

import argparse
import asyncio
import csv
import io
import json
from pathlib import Path

from examples.workflows import shell_quality_reference as ref
from examples.workflows.engineering_request import call, require
from examples.workflows.macro_pick import digest
from examples.workflows.measure_mesh import checked_inputs, discover, mesh_session
from examples.workflows.measure_selection import check_job

NAMES = (ref.DUP, ref.EDGE, ref.CORNER, ref.WARP)
COLUMNS = (
    "element_id", "part_id", "corners", "representative_id", "copies", "orientation",
    "free_edges", "nonmanifold_edges", "winding_conflicts", "min_angle_deg", "max_angle_deg",
    "min_scaled_jacobian", "warpage_deg",
)


def merge(shells, part_id, tables):
    """Join verified native CSVs by user ID. Edge counts in this table are incidences."""
    by_element = {}
    for key in (ref.DUP, ref.CORNER, ref.WARP):
        rows = tables[key]
        index = {int(row[0]): row for row in rows}
        require(len(rows) == len(index) and index.keys() == shells.keys(), "Mismatched shell IDs")
        by_element[key] = index
    edges = {(int(row[1]), int(row[2])): row for row in tables[ref.EDGE]}
    require(len(edges) == len(tables[ref.EDGE]), "Duplicate edge")
    used = set()
    data = []
    for eid, ring in sorted(shells.items()):
        face, angles, warp = (by_element[k][eid] for k in (ref.DUP, ref.CORNER, ref.WARP))
        require(face[:3] == angles[:3] == warp[:3] == [str(eid), str(part_id), str(len(ring))],
                "Different geometry or part")
        counts = [0, 0, 0]
        for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
            edge = (min(a, b), max(a, b))
            row = edges.get(edge)
            require(row is not None and row[0] == str(part_id), "Missing or foreign edge")
            used.add(edge)
            for i in range(3):
                counts[i] += int(row[6 + i])
        data.append((*face, *counts, *angles[3:], warp[-1] if len(ring) == 4 else ""))
    require(data and used == edges.keys(), "Unexpected edge population")
    return data


def extremes(rows):
    """Report ties at exported precision. A triangle has no diagonal split."""
    result = {}
    for key, reduce in (("min_angle_deg", min), ("max_angle_deg", max), ("min_scaled_jacobian", min),
                        ("warpage_deg", max)):
        i = COLUMNS.index(key)
        pairs = [(float(row[i]), int(row[0])) for row in rows if row[i] != ""]
        result[key] = None
        if pairs:
            value = reduce(v for v, _ in pairs)
            ids = sorted(eid for v, eid in pairs if v == value)
            result[key] = dict(value=value, first_id=ids[0], ties=len(ids))
    return result


def collect(work, runs, model, checksum, part_id, exe_sha, executable):
    require(len(runs) == len({r["job_id"] for r in runs}) == len(NAMES)
            and tuple(r["recipe"] for r in runs) == NAMES, "Expected four distinct jobs")
    require(len({r["file_version"] for r in runs}) == 1 and runs[0]["file_version"],
            "Expected a single identified build")
    shells, _ = ref.read_part(model, part_id)
    tables = {}
    for run in runs:
        key = run["recipe"]
        name = key + ".csv"
        job = work / "jobs" / run["job_id"]
        path = job / name
        require(path.resolve(strict=True) == path and digest(path) == run["sha256"][name]
                and run["parameters"] == {"part_id": part_id} and run["model_sha256"] == checksum,
                "Recipe inputs or CSV changed")
        with path.open("r", encoding="ascii", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            require(next(reader) == ref.HEADERS[key].split(","), "Invalid header")
            tables[key] = list(reader)
        require(digest(path) == run["sha256"][name] and digest(job / "input_data") == checksum,
                "Staged model or table changed")
    data = merge(shells, part_id, tables)
    body = io.StringIO(newline="")
    writer = csv.writer(body, lineterminator="\n")
    writer.writerow(COLUMNS)
    writer.writerows(data)
    stats = extremes(data)
    require(digest(model) == checksum and digest(executable) == exe_sha, "Input or executable changed")
    return body.getvalue().encode("ascii"), stats, len(data)


async def run(model, part_id, output, executable, profile="compact", launch_mode="c"):
    model, output = checked_inputs(model, output, profile, executable)
    require(launch_mode in ("c", "runc"), "Unexpected launch mode")
    checksum, exe_sha = digest(model), digest(executable)
    params = {"part_id": part_id}
    # Complete the independent geometry and topology checks before any native launch.
    for key in NAMES:
        ref.reference(model, key, params)
    records = []
    async with mesh_session(model, output, profile, executable) as (session, work):
        identities = await discover(session, profile, dict.fromkeys(NAMES, params))
        for key in NAMES:
            require(digest(model) == checksum and digest(executable) == exe_sha, "Changed input or executable")
            reply = await call(session, profile, "run_recipe", recipe=key, parameters=params,
                               model=str(model), file_type="keyword", launch_mode=launch_mode)
            result = check_job(reply, work, model, checksum, key, params, identities[key], launch_mode, executable)
            result["template_sha256"] = identities[key]["template"]["sha256"]
            records.append(result)
    content, extrema, count = collect(work, records, model, checksum, part_id, exe_sha, executable)
    path = output / "shells.csv"
    with path.open("xb") as stream:
        stream.write(content)
    require(path.read_bytes() == content, "Changed shell report")
    result = dict(part_id=part_id, model_sha256=checksum, executable_sha256=exe_sha, profile=profile,
                  file_version=records[0]["file_version"], shells=count, extrema=extrema, jobs=records,
                  table=path.name, sha256=digest(path), scope="One part, native CSV precision. Edges per face;"
                  " blank warpage for triangles. No quality threshold or solver check.")
    with (output / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(result, stream, allow_nan=False, indent=2)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--part-id", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--native-executable", dest="executable", type=Path, required=True)
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    parser.add_argument("--launch-mode", choices=("c", "runc"), default="c")
    options = parser.parse_args()
    report = asyncio.run(run(**vars(options)))
    print(json.dumps(report["extrema"], allow_nan=False))
