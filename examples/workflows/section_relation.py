"""Pair NODOUT node Y displacement with SECFORC section Y force through two MCP jobs.

Use a single trusted result directory containing nodout and secforc from one run.
The two components stay in their written bases. No coordinate transformation, work
integral, physical unit inference, solver, native code or macro is involved.
"""
from __future__ import annotations

import argparse
import asyncio
import bisect
import csv
import json
import math
import os
import sys
from fractions import Fraction
from html import escape
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows.force_history import ROOT, digest, read_component, require
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import root_guard

INPUTS = (("nodout", "y_displacement"), ("secforc", "y_force"))


def _grid(series):
    require(len(series) >= 2, "Need at least two samples per signal")
    for t, x in series:
        require(math.isfinite(t) and math.isfinite(x), "Non-finite time or value")
    times = [row[0] for row in series]
    for t0, t1 in zip(times, times[1:]):
        dt = t1 - t0
        require(math.isfinite(dt) and dt > 0, "Repeated, reversed or overflowing time interval")
        require(dt >= max(sys.float_info.min, 8*math.ulp(t0), 8*math.ulp(t1)), "Poor time resolution")
    return times


def _ratio(t, a, b, x, y, limit):
    """Use the decimal representations of the extracted samples for interval arithmetic."""
    left, right, at = (Fraction(str(v)) for v in (a, b, t))
    require(left < at < right and right-left <= Fraction(str(limit)), "Interpolation span exceeds maximum gap")
    u = (at-left)/(right-left)
    weight = float(u)
    require(0 < weight < 1 and 0 < 1-weight < 1 and
            t-a >= 8*max(math.ulp(t), math.ulp(a)) and b-t >= 8*max(math.ulp(t), math.ulp(b)),
            "Insufficient interpolation weight resolution")
    estimate = float((1-u)*Fraction(str(x)) + u*Fraction(str(y)))
    require(math.isfinite(estimate) and (x == y or min(x, y) < estimate < max(x, y)),
            "Insufficient interpolated displacement resolution")
    return weight, estimate


def _mode(alignment, max_gap):
    if alignment == "exact":
        require(max_gap is None, "Maximum gap is only meaningful for section-linear")
    else:
        require(alignment == "section-linear" and type(max_gap) in (int, float)
                and math.isfinite(max_gap) and max_gap > 0, "Set a positive finite maximum gap for section-linear")


def pair(nodes, sections, *, alignment="exact", max_gap=None):
    """Retain every section time, preserving acquisition order even when D reverses."""
    _mode(alignment, max_gap)
    nt, st = _grid(nodes), _grid(sections)
    if alignment == "exact":
        require(nt == st, "Unequal time grids. No automatic alignment or truncation.")
    require(nt[0] <= st[0] and st[-1] <= nt[-1], "Section times exceed nodal coverage. No extrapolation.")
    rows = []
    for t, force in sections:
        j = bisect.bisect_left(nt, t)
        if nt[j] == t:
            i, weight, value = j, 0.0, nodes[j][1]
        else:
            require(alignment == "section-linear" and j > 0, "Missing direct observation")
            i = j - 1
            weight, value = _ratio(t, nt[i], nt[j], nodes[i][1], nodes[j][1], max_gap)
        rows.append(dict(time=t, y_displacement=value, y_force=force,
                         method="exact" if i == j else "linear", left_time=nt[i], right_time=nt[j],
                         left_displacement=nodes[i][1], right_displacement=nodes[j][1], right_weight=weight))
    return rows


def _check_ids(node, section, ac_id):
    require(all(type(v) is int and 0 < v <= 2_147_483_647 for v in (node, section)), "Positive node and section IDs required")
    require(ac_id is None or (type(ac_id) is int and 0 <= ac_id <= 2_147_483_647), "Invalid section ac ID")


def _sources(folder):
    folder = folder.absolute()
    require(os.pathsep not in str(folder), "Use a single result root without a path-list separator")
    guard = root_guard((folder,))
    guard(folder)
    require(folder.resolve(strict=True) == folder and folder.is_dir(), "Use a plain result directory")
    paths = [folder / name for name, _ in INPUTS]
    signatures = []
    for source in paths:
        guard(source)
        require(source.is_file() and not source.is_symlink() and source.resolve(strict=True) == source,
                "Use plain ASCII files named nodout and secforc")
        with source.open("rb") as stream:
            intro = [stream.readline(4096).strip() for _ in range(2)]
        require(all(intro) and b"ls-dyna" in intro[1].lower(), "Expected LS-DYNA title and version records")
        signatures.append(intro)
    require(signatures[0] == signatures[1] and not paths[0].samefile(paths[1]), "Unexpected pair of result files")
    return {p.name: digest(p) for p in paths}


def _read(result, work, name, component, uid, digest_before, ac_id):
    values = read_component(result, work, name, uid, component, "as_stored", "as_stored", False)[None]
    data = result.data
    require(data["source_format"] == name and data["backend"] == "ls-dyna-ascii"
            and data["entity_count"] == 1 and not data["shards"] and data["repeated_times_dropped"] == 0,
            "Expected one unmerged ASCII series")
    if name == "nodout" or "source_sha256" in data:
        require(data.get("source_sha256") == digest_before, "Source digest changed")
    cols = data["stored_columns"]
    require(len(cols) == 1 and type(cols[0]) is int and cols[0] >= 0, "Wrong source column")
    report = dict(job_id=result.job_id, sha256=digest_before, csv_sha256=result.artifacts[0].sha256,
                  entity_id=uid, component=component, stored_column=cols[0], states=len(values),
                  first_time=values[0][0], last_time=values[-1][0], warnings=result.warnings)
    if name == "secforc":
        refs = data["entity_metadata"]["local_frame_reference"]
        require(cols[0] < len(refs), "Missing section coordinate record")
        ref = refs[cols[0]]["id"]
        require(ref == ac_id or (ac_id is None and ref == 0),
                f"Section ac ID is {ref}. A nonzero ID requires an explicit matching --ac-id.")
        report["ac_id"] = ref
    return values, report


async def analyse(call, folder, work, node, section, *, ac_id=None, alignment="exact", max_gap=None):
    _check_ids(node, section, ac_id)
    _mode(alignment, max_gap)
    before = _sources(folder)
    inputs, samples = {}, []
    for (name, component), uid in zip(INPUTS, (node, section), strict=True):
        result = await call(path=str(folder / name), database=name, component=component, entity_ids=[uid],
                            units="as_stored", time_units="as_stored", native_check=False)
        series, inputs[name] = _read(result, work, name, component, uid, before[name], ac_id)
        samples.append(series)
    require(inputs["nodout"]["job_id"] != inputs["secforc"]["job_id"], "Duplicate job ID")
    require(_sources(folder) == before, "Inputs changed during extraction")
    rows = pair(*samples, alignment=alignment, max_gap=max_gap)
    summary = dict(inputs=inputs, alignment=alignment, max_gap=max_gap, samples=len(rows),
                   interpolated=sum(row["method"] == "linear" for row in rows),
                   maximum_used_gap=max(row["right_time"]-row["left_time"] for row in rows),
                   units="as_stored", native=False, extrapolated=False,
                   scope="Recorded components only. Node and section bases may differ. Verify common run and units.",
                   axis="Section time. One row per section observation. No sorting by displacement.")
    return summary, rows


def _svg(summary, rows):
    def scale(name, start, span):
        values = [r[name] for r in rows]
        m = max(map(abs, values)) or 1.0
        lo, hi = min(values)/m, max(values)/m
        return [start + span * ((x/m-lo)/(hi-lo) if hi != lo else .5) for x in values], f"{min(values):.6g} .. {max(values):.6g}"

    xs, x_range = scale("y_displacement", 85, 740)
    ys, y_range = scale("y_force", 375, -275)
    points = " ".join(f"{x:.3f},{y:.3f}" for x, y in zip(xs, ys, strict=True))
    a = summary["inputs"]
    subtitle = (f'Node {a["nodout"]["entity_id"]} / section {a["secforc"]["entity_id"]} / '
                f'ac ID {a["secforc"]["ac_id"]} / {summary["interpolated"]} interpolated of {len(rows)}')
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 920 480" font-family="sans-serif">
<rect width="920" height="480" fill="white"/>
<text x="40" y="35" font-size="20">Section Y force vs node Y displacement, in time order</text>
<text x="40" y="62">{escape(subtitle)}</text>
<text x="40" y="88">Y force {y_range}</text>
<path d="M85,100 V375 H825" stroke="#536676" fill="none"/>
<polyline points="{points}" stroke="#126ba6" fill="none" stroke-width="2"/>
<circle cx="{xs[0]}" cy="{ys[0]}" r="4" fill="#24814b"/>
<circle cx="{xs[-1]}" cy="{ys[-1]}" r="4" fill="#c34f26"/>
<text x="40" y="415">Y displacement {x_range}. Green start, orange end.</text>
<text x="40" y="449">As stored. The two Y components may have different bases.</text>
</svg>"""


def publish(output, summary, rows):
    stage = output / "pending"
    stage.mkdir()
    a = summary["inputs"]
    ids = dict(node_id=a["nodout"]["entity_id"], section_id=a["secforc"]["entity_id"], ac_id=a["secforc"]["ac_id"])
    with (stage / "relation.csv").open("x", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[*ids, *rows[0]])
        writer.writeheader()
        writer.writerows({**ids, **row} for row in rows)
    (stage / "relation.svg").write_text(_svg(summary, rows), encoding="utf8", newline="\n")
    summary["sha256"] = {name: digest(stage / name) for name in ("relation.csv", "relation.svg")}
    (stage / "summary.json").write_text(json.dumps(summary, allow_nan=False, indent=2) + "\n", encoding="utf8")
    stage.rename(output / "report")


async def run(folder, output, node, section, *, profile="compact", ac_id=None, alignment="exact", max_gap=None):
    _check_ids(node, section, ac_id)
    require(profile in ("compact", "full"), "Expected compact or full MCP")
    _mode(alignment, max_gap)
    folder = folder.absolute()
    initial = _sources(folder)
    output = output.absolute()
    root_guard((output.parent,))(output)
    require(output == output.resolve() and not output.is_relative_to(folder), "Choose a new directory outside the input folder")
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    env = {k: v for k, v in os.environ.items() if not k.startswith("LSPP_")}
    env.update(LSPP_ALLOWED_ROOTS=str(folder), LSPP_TOOL_PROFILE=profile, LSPP_WORKSPACE=str(work),
               PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    host = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"], cwd=str(output), env=env)
    failure = None
    async with stdio_client(host) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()

        async def invoke(**kwargs):
            tool = "extract_database"
            if profile == "compact":
                kwargs = dict(operation=tool, arguments=kwargs, execution="direct")
                tool = "lspp_run_operation"
            response = await session.call_tool(tool, kwargs)
            require(not response.isError, "MCP could not extract the requested component")
            return JobResult.model_validate(response.structuredContent or json.loads(response.content[0].text))

        try:
            summary, rows = await analyse(invoke, folder, work, node, section, ac_id=ac_id,
                                          alignment=alignment, max_gap=max_gap)
        except ValueError as exc:
            failure = exc
    if failure is not None:
        raise failure
    require(_sources(folder) == initial, "Inputs changed before publication")
    summary["profile"] = profile
    publish(output, summary, rows)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("node", type=int)
    parser.add_argument("section", type=int)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ac-id", type=int, help="Expected printed SECFORC coordinate reference")
    parser.add_argument("--alignment", choices=("exact", "section-linear"), default="exact")
    parser.add_argument("--max-gap", type=float, help="Maximum interpolation interval in recorded time units")
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    request = parser.parse_args()
    try:
        asyncio.run(run(request.directory, request.output, request.node, request.section, ac_id=request.ac_id,
                        alignment=request.alignment, max_gap=request.max_gap, profile=request.profile))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(request.output / "report" / "summary.json")
