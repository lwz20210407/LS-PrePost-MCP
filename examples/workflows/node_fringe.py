"""Verify shell-connected nodal displacement or velocity using D3plot, SCL and a PNG.

Requires the results extra and explicit LS-PrePost executable. The stored user Part
must contain live shells. Each referenced node appears once, even at a shared edge.
"""
import argparse
import csv
import hashlib
import json
import math
import re
from pathlib import Path

import numpy as np

from examples.workflows.fringe_readback import compare, read_fringe
from examples.workflows.solid_fringe import artifact_paths, digest, require, time_at, verify_batch
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.fringe_presentation import result_name
from ls_prepost_mcp.gui_fringe import field_fringe_script, parse_field
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.service import Service

CHANNELS = {"velo_z": "velocity", "disp_z": "displacement", "disp_magnitude": "displacement"}
OUTPUTS = {"field-ready.txt": "text", "native.txt": "text", "fringe.png": "png"}


def connected(arrays, state, part_id, quantity):
    """Resolve user IDs through connectivity. Recompute vectors directly from stored arrays."""
    require(type(state) is int and 1 <= state <= len(arrays["timesteps"]), "Unknown state")
    require(type(part_id) is int and 1 <= part_id <= 2_000_000_000, "Invalid Part ID")
    require(quantity in CHANNELS, "Unsupported nodal quantity")
    parts = np.asarray(arrays["part_ids"])
    require(parts.ndim == 1 and np.issubdtype(parts.dtype, np.integer), "Invalid user Part IDs")
    indexes = np.flatnonzero(parts == part_id)
    require(len(indexes) == 1, "Expected one stored user Part")
    owner = int(indexes[0])
    for other in ("solid", "beam", "tshell"):
        require(not np.any(np.asarray(arrays.get(f"element_{other}_part_indexes", [])) == owner),
                "Requested Part also contains non-shell elements")
    owners = arrays["element_shell_part_indexes"]
    flags = arrays["element_shell_is_alive"]
    conn = arrays["element_shell_node_indexes"]
    times = arrays["timesteps"]
    require(owners.ndim == 1 and np.issubdtype(owners.dtype, np.integer)
            and np.all((owners >= 0) & (owners < len(parts))) and times.ndim == 1
            and flags.shape == (len(times), len(owners)) and conn.shape == (len(owners), 4),
            "Unaligned shell ownership, deletion mask or connectivity")
    mask = flags[state-1]
    require(np.isfinite(mask).all() and np.all(mask >= 0) and np.all(mask == np.floor(mask)),
            "Invalid stored deletion mask")
    cells = conn[(owners == owner) & (mask > 0)]
    ids = arrays["node_ids"]
    require(cells.size and np.issubdtype(cells.dtype, np.integer) and cells.min() >= 0 and cells.max() < len(ids),
            "No usable live shell connectivity")
    require(ids.ndim == 1 and len(np.unique(ids)) == len(ids) and np.issubdtype(ids.dtype, np.integer)
            and ids.min() >= 1 and ids.max() <= 2_000_000_000, "Invalid user node IDs")
    selected = np.unique(cells)
    require(len(selected) <= 100_000, "Too many connected nodes for one vector extraction")
    field = arrays["node_" + CHANNELS[quantity]]
    require(field.shape == (len(times), len(ids), 3), "Unaligned stored node vectors")
    vectors = field[state-1, selected].astype(float)
    if CHANNELS[quantity] == "displacement":
        # LASSO node_displacement contains deformed coordinates.
        initial = arrays["node_coordinates"]
        require(initial.shape == (len(ids), 3), "Unaligned initial geometry")
        vectors -= initial[selected].astype(float)
    require(vectors.shape == (len(selected), 3) and np.isfinite(vectors).all(), "Invalid node vectors")
    return {int(ids[k]): tuple(map(float, row)) for k, row in zip(selected, vectors, strict=True)}


def read_vectors(path, reference, state, time):
    result = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        require(reader.fieldnames == ["state", "time", "node_id", "x", "y", "z", "magnitude"],
                "Unexpected vector columns")
        for row in reader:
            require(None not in row and None not in row.values(), "Malformed vector row")
            uid = int(row["node_id"])
            require(uid in reference and uid not in result and int(row["state"]) == state
                    and float(row["time"]) == time, "Unknown node, duplicate or incorrect state")
            vector = tuple(float(row[key]) for key in ("x", "y", "z", "magnitude"))
            expected = (*reference[uid], math.hypot(*reference[uid]))
            require(all(math.isfinite(v) and math.isclose(v, x, rel_tol=1e-12)
                        for v, x in zip(vector, expected, strict=True)), f"Stored vector differs at node {uid}")
            result[uid] = vector
    require(result.keys() == reference.keys(), "Missing connected nodes")
    return result


def program(state, time, part_id, quantity, low, high, zoom):
    require(quantity in CHANNELS and type(part_id) is int and 1 <= part_id <= 2_000_000_000, "Invalid channel or Part")
    require(type(state) is int and state > 0 and type(time) in (float, int) and math.isfinite(time),
            "Invalid state or time")
    require(type(zoom) in (float, int) and math.isfinite(zoom) and zoom > 0, "Expected a positive zoom")
    # Native node rows have no unique Part ID. Keep that column empty, then
    # validate it with the node-specific parser before publishing a typed CSV.
    scl = field_fringe_script("node", quantity, state, time, "0", [part_id], Path("native.txt"),
                              result_name(quantity), Path("field-ready.txt"), True)
    commands = [nc.state(state), f"m {part_id}", "isometric x", "ac", f"zoom {float(zoom)}",
                nc.run_script("field.scl", "scl"), nc.averaging("none"), nc.reverse_signs(False),
                nc.fringe_bounds(low, high), "showlegend 1", "timestamp 1", nc.print_png("fringe.png")]
    return scl, "\n".join(commands)


def validate_capture(files, total_nodes, state, time, quantity, live):
    rows, total = parse_field(files["native.txt"], files["field-ready.txt"], "node", quantity, state, time, [])
    require(total == total_nodes and all(r[3] is None for r in rows), "Unexpected nodal population or Part ID")
    native = {uid: value for _, _, uid, _, value in rows}
    require(len(rows) == len(native) and live.keys() == native.keys(), "Native and connected node IDs differ")
    for uid, value in native.items():
        require(math.isclose(value, live[uid], rel_tol=1e-6), f"Native result differs at node {uid}")
    image = read_fringe(files["fringe.png"], quantity=quantity)
    for source, values in (("reader", live), ("native", native)):
        errors = compare(image, time=time, values=values, quantity=quantity)
        require(not errors, f"Nodal image disagrees with {source}: {errors}")
    return native, image


def run(source, state, output, native_executable, *, part_id, quantity, zoom=1.2):
    require(quantity in CHANNELS, "Unsupported nodal quantity")
    plan = plan_family(source, guard=root_guard((source.absolute().parent,)))
    source, output = source.resolve(strict=True), output.resolve()
    exe = native_executable.resolve(strict=True)
    require(not output.is_relative_to(source.parent), "Choose a fresh directory outside the result folder")
    snapshot = plan.capture()
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    service = Service(Settings(work, exe, allowed_roots=(source.parent, output)))
    overview = JobResult.model_validate(service.result_info(str(source), native_check=True))
    time = time_at(overview, state, part_id)
    channel = CHANNELS[quantity]
    with reading_family(source, snapshot=snapshot) as reader:
        db = reader.open(state_array_filter=["timesteps", "node_" + channel, "element_shell_is_alive"])
        arrays = {str(getattr(k, "value", k)): v for k, v in db.arrays.items()}
        reference = connected(arrays, state, part_id, quantity)
        require(float(arrays["timesteps"][state-1]) == time, "Stored and native time differ")
        total_nodes = len(arrays["node_ids"])

    manifest = service.extract_d3plot_nodal(str(source), sorted(reference), channel, [state], "as_stored")
    require(manifest["status"] == "succeeded" and manifest["action"] == "extract_d3plot_nodal"
            and re.fullmatch("[0-9a-f]{32}", manifest["job_id"]), "Unverified vector extraction")
    metadata = manifest["data"]
    require(metadata["row_count"] == len(reference) and metadata["quantity"] == channel
            and metadata["id_kind"] == "user" and metadata["state_index_base"] == 1
            and metadata["displacement_reference"] == ("initial_geometry" if channel == "displacement" else None),
            "Incompatible vector semantics")
    vector_file = work / "jobs" / manifest["job_id"] / "nodal.csv"
    artifact, = manifest["artifacts"]
    require(artifact["kind"] == "csv" and artifact["validated"]
            and Path(artifact["path"]).resolve(strict=True) == vector_file
            and artifact["sha256"] == digest(vector_file), "Invalid vector evidence")
    vectors = read_vectors(vector_file, reference, state, time)
    index = 3 if quantity == "disp_magnitude" else 2
    live = {uid: v[index] for uid, v in vectors.items()}
    low, high = min(live.values()), max(live.values())
    scl, commands = program(state, time, part_id, quantity, low, high, zoom)
    script = output / "field.scl"
    nc.write_scl(script, scl)
    snapshot.verify()
    job = JobResult.model_validate(service.run_script(
        "cfile", commands, model=str(source), file_type="d3plot",
        dependencies=[dict(name=script.name, path=str(script))],
        outputs=[dict(name=name, kind=kind) for name, kind in OUTPUTS.items()]))
    files = artifact_paths(job, work, OUTPUTS)
    folder = files["native.txt"].parent
    require(job.data["rendered_source"] == commands, "Unexpected rendered source")
    version = verify_batch(folder, scl, commands, exe=exe)
    native, image = validate_capture(files, total_nodes, state, time, quantity, live)
    snapshot.verify()
    require(digest(vector_file) == artifact["sha256"], "Vector CSV changed during validation")
    artifact_paths(job, work, OUTPUTS)
    csv_path = output / "nodes.csv"
    with csv_path.open("x", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["state", "time", "node_id", "x", "y", "z", "magnitude", "native_" + quantity])
        for uid in sorted(vectors):
            writer.writerow([state, time, uid, *vectors[uid], native[uid]])
    records = sorted((Path(r["path"]).name, r["sha256"]) for r in snapshot.records)
    fingerprint = hashlib.sha256("".join(f"{k}\t{v}\n" for k, v in records).encode()).hexdigest()
    summary = dict(status="succeeded", file_version=version,
                   family_sha256=fingerprint, state=state, time=time, quantity=quantity, vector=channel,
                   part_id=part_id, units="as_stored", total_nodes=total_nodes, selected=len(vectors),
                   scope="Unique user nodes referenced by live shells of one stored Part",
                   zoom=zoom, image=image, max_abs_error=max(abs(native[k]-live[k]) for k in live),
                   jobs=dict(overview=overview.job_id, reader=manifest["job_id"], render=job.job_id),
                   sha256={"nodes.csv": digest(csv_path), "nodal.csv": digest(vector_file),
                           **{k: digest(p) for k, p in files.items()}})
    (output / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--state", type=int, required=True)
    parser.add_argument("--part-id", type=int, required=True)
    parser.add_argument("--quantity", choices=sorted(CHANNELS), required=True)
    parser.add_argument("--zoom", type=float, default=1.2)
    parser.add_argument("--native-executable", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    print(json.dumps(run(**vars(parser.parse_args())), indent=2, allow_nan=False))
