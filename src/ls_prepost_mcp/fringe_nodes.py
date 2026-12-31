"""Verify shell- or solid-connected nodal displacement or velocity using D3plot, SCL and a PNG.

Requires the results extra and explicit LS-PrePost executable. The stored user Part
must contain live shells or live solids. Each referenced node appears once, even at a shared edge.
"""
import csv
import hashlib
import math
import re
from pathlib import Path

import numpy as np

from .core.contracts import JobResult
from .domain.results.family import reading_family
from .fringe_image import read_fringe, verify_titles
from .fringe_node_precision import check_image, extrema_ids, legend_range
from .fringe_presentation import NODE_CHANNELS as CHANNELS
from .fringe_presentation import result_name, window_field_id
from .fringe_validation import (
    artifact_paths,
    confirm_staging,
    digest,
    field_commands,
    require,
    resolve_frame,
    submit_render,
    verify_batch,
)
from .gui_fringe import field_fringe_script, parse_field
from .native import commands as nc

OUTPUTS = {"field-ready.txt": "text", "native.txt": "text", "fringe.png": "png"}


def connected(arrays, state, part_id, quantity):
    """Resolve user IDs through connectivity. Recompute vectors directly from stored arrays."""
    return node_population(arrays, state, part_id, quantity)[0]


def node_population(arrays, state, part_id, quantity):
    """Resolve a single physical element family and deduplicate its active connectivity."""
    require(type(state) is int and 1 <= state <= len(arrays["timesteps"]), "Unknown state")
    require(type(part_id) is int and 1 <= part_id <= 2_000_000_000, "Invalid Part ID")
    require(quantity in CHANNELS, "Unsupported nodal quantity")
    parts = np.asarray(arrays["part_ids"])
    require(parts.ndim == 1 and np.issubdtype(parts.dtype, np.integer), "Invalid user Part IDs")
    indexes = np.flatnonzero(parts == part_id)
    require(len(indexes) == 1, "Expected one stored user Part")
    owner = int(indexes[0])
    members = []
    for name in ("shell", "solid", "beam", "tshell"):
        links = arrays.get(f"element_{name}_part_indexes")
        if links is None:
            require(not any(np.size(arrays.get(f"element_{name}_{field}", ()))
                            for field in ("ids", "node_indexes", "is_alive")), "Missing part ownership")
            continue
        require(links.ndim == 1 and links.dtype.kind in "iu"
                and np.all((links >= 0) & (links < len(parts))), "Invalid part ownership")
        if np.any(links == owner):
            members.append(name)
    require(members in (["shell"], ["solid"]), "Expected a shell-only or solid-only Part")
    family, = members
    key = f"element_{family}_"
    owners = arrays[key + "part_indexes"]
    require(key + "is_alive" in arrays and key + "node_indexes" in arrays,
            "Stored element deletion data and connectivity required")
    flags = arrays[key + "is_alive"]
    conn = arrays[key + "node_indexes"]
    times = arrays["timesteps"]
    require(times.ndim == 1 and flags.shape == (len(times), len(owners))
            and conn.shape == (len(owners), 4 if family == "shell" else 8),
            "Unaligned element ownership, deletion mask or connectivity")
    mask = flags[state-1]
    require(np.isfinite(mask).all() and np.all(mask >= 0) and np.all(mask == np.floor(mask)),
            "Invalid stored deletion mask")
    cells = conn[(owners == owner) & (mask > 0)]
    ids = arrays["node_ids"]
    require(cells.size and np.issubdtype(cells.dtype, np.integer) and cells.min() >= 0 and cells.max() < len(ids),
            "No usable live element connectivity")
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
    result = {int(ids[k]): tuple(map(float, row)) for k, row in zip(selected, vectors, strict=True)}
    return result, dict(family=family, total=int(np.count_nonzero(owners == owner)), alive=len(cells))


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


def program(state, time, part_id, quantity, low, high, zoom, *, builtin=None):
    require(quantity in CHANNELS and type(part_id) is int and 1 <= part_id <= 2_000_000_000, "Invalid channel or Part")
    require(type(state) is int and state > 0 and type(time) in (float, int) and math.isfinite(time),
            "Invalid state or time")
    require(type(zoom) in (float, int) and math.isfinite(zoom) and zoom > 0, "Expected a positive zoom")
    # Native node rows have no unique Part ID. Keep that column empty, then
    # validate it with the node-specific parser before publishing a typed CSV.
    scl = field_fringe_script("node", quantity, state, time, "0", [part_id], Path("native.txt"),
                              result_name(quantity), Path("field-ready.txt"), True, export_only=builtin is not None)
    commands = [nc.state(state), f"m {part_id}", "isometric x", "ac", f"zoom {float(zoom)}",
                *field_commands("node", quantity, builtin), nc.averaging("none"), nc.reverse_signs(False),
                nc.fringe_bounds(low, high), "showlegend 1", "timestamp 1", nc.print_png("fringe.png")]
    return scl, "\n".join(commands)


def validate_capture(files, total_nodes, state, time, quantity, live, *, builtin=None):
    rows, total = parse_field(files["native.txt"], files["field-ready.txt"], "node", quantity, state, time, [])
    require(total == total_nodes and all(r[3] is None for r in rows), "Unexpected nodal population or Part ID")
    native = {uid: value for _, _, uid, _, value in rows}
    require(len(rows) == len(native) and live.keys() == native.keys(), "Native and connected node IDs differ")
    for uid, value in native.items():
        require(math.isclose(value, live[uid], rel_tol=1e-6), f"Native result differs at node {uid}")
    if builtin is None:
        image = read_fringe(files["fringe.png"], quantity=quantity)
    else:
        from .fringe_window_image import read_fringe as window_image

        image = window_image(files["fringe.png"], quantity, builtin=builtin)
    check_image(image, time, live, native, quantity)
    return native, image


def run_frame(service, snapshot, output, exe, state, part_id, zoom, quantity, *, jobs,
              requested_time=None, expected_version=None, render_mode="headless"):
    private = render_mode == "private_desktop"
    builtin = window_field_id("node", quantity) if private else None
    require(render_mode == "headless" or (private and expected_version == "4.14.0.1" and builtin is not None),
            "Invalid node render mode or version")
    source = snapshot.plan.source
    work = service.settings.workspace
    overview = JobResult.model_validate(service.result_info(str(source), native_check=True))
    jobs["overview"] = overview.job_id
    state, time = resolve_frame(overview, state, requested_time, part_id)
    channel = CHANNELS[quantity]
    with reading_family(source, snapshot=snapshot) as reader:
        db = reader.open(state_array_filter=["timesteps", "node_" + channel,
                                            "element_shell_is_alive", "element_solid_is_alive"])
        header = db.header
        arrays = {str(getattr(k, "value", k)): v for k, v in db.arrays.items()}
        reference, elements = node_population(arrays, state, part_id, quantity)
        require(float(arrays["timesteps"][state-1]) == time, "Stored and native time differ")
        total_nodes = len(arrays["node_ids"])

    manifest = service.extract_d3plot_nodal(str(source), sorted(reference), channel, [state], "as_stored")
    jobs["reader"] = manifest.get("job_id")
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
    index = 3 if quantity == "disp_magnitude" else "xyz".index(quantity[-1])
    live = {uid: v[index] for uid, v in vectors.items()}
    low, high = min(live.values()), max(live.values())
    legend = legend_range(quantity, low, high)
    scl, commands = program(state, time, part_id, quantity, legend["display_min"], legend["display_max"],
                            zoom, builtin=builtin)
    job, files = submit_render(service, source, snapshot, output / "field.scl", scl, commands,
                               OUTPUTS, jobs, private=private)
    folder = files["native.txt"].parent
    version = verify_batch(folder, scl, commands, exe=exe, private_desktop=private, builtin=builtin)
    native, image = validate_capture(files, total_nodes, state, time, quantity, live, builtin=builtin)
    labels = None
    if expected_version is not None:
        require(version == expected_version, "Renderer version changed")
        confirm_staging(files["fringe.png"].parent, snapshot)
        if private:
            from .fringe_window_image import verify_titles as window_titles

            labels, checked = window_titles(header, files["fringe.png"], version, quantity, state, "node", scl,
                                             builtin=builtin)
        else:
            labels, checked = verify_titles(header, files["fringe.png"], version, quantity, state, "node", scl)
        require(checked == image, "Image changed during title verification")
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
                   scope=f"Unique user nodes referenced by live {elements['family']}s of one stored Part",
                   zoom=zoom, image=image, max_abs_error=max(abs(native[k]-live[k]) for k in live),
                   jobs=jobs, family="node", family_files=len(records), averaging="none",
                   mask=f"unique_nodes_of_live_{elements['family']}s", elements=elements,
                   native_rows=len(native), native_selector="0",
                   min=low, max=high, min_id=image["min_id"], max_id=image["max_id"],
                   legend=legend, extremum_ids=extrema_ids(image, live, native),
                   displacement_reference=metadata["displacement_reference"],
                   sha256={"nodes.csv": digest(csv_path), "nodal.csv": digest(vector_file),
                           **{k: digest(p) for k, p in files.items()}})
    if labels is not None:
        summary.update(titles=labels, requested_time=requested_time,
                       time_offset=None if requested_time is None else time - requested_time)
    return summary
