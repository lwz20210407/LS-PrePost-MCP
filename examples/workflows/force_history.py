"""Q06. Extract one contact or section through MCP, then audit and integrate its forces."""

import argparse
import asyncio
import csv
import hashlib
import io
import json
import math
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.curves import integrate
from ls_prepost_mcp.domain.results.mpp_shards import SHARD, lasso_reads, shards

ROOT = Path(__file__).resolve().parents[2]
AXES = ("x_force", "y_force", "z_force")
IMPULSES = ("impulse_x", "impulse_y", "impulse_z")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def snapshot(source, binary):
    guard = root_guard((source.parent,))
    guard(source)
    files = [source]
    if binary:
        for candidate in source.parent.iterdir():
            guard(candidate)
        files = [part for shard in shards(source) for part in lasso_reads(shard)]
        require(source in files, "Input binout shard missing")
    return {path.name: digest(path) for path in files}


def read_component(result, work, database, uid, component, force_unit, time_unit, native):
    """Return (side -> [(time, value)]). Never rely on a side's position in a CSV."""
    require(result.operation == "extract_database" and result.status == "succeeded",
            f"{component} unavailable: {result.error}")
    data = result.data
    require((data["database"], data["component"], data["units"], data["time_units"]) ==
            (database, component, force_unit, time_unit), "Unexpected force quantity, database or units")
    contact = database == "rcforc"
    columns = ["entity_id", "side"] if contact else ["entity_id"]
    require(data["column_key"] == columns, "Missing or ambiguous entity/side identity")
    require(len(result.artifacts) == 1, "Expected one database CSV")
    artifact = result.artifacts[0]
    path = Path(artifact.path).resolve(strict=True)
    require(path.is_relative_to(work) and artifact.kind == "csv" and artifact.verification == "verified",
            "Expected verified data in the owned workspace")
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == artifact.sha256, "Database CSV changed")
    reader = csv.DictReader(io.StringIO(raw.decode("utf8"), newline=""))
    require(reader.fieldnames == ["time", *columns, component], "Wrong CSV header")
    series = {}
    for row in reader:
        require(None not in row and row["entity_id"] == str(uid), "Wrong entity or malformed row")
        if contact:
            require(row["side"] in ("0", "1"), "Invalid contact side")
        key = int(row["side"]) if contact else None
        t, y = float(row["time"]), float(row[component])
        values = series.setdefault(key, [])
        require(math.isfinite(t) and math.isfinite(y), "Nonfinite time or force")
        require(not values or t > values[-1][0], "Duplicate or decreasing time")
        values.append((t, y))
    require(series and data["ids"] == [uid] * len(series) and data["row_count"] == len(series) * data["state_count"]
            and all(len(values) == data["state_count"] for values in series.values()), "Incomplete force rows")
    if contact:
        sides = data["entity_metadata"]["side"]
        require({sides[i] for i in data["stored_columns"]} == set(series), "Contact metadata disagrees")
    if native:
        passed = {check.name for check in result.checks if check.status == "passed"}
        require({"native_force_agreement", "input_bytes_unchanged"} <= passed, "Native force comparison missing")
        checks = data["native_comparison"]["curves"]
        require(len(checks) == len(series) and {(c["entity_id"], c["side"], c["samples"]) for c in checks} ==
                {(uid, key, len(values)) for key, values in series.items()}, "Incomplete native comparison")
    return series


def assemble(components, force_unit, time_unit):
    """Require identical time grids across all components and all written sides."""
    first = components[AXES[0]]
    clock = [t for t, _ in next(iter(first.values()))]
    for values in components.values():
        require(values.keys() == first.keys(), "Stored side sets differ")
        for series in values.values():
            require([t for t, _ in series] == clock, "Force grids differ, no interpolation allowed")
    for side in first:
        vectors = {name: [v for _, v in series[side]] for name, series in components.items()}
        magnitude = [math.hypot(*xyz) for xyz in zip(*(vectors[k] for k in AXES), strict=True)]
        require(all(map(math.isfinite, magnitude)), "Resultant overflow")
        if "resultant_force" in vectors:
            require(vectors["resultant_force"] == magnitude, "MCP resultant disagrees with component CSVs")
        vectors["resultant_force"] = magnitude
        for axis, output in zip(AXES, IMPULSES, strict=True):
            if len(clock) == 1:
                vectors[output] = [None]
                continue
            integral = integrate(clock, vectors[axis], t_unit=time_unit, y_unit=force_unit)
            require(all(map(math.isfinite, integral.y)), "Impulse overflow")
            vectors[output] = integral.y.tolist()
        rows = [dict(time=t, **{k: v[i] for k, v in vectors.items()}) for i, t in enumerate(clock)]
        yield side, rows


async def analyse(call, source, work, database, uid, force_unit, time_unit, *, native=False):
    binary = bool(SHARD.fullmatch(source.name))
    require(database in ("rcforc", "secforc") and (binary or source.name == database), "Unsupported input name")
    require(type(uid) is int and uid > 0, "Select a positive stored entity ID")
    require(not (native and binary), "Native force comparison currently requires an ASCII input")
    before = snapshot(source, binary)
    summary = dict(database=database, entity_id=uid, inputs=before, force_unit=force_unit, time_unit=time_unit,
                   impulse_unit=f"{force_unit}*{time_unit}", native_check=native, jobs={}, warnings=[], series=[],
                   scope="Printed or stored axes, no conversion, no side summation, deletion validity unknown",
                   method="Euclidean norm per record. Signed trapezoidal integrals in the supplied axes from t0.")
    components = {}
    names = list(AXES)
    if not binary:
        names.append("resultant_force")
        if database == "secforc":
            names.append("force_magnitude")
    identity = None
    for name in names:
        check = native and name in AXES
        result = await call(path=str(source), database=database, entity_ids=[uid], units=force_unit,
                            time_units=time_unit, component=name, native_check=check)
        components[name] = read_component(result, work, database, uid, name, force_unit, time_unit, check)
        data = result.data
        meta = data["entity_metadata"]
        if name == "resultant_force":
            require(meta["derived_component"]["components"] == list(AXES), "Missing derived force metadata")
        current = (data["stored_columns"], data["shards"], data["merge"],
                   {k: v for k, v in meta.items() if k != "derived_component"})
        require(identity is None or identity == current, "Entity, frame or shard metadata changed")
        identity = current
        if not binary and database == "secforc":
            summary["local_frame_reference"] = meta["local_frame_reference"][data["stored_columns"][0]]
        summary["jobs"][name] = dict(job_id=result.job_id, sha256=result.artifacts[0].sha256,
                                     backend=result.backend, native_comparison=data.get("native_comparison"))
        summary["warnings"].extend(result.warnings)
        require(snapshot(source, binary) == before, "Force input family changed")
    summary["warnings"] = list(dict.fromkeys(summary["warnings"]))
    curves = []
    for side, rows in assemble(components, force_unit, time_unit):
        peak = max(rows, key=lambda row: row["resultant_force"])
        tag = f"side-{side}" if side is not None else "section"
        item = dict(side=side, samples=len(rows), first_time=rows[0]["time"], last_time=rows[-1]["time"],
                    peak=dict(time=peak["time"], value=peak["resultant_force"], xyz=[peak[k] for k in AXES]),
                    impulse_xyz=[rows[-1][k] for k in IMPULSES] if len(rows) > 1 else None,
                    csv=f"{database}-{uid}-{tag}.csv")
        if "force_magnitude" in peak:
            item["max_printed_difference"] = max(abs(r["resultant_force"] - r["force_magnitude"]) for r in rows)
        summary["series"].append(item)
        curves.append(rows)
    return summary, curves


def publish(folder, summary, curves):
    """Only expose the report directory after all comparisons and file writes succeed."""
    from examples.workflows.force_report import render_report

    stage = folder / "pending"
    stage.mkdir()
    for item, rows in zip(summary["series"], curves, strict=True):
        path = stage / item["csv"]
        with path.open("x", encoding="utf8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        item["sha256"] = digest(path)
    (stage / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf8")
    (stage / "index.html").write_text(render_report(summary, curves), encoding="utf8")
    stage.rename(folder / "report")


async def run(source, output, database, uid, force_unit="as_stored", time_unit="as_stored",
              profile="compact", executable=None):
    source = source.absolute()
    root_guard((source.parent,))(source)
    source = source.resolve(strict=True)
    output = output.resolve()
    require(not output.is_relative_to(source.parent), "Use a fresh output directory outside the result folder")
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    env = dict(os.environ, LSPP_WORKSPACE=str(work), LSPP_ALLOWED_ROOTS=str(source.parent),
               LSPP_TOOL_PROFILE=profile, PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    env.pop("LSPP_EXECUTABLE", None)
    if executable:
        env["LSPP_EXECUTABLE"] = str(executable.resolve(strict=True))
    host = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                 cwd=str(output), env=env)
    async with stdio_client(host) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()

        async def invoke(**arguments):
            tool = "extract_database"
            if profile == "compact":
                arguments = dict(operation=tool, arguments=arguments, execution="direct")
                tool = "lspp_run_operation"
            response = await session.call_tool(tool, arguments)
            require(not response.isError, f"MCP request failed: {str(response.content)[:350]}")
            return JobResult.model_validate(response.structuredContent or json.loads(response.content[0].text))

        summary, curves = await analyse(invoke, source, work, database, uid, force_unit, time_unit,
                                        native=executable is not None)
    summary["profile"] = profile
    publish(output, summary, curves)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("database", choices=["rcforc", "secforc"])
    parser.add_argument("entity_id", type=int)
    parser.add_argument("output", type=Path)
    parser.add_argument("--force-unit", default="as_stored")
    parser.add_argument("--time-unit", default="as_stored")
    parser.add_argument("--profile", choices=["compact", "full"], default="compact")
    parser.add_argument("--native-executable", type=Path, help="Opt in to headless ASCII XYZ comparisons")
    args = parser.parse_args()
    report = asyncio.run(run(args.source, args.output, args.database, args.entity_id, args.force_unit,
                             args.time_unit, args.profile, args.native_executable))
    print(args.output / "report/index.html")
    for item in report["series"]:
        print(item["csv"], item["peak"], item["impulse_xyz"])
