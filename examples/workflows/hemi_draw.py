"""Hemispherical drawing, Q01/Q03/Q05/Q12 against original VTK records through MCP.

Example: python -m examples.workflows.hemi_draw hemi.draw new-report --profile compact
The original GLSTAT and both d3plot volumes remain read-only. Opt in with
--legacy-copy to read a separate LASSO-compatible working copy as well.
This client never starts LS-PrePost or a solver.
"""

import argparse
import asyncio
import csv
import json
import os
import re
import sys
from pathlib import Path

import numpy as np
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows import hemi_draw_source as raw
from examples.workflows.engineering_request import ROOT, call
from examples.workflows.hemi_draw_energy import verify_energy
from examples.workflows.hemi_draw_source import require
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.fringe_validation import artifact_paths, digest

UNITS = {"units": "as_stored", "time_units": "as_stored"}
FIELDS = {"von_mises": 30, "effective_plastic_strain": 31}
HISTORIES = {"node": (("displacement_y", "velocity_y"), [1, 7, 568]), "shell": (tuple(FIELDS), [13, 313, 391])}


def check_inventory(job, arrays):
    data = job.data
    shell = data["elements"]["shell"]
    require(job.status == "succeeded" and job.backend == "lasso" and data["state_index_base"] == 1
            and data["times"] == arrays["timesteps"].tolist() and data["states"] == 32
            and shell["count"] == 1453 and shell["deleted_at_last_state"] == shell["history_variables"] == 0
            and data["part_id_scope"] == "unavailable" and not data["parts"]
            and arrays.keys() <= set(data["variables"]), "Unexpected time, variable or part inventory")
    return dict(job=job.job_id, states=data["states"], shells=shell["count"], time_range=data["time_range"],
                part_id_scope=data["part_id_scope"], deleted_at_last_state=shell["deleted_at_last_state"])


def verify_field(job, work, quantity, state, arrays, ids):
    """Compare all stored shells, then find the extremum on the keyword-confirmed workpiece only."""
    name = f"shell_{quantity}_state_{state}.csv"
    path = artifact_paths(job, work, {name: "csv"})[name]
    record = job.data
    require(record["family"] == "shell" and record["state"] == state and record["quantity"] == quantity
            and record["time"] == arrays["timesteps"][state - 1] and record["units"] == "as_stored"
            and record["ids"] == arrays["element_shell_ids"].tolist() and record["alive"] == [True] * 1453
            and record["sampling"]["index"] == 2 and record["sampling"]["count"] == 3,
            "Unexpected point selection or live field population")
    reference = arrays[quantity][state - 1]
    require(np.allclose(record["values"], reference, rtol=1e-12, atol=0), "Stored field differs from the raw values")
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(line for line in stream if not line.startswith("#"))
        require(next(rows) == ["id", "value", "alive"], "Unexpected field CSV header")
        for row, uid, value in zip(rows, record["ids"], record["values"], strict=True):
            require(row == [str(uid), format(value, ".17g"), "1"], "Written field or alive mask differs")
    samples = dict(zip(record["ids"], record["values"], strict=True))
    low, high = min(ids, key=samples.get), max(ids, key=samples.get)
    return dict(job=job.job_id, csv=digest(path), state=state, quantity=quantity,
                time=record["time"], point=2, workpiece_count=len(ids),
                minimum=dict(id=low, value=samples[low]), maximum=dict(id=high, value=samples[high]))


def verify_history(job, work, domain, quantity, ids, arrays):
    names = {f"{domain}_{uid}_{quantity}.csv": "csv" for uid in ids}
    files = artifact_paths(job, work, names)
    traces = []
    for meta, uid in zip(job.data["curves"], ids, strict=True):
        stem = f"{domain}_{uid}_{quantity}.csv"
        path = files[stem]
        ids_key = "element_shell_ids" if domain == "shell" else "node_ids"
        col, = np.flatnonzero(arrays[ids_key] == uid)
        expected = arrays[quantity][:, col]
        require(meta["domain"] == domain and meta["quantity"] == quantity and meta["entity_id"] == uid
                and meta["samples"] == 32 and meta["stored_point"] == (2 if domain == "shell" else None)
                and meta["units"] == {"time": "as_stored", "value": "as_stored"} and Path(meta["artifact"]) == path,
                "Wrong time history metadata")
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            rows = csv.reader(stream)
            suffix = ["alive"] if domain == "shell" else []
            require(next(rows) == ["time", "value", *suffix], "Unexpected history CSV header")
            for row, t, value in zip(rows, arrays["timesteps"], expected, strict=True):
                require(len(row) == 2 + len(suffix) and float(row[0]) == float(t)
                        and np.isclose(float(row[1]), value, rtol=1e-12, atol=0)
                        and (not suffix or row[2] == "1"), "Time, value or deletion flag differs from the raw history")
        traces.append(dict(id=uid, csv=digest(path), final=float(expected[-1]), samples=len(expected)))
    return dict(job=job.job_id, domain=domain, quantity=quantity, traces=traces)


async def copied_results(invoke, output, work, data, arrays, ids):
    """Keep the compatibility run separate from every request using the original files."""
    from lasso.dyna import D3plot

    main = raw.copy_for_lasso(output / "compatibility", data)
    copied = D3plot(str(main)).arrays
    for key, expected in arrays.items():
        require(np.array_equal(copied[key], expected), f"LASSO differs from original raw array {key}")
    record = dict(header_byte_offset=44, original_value=0, copy_value=1, compared_arrays=sorted(arrays),
                  sha256={p.name: digest(p) for p in main.parent.iterdir()}, fields=[], histories=[])
    overview = await invoke("result_info", main)
    record["inventory"] = check_inventory(overview, arrays)
    arrays = dict(arrays, von_mises=raw.mises(arrays["element_shell_stress"][:, :, 1]),
                  effective_plastic_strain=arrays["element_shell_effective_plastic_strain"][:, :, 1],
                  displacement_y=arrays["node_displacement"][:, :, 1].astype(float) - arrays["node_coordinates"][:, 1],
                  velocity_y=arrays["node_velocity"][:, :, 1])
    for quantity, state in FIELDS.items():
        job = await invoke("extract_field", main, family="shell", quantity=quantity, state=state,
                           stored_point=2, units="as_stored")
        record["fields"].append(verify_field(job, work, quantity, state, arrays, ids))
    for domain, (quantities, selection) in HISTORIES.items():
        args = {"stored_point": 2} if domain == "shell" else {}
        for quantity in quantities:
            job = await invoke("extract_history", main, domain=domain, quantity=quantity, entity_ids=selection,
                               **UNITS, **args)
            record["histories"].append(verify_history(job, work, domain, quantity, selection, arrays))
    raw.check_copy(main, data)
    return record


async def run(source, output, profile="compact", legacy_copy=False):
    require(profile in ("compact", "full") and type(legacy_copy) is bool, "Invalid client options")
    roots = tuple(Path(p) for p in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    guard = root_guard(roots or (source.absolute(),))
    guard(source.absolute())
    source, output = source.resolve(strict=True), output.resolve()
    require(not output.is_relative_to(source) and os.pathsep not in str(source) + str(output),
            "Use a fresh local output directory outside the input folder")
    data = raw.read_inputs(source)
    arrays = raw.raw_arrays(data)
    ids = raw.workpiece(data, arrays)
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    allowed = [str(source)]
    if legacy_copy:
        allowed.append(str(output / "compatibility"))
    env = dict(os.environ, LSPP_TOOL_PROFILE=profile, LSPP_WORKSPACE=str(work), LSPP_EXECUTABLES="{}",
               LSPP_ALLOWED_ROOTS=os.pathsep.join(allowed), PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    for key in ("LSPP_EXECUTABLE", "LSPP_ENGINE_EXECUTABLE", "LSPP_CONFIG_SOURCE"):
        env.pop(key, None)
    config = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                   cwd=str(output), env=env)
    original = dict(sha256={name: d for name, (_, d) in raw.INPUTS.items()}, states=len(arrays["timesteps"]),
                    nodes=len(arrays["node_ids"]), shells=len(arrays["element_shell_ids"]),
                    keyword_nodes=1599, keyword_shells=1452, workpiece_shells=len(ids))
    report = dict(source=raw.SOURCE, profile=profile, original=original, native_run=False, compatibility_copy=None)
    jobs = set()
    async with stdio_client(config) as (rx, tx), ClientSession(rx, tx) as session:
        await session.initialize()

        async def invoke(operation, path, **args):
            response = await call(session, profile, operation, path=str(path), native_check=False, **args)
            result = JobResult.model_validate(response)
            require(result.operation == operation and re.fullmatch("[0-9a-f]{32}", result.job_id or "")
                    and result.job_id not in jobs, "Unexpected MCP job identity")
            jobs.add(result.job_id)
            manifest = work / "jobs" / result.job_id / "job.json"
            require(manifest.resolve(strict=True) == manifest and json.loads(manifest.read_bytes())["result"] == response,
                    "MCP response does not match its job manifest")
            return result

        info = await invoke("result_info", source / "hemi_draw.d3plot")
        if info.status == "failed":
            require(info.error == {"type": "RuntimeError", "message": "Invalid header entry ndim: 6240587481094"}
                    and not info.artifacts, "Unknown failure while reading the unmodified plot")
            original["result_info"] = dict(status=info.status, job=info.job_id, error=info.error)
        else:
            original["result_info"] = dict(status=info.status, **check_inventory(info, arrays))
        energy = await invoke("check_energy", source / "hemi_draw.glstat", input_format="ascii",
                              include_parts=False, **UNITS)
        original["energy"] = verify_energy(energy, work, data, arrays)
        if legacy_copy:
            report["compatibility_copy"] = await copied_results(invoke, output, work, data, arrays, ids)
    require(raw.read_inputs(source) == data, "Original input changed during the analysis")
    with (output / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(report, stream, allow_nan=False, indent=2)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    parser.add_argument("--legacy-copy", action="store_true", help="Create a separate compatibility copy for LASSO")
    print(json.dumps(asyncio.run(run(**vars(parser.parse_args()))), allow_nan=False, indent=2))
