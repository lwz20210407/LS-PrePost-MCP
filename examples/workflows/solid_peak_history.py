"""Q01/Q04/Q05. Trace the peak triaxiality solid through the stored states via MCP."""

import argparse
import asyncio
import csv
import hashlib
import json
import math
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.family import plan_family

ROOT = Path(__file__).resolve().parents[2]


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _csv_rows(result, work):
    _require(len(result.artifacts) == 1, "Expected one CSV")
    artifact = result.artifacts[0]
    path = Path(artifact.path).resolve(strict=True)
    _require(path.is_relative_to(work) and artifact.kind == "csv" and artifact.verification == "verified",
             "Output is not a verified CSV in the job workspace")
    with path.open("rb") as stream:
        _require(hashlib.file_digest(stream, "sha256").hexdigest() == artifact.sha256, "CSV digest changed")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(line for line in stream if not line.startswith("#"))


def _peak(field, rows, state):
    data = field.data
    _require(data["state"] == state and data["mask_policy"]["deletion_status"] == "stored",
             "Missing stored deletion data or wrong state")
    maximum = data["extrema"]["max"]
    _require(maximum and maximum["state"] == state, "No finite maximum")
    ids, peak, largest = set(), None, -math.inf
    for row in rows:
        uid = int(row["id"])
        _require(uid not in ids and row["alive"] == "1", "Duplicate or deleted solid in field CSV")
        ids.add(uid)
        if row["value"]:
            value = float(row["value"])
            if math.isfinite(value):
                largest = max(largest, value)
                if uid == maximum["id"]:
                    peak = value
    _require(len(ids) == data["row_count"] == data["element_count"] - data["excluded_by_mask"],
             "Active row count mismatch")
    _require(peak == largest and math.isclose(peak, maximum["value"], rel_tol=1e-7),
             "Reported peak disagrees with field CSV")
    return maximum


async def trace(call, source, work, *, native=False, part_id=None):
    """Follow a user element ID. Only unconfirmed Part identity may be left unresolved."""
    _require(part_id is None or type(part_id) is int and part_id > 0, "Select a positive user Part ID")
    overview = await call("result_info", path=str(source), native_check=native)
    missing = {c.name for c in overview.checks if c.status in ("failed", "missing")}
    _require(overview.status == "succeeded" or (
        overview.status == "partial" and not overview.error and missing == {"part_identity"}
    ), f"Incomplete result inventory: {overview.error or missing}")
    data = overview.data
    selection = {}
    scope = "All active solids at the last stored state"
    if part_id is not None:
        _require(data["part_id_scope"] == "stored_user_ids" and "part_identity" not in missing,
                 "Stored user Part IDs required. Title IDs cannot identify a Part")
        _require(sum(type(p.get("id")) is int and p["id"] == part_id for p in data["parts"]) == 1,
                 "Part ID is absent or ambiguous in the result inventory")
        selection = {"part_ids": [part_id]}
        scope = f"Active solids in Part {part_id} at the last stored state"
    if native:
        _require(any(c.name == "backends_agree" and c.status == "passed" for c in overview.checks),
                 "Native time axis is unconfirmed")
    times = data["times"]
    _require(times and len(times) == data["states"] and data["state_index_base"] == 1,
             "This example requires the complete 1-based time axis")
    field = await call("extract_field", path=str(source), family="solid", state=len(times),
                       quantity="triaxiality", mask="alive", units="dimensionless", **selection)
    _require(field.status == "succeeded", f"Field extraction failed: {field.error}")
    parts = field.data.get("part_ids")
    _require(parts == selection.get("part_ids") and (parts is None or type(parts[0]) is int),
             "Unexpected field Part scope")
    maximum = _peak(field, _csv_rows(field, work), len(times))
    if native:
        _require(field.data["sampling"]["count"] == 1,
                 "Cannot equate a multi-point average to a native history layer")
    history = await call("extract_history", path=str(source), domain="solid", quantity="von_mises",
                         entity_ids=[maximum["id"]], units="as_stored", time_units="as_stored",
                         native_check=native)
    _require(history.status == "succeeded", f"History extraction failed: {history.error}")
    if native:
        _require(any(c.name == "native_histories_agree" and c.status == "passed" for c in history.checks),
                 "Missing native history check")
    rows = list(_csv_rows(history, work))
    _require(history.artifacts[0].metadata["entity_id"] == maximum["id"], "Wrong history entity")
    _require(len(rows) == len(times) and rows[-1]["alive"] == "1", "History incomplete or peak deleted")
    for row, time in zip(rows, times, strict=True):
        _require(math.isclose(float(row["time"]), time, rel_tol=1e-7), "History time mismatch")
        _require(row["alive"] in ("0", "1") and math.isfinite(float(row["value"])), "Invalid history row")
    return dict(scope=scope, **selection, inventory=overview.status,
                part_id_scope=data["part_id_scope"], states=len(times), final_time=times[-1],
                total_solids=field.data["element_count"], excluded_deleted=field.data["excluded_by_mask"],
                active_solids=field.data["row_count"], triaxiality_maximum=maximum,
                sampling=field.data["sampling"], field_backend=field.backend,
                history_quantity="von_mises", history_units="as_stored", time_units="as_stored",
                history_last_value=float(rows[-1]["value"]), history_samples=len(rows),
                history_backend=history.backend, clock_check=data.get("comparison"),
                history_check=history.data.get("native_comparison"),
                warnings=list(overview.warnings + field.warnings + history.warnings),
                jobs=[r.job_id for r in (overview, field, history)],
                csv=[dict(path=str(r.artifacts[0].path), sha256=r.artifacts[0].sha256) for r in (field, history)])


async def run(path, output, profile="compact", executable=None, *, part_id=None):
    guard = root_guard((path.absolute().parent,))
    plan = plan_family(path, guard=guard)
    source = path.resolve(strict=True)
    output = output.resolve()
    _require(not output.is_relative_to(source.parent), "Choose a fresh directory outside the result folder")
    snapshot = plan.capture()
    output.mkdir(parents=True, exist_ok=False)
    work = output / "jobs"
    env = dict(os.environ, LSPP_WORKSPACE=str(work), LSPP_ALLOWED_ROOTS=str(source.parent),
               LSPP_TOOL_PROFILE=profile, PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    env.pop("LSPP_EXECUTABLE", None)
    if executable:
        env["LSPP_EXECUTABLE"] = str(executable.resolve(strict=True))
    host = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                 cwd=str(output), env=env)
    async with stdio_client(host) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()

        async def invoke(name, **arguments):
            tool = name
            if profile == "compact":
                tool = "lspp_run_operation"
                arguments = dict(operation=name, arguments=arguments, execution="direct")
            response = await session.call_tool(tool, arguments)
            _require(not response.isError, f"{name} failed: {str(response.content)[:400]}")
            result = JobResult.model_validate(response.structuredContent or json.loads(response.content[0].text))
            _require(result.operation == name, "Unexpected MCP response")
            return result

        summary = await trace(invoke, source, work, native=executable is not None, part_id=part_id)
    snapshot.verify()
    summary.update(profile=profile, inputs=list(snapshot.records))
    (output / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("d3plot", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--profile", choices=["compact", "full"], default="compact")
    parser.add_argument("--part-id", type=int, help="Restrict all field counts and the peak to one stored user Part ID")
    parser.add_argument("--native-executable", type=Path, help="Opt in to headless time and history checks")
    args = parser.parse_args()
    print(asyncio.run(run(args.d3plot, args.output, args.profile, args.native_executable,
                          part_id=args.part_id))["triaxiality_maximum"])
