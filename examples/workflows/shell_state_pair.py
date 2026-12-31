"""Compare a shell stress point at two stored states, joining live rows by user ID via stdio MCP."""

import argparse
import asyncio
import csv
import json
import logging
import math
import os
import re
import sys
from pathlib import Path

import numpy as np
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows.engineering_request import ROOT, call, require
from examples.workflows.solid_fringe import artifact_paths, digest
from examples.workflows.tensor_sampling import lookup, reference
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.export import read_field
from ls_prepost_mcp.domain.results.family import plan_family, reading_family

COMPONENTS = ("sxx", "syy", "szz", "sxy", "syz", "szx")


class TitleWarnings(logging.Handler):
    """Keep the original log visible and record title decoding failure without copying the title."""

    failed = False

    def emit(self, record):
        message = self.format(record)
        if "UnicodeDecodeError" in message and "title" in message.lower():
            self.failed = True


def equivalent(rows):
    """Calculate von Mises directly from pairwise differences and the three physical shear components."""
    xx, yy, zz, xy, yz, zx = rows.T
    terms = [
        (xx - yy) / math.sqrt(2),
        (yy - zz) / math.sqrt(2),
        (zz - xx) / math.sqrt(2),
        math.sqrt(3) * xy,
        math.sqrt(3) * yz,
        math.sqrt(3) * zx,
    ]
    values = np.hypot.reduce(terms)
    require(np.isfinite(values).all(), "Nonfinite equivalent stress")
    return values


def pair(arrays, states, part_id, point, requested):
    require(
        len(states) == 2 and all(type(s) is int for s in states) and 1 <= states[0] < states[1],
        "Select two increasing 1-based states",
    )
    require(
        type(part_id) is int and part_id > 0 and type(point) is int and point > 0,
        "Positive user Part ID and stored point required",
    )
    frames = []
    for state in states:
        time, total, ids, stored = reference(arrays, "shell", state, part_id)
        require(point <= stored.shape[1], "Missing stored point")
        selected = lookup(ids, requested)
        tensors = stored[:, point - 1, :]
        owners = arrays["element_shell_part_indexes"]
        parts = arrays["part_ids"]
        codes = arrays["element_shell_is_alive"][state - 1, parts[owners] == part_id]
        frames.append(
            dict(
                state=state,
                time=time,
                total=total,
                ids=ids,
                tensors=tensors,
                points=stored.shape[1],
                values=equivalent(tensors),
                selected=selected,
                live_codes=np.unique(codes[codes != 0]).astype(int).tolist(),
            )
        )
    require(frames[1]["time"] > frames[0]["time"], "Expected distinct increasing stored times")
    return frames


def verify_rows(ids, alive, values, frame, quantity, suffix):
    """Compare each exact ID set even if the exported rows arrive in a different order."""
    expected = frame["ids"]
    require(
        ids.shape == expected.shape == alive.shape
        and ids.dtype.kind in "iu"
        and len(set(ids)) == len(ids)
        and set(ids) == set(expected)
        and alive.dtype.kind == "b"
        and alive.all(),
        "Wrong or duplicate ID, row loss or inactive element",
    )
    target = frame["tensors" if quantity == "stress" else "values"]
    require(values.shape == target.shape and np.isfinite(values).all(), "Wrong shape or nonfinite data")
    positions = {uid: i for i, uid in enumerate(ids)}
    observed = values[[positions[uid] for uid in expected]]
    if quantity == "stress":
        require(np.array_equal(observed, target), "Stored stress tensor differs")
    else:
        rtol = 5.1e-9 if suffix == ".csv" else 2e-12
        require(np.allclose(observed, target, rtol=rtol, atol=0), "Equivalent stress differs")


def audit(data, frame, paths, part_id, point, quantity):
    count = len(frame["ids"])
    mask, sampling = data["mask_policy"], data["sampling"]
    require(
        data["time"] == frame["time"]
        and data["state"] == frame["state"]
        and data["part_ids"] == [part_id]
        and data["family"] == "shell"
        and data["quantity"] == quantity
        and data["units"] == "as_stored"
        and mask["deletion_status"] == "stored"
        and mask["mode"] == "alive"
        and mask["rows"] == data["row_count"] == data["active_count"] == data["finite_count"] == count
        and mask["elements"] == frame["total"]
        and mask["excluded"] == frame["total"] - count
        and sampling["kind"] == "stored_point"
        and sampling["count"] == frame["points"]
        and sampling["index"] == point,
        "State, sample or mask metadata differs",
    )
    if quantity == "stress":
        require(
            tuple(data["components"]) == COMPONENTS
            and data["shape"] == [count, 6]
            and data["coordinate_system"] == "as stored"
            and data["state_index_base"] == 1,
            "Unexpected stress conventions",
        )
    else:
        verify_rows(
            np.array(data["ids"]), np.array(data["alive"]), np.array(data["values"]), frame, quantity, ""
        )
    for p in paths.values():
        result = read_field(p)
        meta = result["meta"]
        keys = (
            "time",
            "state",
            "part_ids",
            "family",
            "quantity",
            "units",
            "sampling",
            "mask_policy",
            "backend",
        )
        require(meta["rows"] == count and all(meta[k] == data[k] for k in keys), "Artifact metadata differs")
        if quantity == "stress":
            require(
                tuple(meta["components"]) == COMPONENTS
                and meta["coordinate_system"] == "as stored"
                and meta["state_index_base"] == 1,
                "Tensor axes or indexing differs",
            )
        verify_rows(result["ids"], result["alive"], result["values"], frame, quantity, p.suffix)


async def run(source, output, *, states, part_id, point, entity_ids, profile="compact"):
    require(profile in ("compact", "full"), "Unknown MCP profile")
    roots = tuple(Path(p) for p in os.environ.get("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    plan = plan_family(source, guard=root_guard(roots or (source.absolute().parent,)))
    snapshot = plan.capture()
    files = {Path(row["path"]).name: row["sha256"] for row in snapshot.records}
    source = source.resolve(strict=True)
    require(
        len(files) == len(snapshot.records)
        and all(re.fullmatch(re.escape(source.name) + r"\d*", name) for name in files),
        "Adaptive result family unsupported",
    )
    root_guard((output.absolute().parent,))(output)
    output = output.resolve()
    require(not output.is_relative_to(source.parent), "Choose a new directory outside the source family")
    warnings = TitleWarnings()
    logger = logging.getLogger("lasso.dyna.d3plot")
    logger.addHandler(warnings)
    try:
        with reading_family(source, snapshot=snapshot) as reader:
            db = reader.open(
                state_array_filter=["timesteps", "element_shell_stress", "element_shell_is_alive"]
            )
            arrays = {str(getattr(k, "value", k)): v for k, v in db.arrays.items()}
            frames = pair(arrays, states, part_id, point, entity_ids)
    finally:
        logger.removeHandler(warnings)
        warnings.close()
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
    opts = StdioServerParameters(
        command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"], cwd=str(output), env=env
    )
    jobs = []
    async with stdio_client(opts) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        for frame in frames:
            state = frame["state"]
            for quantity in ("stress", "von_mises"):
                snapshot.verify()
                result = JobResult.model_validate(
                    await call(
                        session,
                        profile,
                        "extract_field",
                        path=str(source),
                        family="shell",
                        quantity=quantity,
                        state=state,
                        mask="alive",
                        units="as_stored",
                        part_ids=[part_id],
                        output_format="both",
                        stored_point=point,
                        native_check=False,
                    )
                )
                stem = "stress" if quantity == "stress" else f"shell_von_mises_state_{state}"
                paths = artifact_paths(result, work, {stem + "." + fmt: fmt for fmt in ("csv", "npz")})
                audit(result.data, frame, paths, part_id, point, quantity)
                jobs.append(
                    dict(
                        state=state,
                        quantity=quantity,
                        job_id=result.job_id,
                        backend=result.data["backend"],
                        outputs={n: digest(p) for n, p in paths.items()},
                    )
                )
    snapshot.verify()
    require(
        len({job["job_id"] for job in jobs}) == 4 and not list(work.rglob("engine-result.json")),
        "Unexpected job reuse or native execution",
    )
    first, second = frames
    delta = output / "change.csv"
    with delta.open("x", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            ["element_id", "state_a", "state_b", "time_a", "time_b", "mises_a", "mises_b", "delta"]
        )
        for uid, i, j in zip(entity_ids, first["selected"], second["selected"], strict=True):
            a, b = float(first["values"][i]), float(second["values"][j])
            writer.writerow([uid, *states, first["time"], second["time"], a, b, b - a])
    summary = dict(
        profile=profile,
        part_id=part_id,
        stored_point=point,
        units="as_stored",
        sources=files,
        states=list(states),
        times=[r["time"] for r in frames],
        delta_time=second["time"] - first["time"],
        active=[len(r["ids"]) for r in frames],
        stored_alive_codes=[r["live_codes"] for r in frames],
        zero_tensors=[int(np.all(r["tensors"] == 0, axis=1).sum()) for r in frames],
        title_decode_warning_observed=warnings.failed,
        requested=len(entity_ids),
        jobs=jobs,
        change_sha256=digest(delta),
        native_executed=False,
    )
    with (output / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(summary, stream, indent=2, allow_nan=False)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--states", nargs=2, type=int, required=True)
    parser.add_argument("--part-id", type=int, required=True)
    parser.add_argument("--point", type=int, required=True)
    parser.add_argument("--entity-ids", nargs="+", type=int, required=True)
    parser.add_argument("--profile", choices=["compact", "full"], default="compact")
    parser.add_argument("--output", type=Path, required=True)
    print(json.dumps(asyncio.run(run(**vars(parser.parse_args()))), allow_nan=False))


if __name__ == "__main__":
    main()
