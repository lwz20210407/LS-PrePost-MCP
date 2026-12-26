"""A05. Replay one XYZ history block on a verified, node-ordered d3plot copy.

This is an explicit workaround for unsorted stored node IDs. The original model
and macro remain untouched. Only simple 32-bit shell/solid results that round-trip
byte-for-byte through LASSO 2.0.4 are accepted. Without --native-executable this
runs only host verification and an MCP preview. No Macro/Exec or solver.
"""

import argparse
import asyncio
import csv
import hashlib
import json
import math
import os
import re
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from examples.workflows import macro_history as mh
from examples.workflows.engineering_request import require
from examples.workflows.mcp_macro_replay import parameter_object
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.result_validity import reject_adaptive_family

NODAL = {"node_ids": 0, "node_coordinates": 0, "node_displacement": 1,
         "node_velocity": 1, "node_acceleration": 1}
CONNECTIVITY = {"element_shell_node_indexes": 4, "element_solid_node_indexes": 8}
UNMOVED = {"part_ids", "part_ids_unordered", "part_ids_cross_references", "timesteps"} | {
    f"element_{kind}_{field}" for kind in ("shell", "solid") for field in (
        "ids", "part_indexes", "stress", "is_alive", "effective_plastic_strain")
}


def family(path):
    roots = tuple(Path(r) for r in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if r)
    plan = plan_family(path, root_guard(roots or (path.parent,)))
    reject_adaptive_family(path)
    require(len(plan.paths) <= 100 and sum(p.stat().st_size for p in plan.paths) <= 64 * 1024**2,
            "This full-array reorder is limited to 100 files and 64 MiB")
    require(all(p.resolve(strict=True) == p for p in plan.paths), "Linked result files are unsupported")
    return plan.capture()


def hashes(snapshot):
    return {Path(r["path"]).name: r["sha256"] for r in snapshot.records}


def read(snapshot):
    with reading_family(snapshot.plan.source, snapshot=snapshot) as reader:
        return reader.open()


def inspect_layout(plot, ids):
    a = plot.arrays
    require(plot.header.wordsize == 4 and plot.header.has_numbering_section,
            "Need a 32-bit d3plot with stored user IDs")
    for name, values in a.items():
        if values.size:
            require(name in NODAL or name in CONNECTIVITY or name in UNMOVED, f"Unsupported array: {name}")
            require(values.dtype.kind in "iuf" and np.isfinite(values).all(), f"Invalid array: {name}")
    nodes = a["node_ids"]
    positions = lb._index(nodes, ids, "node")
    require(np.all(nodes <= 2_000_000_000) and np.any(nodes[1:] < nodes[:-1]),
            "Use macro_history directly for ordered IDs. Invalid or out-of-range IDs are unsupported")
    times = lb._times(a)
    require(len(times) > 0 and np.all(times[1:] > times[:-1]), "Expected strictly increasing state times")
    require(a["node_coordinates"].shape == (len(nodes), 3) and "node_displacement" in a,
            "Need reference and current coordinates")
    for name, axis in NODAL.items():
        if axis and name in a:
            require(a[name].shape == (len(times), len(nodes), 3), f"Unexpected shape: {name}")
    require(any(a[key].size for key in CONNECTIVITY), "Need shell or solid elements")
    for key, width in CONNECTIVITY.items():
        refs = a[key]
        require(refs.ndim == 2 and refs.shape[1] == width and refs.dtype.kind in "iu"
                and np.all((0 <= refs) & (refs < len(nodes))), f"Invalid connectivity: {key}")
    return dict(zip(ids, positions, strict=True))


def write_permutation(plot, order, folder):
    target = folder / "d3plot"
    folder.mkdir()
    inverse = np.argsort(order)
    for name, axis in NODAL.items():
        if name in plot.arrays:
            plot.arrays[name] = np.take(plot.arrays[name], order, axis=axis)
    for name in CONNECTIVITY:
        refs = plot.arrays[name]
        plot.arrays[name] = inverse[refs].astype(refs.dtype)
    plot.write_d3plot(str(target))
    return family(target)


def compare_arrays(original, ordered, order):
    require(original.keys() == ordered.keys(), "Round trip changed array inventory")
    for name, values in original.items():
        actual = ordered[name]
        require(values.shape == actual.shape and values.dtype == actual.dtype, f"Changed shape/type: {name}")
        if name in NODAL:
            values = np.take(values, order, axis=NODAL[name])
        elif name in CONNECTIVITY:
            # Check the actual user IDs at every corner, including repeated triangle nodes.
            values = original["node_ids"][values]
            actual = ordered["node_ids"][actual]
        require(np.array_equal(values, actual), f"Reordered d3plot mismatch: {name}")


def prepare(snapshot, ids, output):
    plot = read(snapshot)
    indices = inspect_layout(plot, ids)
    original = dict(plot.arrays)
    order = np.argsort(original["node_ids"])
    ordered = write_permutation(plot, order, output / "ordered")
    check = read(ordered)
    require(plot.header.raw_header == check.header.raw_header, "Header changed during reorder")
    compare_arrays(original, check.arrays, order)
    with TemporaryDirectory(dir=output, prefix="inverse-") as scratch:
        restored = write_permutation(check, np.argsort(order), Path(scratch) / "reverse")
        require(hashes(restored) == hashes(snapshot), "Reverse permutation did not restore every source byte")
    snapshot.verify()
    ordered.verify()
    return ordered, original, indices


def verify_coordinates(replay, result, curves, arrays, indices):
    """Read all exported states again against the original unsorted node rows."""
    path = replay / "coordinates.csv"
    require(path.resolve(strict=True) == path and mh.digest(path) == result["aggregate_sha256"],
            "Unexpected aggregate CSV")
    count = 0
    worst = 0.0
    with path.open(encoding="utf8", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        require(next(reader, None) == ["node_id", "axis", "state", "time", "coordinate"], "Bad aggregate header")
        for uid, axis in curves.values():
            expected = arrays["node_displacement"][:, indices[uid], "xyz".index(axis)]
            for state, (time, coordinate) in enumerate(zip(arrays["timesteps"], expected, strict=True), 1):
                row = next(reader, [])
                require(len(row) == 5 and row[:3] == [str(uid), axis, str(state)]
                        and float(row[3]) == float(time)
                        and math.isclose(float(row[4]), float(coordinate), rel_tol=3e-6, abs_tol=1e-8),
                        f"Original coordinate mismatch at node {uid}, axis {axis}, state {state}")
                worst = max(worst, abs(float(row[4]) - float(coordinate)))
                count += 1
        require(next(reader, None) is None, "Unexpected aggregate rows")
    require(mh.digest(path) == result["aggregate_sha256"], "Aggregate changed during readback")
    return dict(samples=count, max_abs_error=worst, sha256=result["aggregate_sha256"])


async def run(model, source, output, *, macro, parameters=None, profile="compact", native_executable=None):
    require(version("lasso-python") == "2.0.4", "Require the results extra with LASSO 2.0.4")
    model, source, output = mh.local(model), mh.local(source), mh.local(output, output=True)
    require(model.name == "d3plot" and not output.is_relative_to(model.parent),
            "Choose the d3plot main file and a fresh output outside the result directory")
    require(source.suffix.lower() == ".mac" and source.stat().st_size <= 65536, "Expected .mac up to 64 KiB")
    raw = source.read_bytes()
    params = {} if parameters is None else parameters
    rendered, meta, curves, _ = mh.plan(raw.decode("utf-8-sig").replace("\r\n", "\n"), macro, params)
    ids = sorted({uid for uid, _ in curves.values()})
    original = family(model)
    output.mkdir(parents=True, exist_ok=False)
    ordered, arrays, indices = prepare(original, ids, output)
    pinned = output / "input.mac"
    with pinned.open("xb") as stream:
        stream.write(raw)

    def unchanged():
        original.verify()
        ordered.verify()
        for path in (source, pinned):
            require(path.resolve(strict=True) == path and path.read_bytes() == raw, "Macro changed")

    unchanged()
    replay = output / "replay"
    result = await mh.run(ordered.plan.source, replay, source=pinned, macro=macro, parameters=params,
                          profile=profile, native_executable=native_executable)
    require(result["status"] == ("succeeded" if native_executable is not None else "prepared")
            and result["results"] == hashes(ordered) and result["source_sha256"] == hashlib.sha256(raw).hexdigest()
            and result["compiled_sha256"] == hashlib.sha256(rendered.encode()).hexdigest()
            and result["parameters"] == meta["parameters"] and result["profile"] == profile
            and result["requests"] == [dict(name=k, node=n, axis=a) for k, (n, a) in curves.items()],
            "Replay differs from the bound macro or verified copy")
    report = dict(status=result["status"], profile=profile, original=hashes(original), ordered=hashes(ordered),
                  reverse_byte_exact=True, arrays=sorted(arrays), source_sha256=result["source_sha256"],
                  compiled_sha256=result["compiled_sha256"], bundle_sha256=result["bundle_sha256"],
                  counts=result["counts"], requests=result["requests"], preview_job_id=result["preview_job_id"],
                  original_native_executed=False, native_macro_exec_verified=False, units="as_stored",
                  scope="Host-compiled XYZ history on a verified ordered copy only. No original-order execution.")
    if native_executable is not None:
        require(re.fullmatch("[0-9a-f]{32}", result["job_id"]), "Invalid native job ID")
        report.update(native_job_id=result["job_id"], version=result["version"],
                      coordinates=verify_coordinates(replay, result, curves, arrays, indices))
    unchanged()
    with (output / "summary.json").open("x", encoding="utf8") as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write("\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--macro", required=True)
    parser.add_argument("--parameters", type=parameter_object)
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--native-executable", type=Path)
    report = asyncio.run(run(**vars(parser.parse_args())))
    print(json.dumps({k: report[k] for k in ("status", "profile", "counts", "scope")}))
