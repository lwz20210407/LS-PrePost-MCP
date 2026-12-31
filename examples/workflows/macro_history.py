"""A05. Verify XYZ position histories exported by a restricted LS-PrePost macro.

Use --nodes 3 9 --axes xz to create a reusable positions.mac or --source FILE.mac
--macro positions --parameters '{"N1":5}' to bind an existing block. The host compiles
one selected block to a cfile. No Macro/Exec, solver or GUI. Without --native-executable
only G03, Q05 and the command preview run. All paths are local. Results use stored units.
"""

import argparse
import asyncio
import csv
import hashlib
import json
import math
import os
import re
import shutil
from pathlib import Path, PureWindowsPath

import numpy as np

from examples.workflows import selector_states
from examples.workflows.engineering_request import call, connect, require
from examples.workflows.macro_pick import digest
from examples.workflows.mcp_macro_replay import parameter_object
from ls_prepost_mcp.core.contracts import JobResult, Selector
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.model.includes import is_network
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.native.versions import require_capability
from ls_prepost_mcp.native_macros import NAME, REFERENCE, compile_macro, parse_blocks, syntax_error
from ls_prepost_mcp.program_bundle import identity
from ls_prepost_mcp.programs import output_contract


def valid_node(value):
    return type(value) is int and 0 < value <= 2_000_000_000


def template(nodes, axes):
    require(
        isinstance(nodes, (list, tuple))
        and 1 <= len(nodes) <= 16
        and all(map(valid_node, nodes))
        and len(set(nodes)) == len(nodes),
        "Choose 1 to 16 unique positive node IDs",
    )
    require(
        isinstance(axes, str) and re.fullmatch("[xyz]{1,3}", axes) and len(set(axes)) == len(axes),
        "Choose distinct axes from xyz",
    )
    lines = ["*lsprepost macro command file", "*macro begin positions"]
    lines.extend(f"parameter N{i} {node}" for i, node in enumerate(nodes, 1))
    lines.append("genselect target node")
    for i in range(1, len(nodes) + 1):
        lines.append(f"genselect node add node &N{i}/0")
        for axis in axes:
            lines.extend(
                (
                    f"ntime {1 + 'xyz'.index(axis)}",
                    f'xyplot 1 savefile ms_csv "point{i}_{axis}.csv" 1 all',
                    "deletewin 1",
                )
            )
        lines.append("clearpick")
    return "\n".join([*lines, "*macro end", ""])


def plan(text, name, parameters):
    """Validate the complete compiled grammar and every job-local filename before any execution."""
    require(
        isinstance(text, str) and len(text) <= 65536 and re.fullmatch(r"[\t\n\r -~]+", text),
        "Expected a single ASCII macro file up to 64 KiB",
    )
    require(isinstance(name, str) and re.fullmatch(NAME, name), "Choose a simple macro name")
    require(
        isinstance(parameters, dict) and all(map(valid_node, parameters.values())),
        "Only positive integer node parameters are allowed",
    )
    blocks = parse_blocks(text)
    require(name in blocks, "No such macro")
    block = blocks[name]
    rendered, _, meta = compile_macro(text, parameters, name)
    require(not meta["pick_domains"], "Use literal node IDs without interactive picks")
    used = set()
    for n, raw in enumerate(block["lines"], block["first_line"] + 1):
        if "&" in raw:
            match = re.fullmatch(r"genselect node add node (\S+)/0", raw.strip())
            ref = REFERENCE.fullmatch(match[1]) if match else None
            if not ref or ref[3]:
                raise syntax_error(n, "Parameters must occupy the entire node ID")
            used.add(ref[1] or ref[2])
        if raw.strip().lower().startswith("parameter"):
            match = re.fullmatch(rf"parameter +({NAME}) +([1-9][0-9]{{0,9}})", raw.strip())
            if not match or not valid_node(int(match[2])):
                raise syntax_error(n, "Expected a positive integer node default")
    require(
        used == set(meta["parameters"]) and len({k.casefold() for k in used}) == len(used),
        "Each parameter must be a distinct, used node ID",
    )
    lines = rendered.splitlines()
    offset = block["first_line"] + 1
    index = 0

    def read(pattern):
        nonlocal index
        match = re.fullmatch(pattern, lines[index].strip()) if index < len(lines) else None
        if not match:
            raise syntax_error(offset + index, "Expected a node history command or a local CSV basename")
        index += 1
        return match

    for _ in meta["parameters"]:
        read(rf"parameter {NAME} [1-9][0-9]{{0,9}}")
    read("genselect target node")
    curves = {}
    seen = set()
    while index < len(lines):
        uid = int(read(r"genselect node add node ([1-9][0-9]{0,9})/0")[1])
        require(
            valid_node(uid) and uid not in seen and len(seen) < 16,
            "Duplicate or invalid node, or over 16 nodes",
        )
        seen.add(uid)
        axes = set()
        while index < len(lines) and lines[index].strip() != "clearpick":
            axis = "xyz"[int(read(r"ntime ([123])")[1]) - 1]
            filename = read(r'xyplot 1 savefile ms_csv "([A-Za-z0-9][A-Za-z0-9_-]{0,47}\.csv)" 1 all')[1]
            require(axis not in axes and filename not in curves, "Duplicate coordinate or output")
            curves[filename] = (uid, axis)
            axes.add(axis)
            read("deletewin 1")
        require(axes, "Missing node components")
        read("clearpick")
    require(curves, "No histories requested")
    # ms_csv uses two header rows and a trailing empty column. The native text
    # contract checks existence and identity. read_curve checks the complete table.
    outputs = output_contract([dict(name=f, kind="text") for f in curves])
    return rendered, meta, curves, outputs


def read_curve(path, uid, axis, version, times, positions):
    require(
        path.resolve(strict=True) == path
        and path.is_file()
        and path.stat().st_size <= 1024 + 256 * len(times),
        "Unexpected native CSV location or size",
    )
    title = "Nodal History" if version == "4.10" else ""
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, strict=True)

        def take():
            return [c.strip() for c in next(rows, [])]

        require(
            take() == [title, axis.upper() + "-coordinate"] and take() == ["Time", f"A{uid}", ""],
            f"Incorrect title, node or coordinate for {path.name}",
        )
        values = []
        for i, (t, x) in enumerate(zip(times, positions, strict=True), 1):
            row = take()
            require(len(row) == 3 and not row[-1], "Missing or malformed coordinate sample")
            time, value = map(float, row[:2])
            require(
                math.isfinite(time)
                and math.isfinite(value)
                and math.isclose(time, float(t), rel_tol=6e-11, abs_tol=0)
                and math.isclose(value, float(x), rel_tol=3e-6, abs_tol=1e-8),
                f"Incorrect time or coordinate for {path.name} at state {i}",
            )
            values.append(value)
        require(next(rows, None) is None, "Unexpected trailing coordinate samples")
    return values


def local(path, *, output=False):
    p = Path(path).absolute()
    require(
        not is_network(str(p))
        and not PureWindowsPath(str(p)).is_reserved()
        and ".." not in p.parts
        and all(":" not in item for item in p.parts[1:]),
        "Use local paths",
    )
    env = tuple(Path(root) for root in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if root)
    root_guard((p.parent,) if output else env or (p.parent,))(p)
    require(p.resolve() == p, "Links and reparse points are not accepted")
    if output:
        require(not os.path.lexists(p), "Use a new output directory")
    else:
        require(p.is_file(), "Use a regular file")
    return p


def stage(model, work):
    roots = tuple(Path(root) for root in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if root)
    source = plan_family(model, root_guard(roots or (model.parent,))).capture()
    folder = work / "input"
    folder.mkdir()
    for member in source.plan.paths:
        require(member.resolve(strict=True) == member, "Unexpected input link")
        target = folder / ("d3plot" + member.name[len(model.name) :])
        with member.open("rb") as src, target.open("xb") as dst:
            shutil.copyfileobj(src, dst)
    source.verify()
    snapshot = plan_family(folder / "d3plot", root_guard((folder,))).capture()
    require(
        [s["sha256"] for s in source.records] == [s["sha256"] for s in snapshot.records],
        "Staging changed results",
    )
    return source, snapshot


def reference(snapshot, ids):
    with reading_family(snapshot.plan.source, snapshot=snapshot):
        arrays = lb._arrays(snapshot.plan.source, ["timesteps", "node_displacement"])
    nodes = arrays["node_ids"]
    require(len(nodes) > 0 and np.all(nodes[1:] > nodes[:-1]), "Require strictly increasing stored node IDs")
    indices = lb._index(nodes, ids, "node")
    times = lb._times(arrays)
    require(
        len(times) > 0 and np.isfinite(times).all() and np.all(times[1:] > times[:-1]), "Invalid state times"
    )
    values = arrays.get("node_displacement")
    require(
        values is not None
        and values.shape == (len(times), len(nodes), 3)
        and np.isfinite(values[:, indices, :]).all(),
        "Missing or invalid current node positions",
    )
    return arrays, times, dict(zip(ids, indices, strict=True))


def verify_native(job, work, review, exe, snapshot, text, rendered, curves, arrays, times, indices):
    data = job.data
    require(
        job.operation == "run_script"
        and job.status == "succeeded"
        and not job.error
        and job.backend == "lsprepost"
        and re.fullmatch("[0-9a-f]{32}", job.job_id or "")
        and data["language"] == "macro"
        and data["context"] == "batch"
        and data["transport"] == "compiled_cfile"
        and data["requested_source"] == text
        and data["rendered_source"] == rendered
        and data["native_macro"]["name"] == review["macro"]
        and data["bundle_sha256"] == review["bundle_sha256"]
        and not data["native_echo"]["errors"]
        and not data["native_echo"]["decoding_lossy"]
        and all(data["counts"].get(k) == v for k, v in review["counts"].items()),
        f"Native execution not verified: {job.error}",
    )
    directory = work / "jobs" / job.job_id
    root_guard((work,))(directory)
    require(directory.resolve(strict=True) == directory, "Unexpected job directory")
    manifest = directory / "job.json"
    require(manifest.resolve(strict=True) == manifest, "Unexpected manifest path")
    raw = json.loads(manifest.read_bytes())
    proc = raw["process"]
    require(
        raw["job_id"] == job.job_id
        and raw["status"] == "succeeded"
        and raw["action"] == "execute_native_program"
        and Path(proc["argv"][0]) == exe
        and not proc["graphics"]
        and proc["argv"][1:] == ["c=" + str(directory / "commands.cfile"), "-nographics"]
        and proc["launch_mode"] == "c"
        and proc["cwd"] == str(directory)
        and not proc["diagnostics"]
        and proc["capabilities"]["version"] == review["version"]
        and proc["capabilities"]["version_source"] == "file_version_resource"
        and raw["parameters"]["sha256"] == review["bundle_sha256"]
        and proc["returncode"] == 0
        and not proc["timed_out"]
        and proc["pid"] > 0
        and digest(exe) == review["executable_sha256"]
        and not proc["configuration"]["source_modified"],
        "Unexpected native process or executable",
    )
    program = directory / "program.cfile"
    require(
        program.resolve(strict=True) == program and program.read_text(encoding="utf8") == rendered,
        "Unexpected staged command source",
    )
    for item in snapshot.records:
        staged = directory / Path(item["path"]).name
        require(
            staged.resolve(strict=True) == staged and digest(staged) == item["sha256"], "Native model changed"
        )
    require(
        len(job.artifacts) == len(curves) and {p.name for p in directory.glob("*.csv")} == set(curves),
        "Incomplete or unexpected native curves",
    )
    artifacts = {a.path: a for a in job.artifacts}
    verified = []
    for name, (uid, axis) in curves.items():
        path = directory / name
        item = artifacts.get(str(path))
        require(
            item
            and item.kind == "text"
            and item.verification == "verified"
            and path.resolve() == path
            and path.stat().st_size == item.size_bytes
            and digest(path) == item.sha256,
            "Native CSV identity failed",
        )
        expected = arrays["node_displacement"][:, indices[uid], "xyz".index(axis)]
        values = read_curve(path, uid, axis, review["version"], times, expected)
        require(digest(path) == item.sha256, "Curve changed during readback")
        verified.append(
            dict(
                node=uid,
                axis=axis,
                path=path.relative_to(work.parent).as_posix(),
                sha256=item.sha256,
                max_abs_error=float(max(abs(expected.astype(float) - values))),
                coordinates=values,
            )
        )
    return verified


async def run(
    model,
    output,
    *,
    nodes=None,
    axes=None,
    source=None,
    macro="positions",
    parameters=None,
    profile="compact",
    native_executable=None,
):
    require(profile in ("compact", "full"), "Unknown tool profile")
    params = {} if parameters is None else parameters
    output = local(output, output=True)
    model = local(model)
    if source is None:
        require(not params and macro == "positions", "Use --source for overrides")
        text = template(nodes, "xyz" if axes is None else axes)
        raw = text.encode("ascii")
    else:
        require(nodes is None and axes is None, "Choose either a .mac file or a generated template")
        source = local(source)
        require(
            source.suffix.lower() == ".mac" and source.stat().st_size <= 65536, "Use a .mac file up to 64 KiB"
        )
        raw = source.read_bytes()
        text = raw.decode("utf-8-sig").replace("\r\n", "\n")
    rendered, meta, curves, outputs = plan(text, macro, params)
    ids = sorted({uid for uid, _ in curves.values()})
    exe = None
    if native_executable is not None:
        exe = local(native_executable)
        version = require_capability(exe, "batch")
        require(
            version["version"] in ("4.10", "4.11", "4.12", "4.13")
            and version["version_source"] == "file_version_resource",
            "Unsupported native version",
        )
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    work.mkdir()
    source_copy = output / "positions.mac"
    with source_copy.open("xb") as f:
        f.write(raw)
    original, snapshot = stage(model, work)
    d3plot = snapshot.plan.source
    arrays, times, indices = reference(snapshot, ids)
    counts = dict(nodes=len(arrays["node_ids"]), states=len(times))

    def unchanged():
        original.verify()
        snapshot.verify()
        require(
            source_copy.resolve() == source_copy
            and source_copy.read_bytes() == raw
            and (source is None or (source.resolve() == source and source.read_bytes() == raw)),
            "Macro changed during verification",
        )
        if exe:
            require(exe.resolve() == exe and digest(exe) == review["executable_sha256"], "Executable changed")

    review = dict(
        profile=profile,
        status="prepared",
        macro=macro,
        parameters=meta["parameters"],
        counts=counts,
        source_sha256=hashlib.sha256(raw).hexdigest(),
        results={Path(r["path"]).name: r["sha256"] for r in snapshot.records},
        compiled_sha256=hashlib.sha256(rendered.encode()).hexdigest(),
        units="as_stored",
        requests=[dict(name=n, node=uid, axis=a) for n, (uid, a) in curves.items()],
        scope="Host-selected block compiled to cfile. Absolute coordinates, no native Macro/Exec.",
    )
    if exe:
        review.update(version=version["version"], executable_sha256=digest(exe))
    spec = dict(
        language="macro",
        code=text,
        macro_name=macro,
        parameters=params,
        outputs=outputs,
        expected_counts=counts,
    )
    async with connect(work, profile, exe) as session:
        selector = Selector(entity_type="node", predicate=dict(kind="ids", ids=ids))
        xyz = arrays["node_coordinates"][list(indices.values())]
        review["identification"] = await selector_states.identify(
            session, profile, d3plot, "d3plot", selector, ids, xyz
        )
        histories = {}
        for axis in "xyz":
            subset = sorted(uid for uid, key in curves.values() if key == axis)
            if subset:
                histories[axis] = await selector_states.history(
                    session, profile, d3plot, work, subset, arrays, axis
                )
        review["displacements"] = histories
        prepared = await call(session, profile, "prepare_native_program", **spec)
        data = prepared["data"]
        require(
            prepared["action"] == "prepare_native_program"
            and prepared["status"] == "prepared"
            and data["rendered_source"] == rendered
            and data["outputs"] == outputs
            and data["expected_counts"] == counts
            and data["native_macro"]["name"] == macro
            and data["native_macro"]["parameters"] == meta["parameters"]
            and data["native_macro"]["source_text_sha256"] == hashlib.sha256(text.encode()).hexdigest()
            and identity(rendered.encode(), data) == data["sha256"],
            "Unexpected macro preview",
        )
        review.update(bundle_sha256=data["sha256"], preview_job_id=prepared["job_id"])
        unchanged()
        if exe:
            job = JobResult.model_validate(
                await call(
                    session,
                    profile,
                    "run_script",
                    context="batch",
                    model=str(d3plot),
                    file_type="d3plot",
                    launch_mode="c",
                    **spec,
                )
            )
            verified = verify_native(
                job, work, review, exe, snapshot, text, rendered, curves, arrays, times, indices
            )
    unchanged()
    if exe:
        aggregate = output / "coordinates.csv"
        with aggregate.open("x", encoding="utf8", newline="") as fp:
            writer = csv.writer(fp)
            writer.writerow(["node_id", "axis", "state", "time", "coordinate"])
            for curve in verified:
                for i, (t, v) in enumerate(zip(times, curve.pop("coordinates"), strict=True), 1):
                    writer.writerow([curve["node"], curve["axis"], i, float(t), v])
        review.update(
            status="succeeded", job_id=job.job_id, coordinates=verified, aggregate_sha256=digest(aggregate)
        )
    with (output / "summary.json").open("x", encoding="utf8") as f:
        json.dump(review, f, indent=2, allow_nan=False)
        f.write("\n")
    return review


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--source", type=Path)
    group.add_argument("--nodes", type=int, nargs="+")
    parser.add_argument("--axes")
    parser.add_argument("--macro", default="positions")
    parser.add_argument("--parameters", type=parameter_object)
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    parser.add_argument("--native-executable", type=Path)
    report = asyncio.run(run(**vars(parser.parse_args())))
    print(json.dumps({k: report[k] for k in ("status", "profile", "counts", "bundle_sha256", "scope")}))
