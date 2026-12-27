"""Use an explicit keyword deck to label active solid stresses from a sequentially numbered d3plot.

Example: python -m examples.workflows.paired_inventory contact.k d3plot proof --state 16
Requires a fresh output directory outside both input directories. Runs two host-only MCP calls.
An unpaired result_info remains partial and Part filters stay disabled on the original file.
"""

import argparse
import asyncio
import csv
import json
import math
import os
import sys
from pathlib import Path

import numpy as np
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows.engineering_request import ROOT, call, require
from examples.workflows.paired_identify import checked_csv, mises
from examples.workflows.sequential_parts import register
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.domain.results.export import read_field
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.fringe_validation import digest
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.post_backend import selected_database
from ls_prepost_mcp.result_validity import reject_adaptive_family


def _manifest(work, job, family):
    path = work / "jobs" / job.job_id / "job.json"
    require(path.resolve(strict=True) == path, "Redirected job record")
    data = json.loads(path.read_bytes())
    wanted = {row["path"]: row["sha256"] for row in family.records}
    actual = data["inputs"]
    require(data["result"] == job.model_dump(mode="json") and len(actual) == len(wanted)
            and {i["path"]: i["sha256"] for i in actual} == wanted, "Unbound result family or job")


def _group(summary, owners, arrays, state, point, saved):
    ids = arrays["element_solid_ids"]
    codes = arrays["element_solid_is_alive"]
    values = arrays["element_solid_stress"]
    require(codes.shape == (1, len(ids)) and codes.dtype.kind in "iuf"
            and np.isfinite(codes).all() and np.equal(codes, np.floor(codes)).all() and (codes >= 0).all(),
            "Missing or invalid solid activity records")
    active = codes[0] != 0
    require(active.any() and values.ndim == 4 and values.shape[:2] == (1, len(ids))
            and values.shape[3] == 6 and 1 <= point <= values.shape[2], "No active stress population")
    reference = values[0, active, point-1, :]
    meta = saved["meta"]
    require(meta["family"] == "solid" and meta["quantity"] == "stress" and meta["components"] == list(lb.STRESS)
            and meta["state"] == state and meta["state_index_base"] == 1
            and meta["time"] == float(arrays["timesteps"][0]) and meta.get("part_ids") is None
            and meta["sampling"]["kind"] == "stored_point" and meta["sampling"]["index"] == point
            and meta["mask_policy"]["mode"] == "alive" and meta["mask_policy"]["deletion_status"] == "stored"
            and meta["units"] == "as_stored" and meta["coordinate_system"] == "as stored",
            "Unexpected stress metadata or implicit Part filter")
    require(np.array_equal(saved["ids"], ids[active]) and saved["alive"].all()
            and np.isfinite(reference).all() and np.array_equal(saved["values"], reference),
            "Unfiltered stress table differs from the active population")
    groups = {pid: dict(declared_pid=pid, keyword_title=title, active=0, deleted=0, max_von_mises=None)
              for pid, title in summary["titles"].items()}
    for eid in ids[~active].tolist():
        groups[owners[eid]]["deleted"] += 1
    for eid, stress in zip(saved["ids"].tolist(), saved["values"], strict=True):
        record = groups[owners[eid]]
        record["active"] += 1
        value = mises(stress)
        require(math.isfinite(value), "Non-finite equivalent stress")
        peak = record["max_von_mises"]
        if peak is None or value > peak["value"]:
            record["max_von_mises"] = dict(element_id=eid, value=value, equal_maxima=1)
        elif value == peak["value"]:
            peak["equal_maxima"] += 1
            peak["element_id"] = min(eid, peak["element_id"])
    return [groups[pid] for pid in sorted(groups)]


async def run(model: Path, d3plot: Path, output: Path, *, state=None, point=1, profile="compact"):
    """Derive ownership by complete mesh agreement. Do not edit either input or enable a global PID override."""
    require(profile in ("full", "compact"), "Select the full or compact profile")
    require(state is None or type(state) is int and state > 0, "Expected a positive 1-based state")
    require(type(point) is int and point > 0, "Expected a positive 1-based stored point")
    roots = tuple(Path(p) for p in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    parents = (model.absolute().parent, d3plot.absolute().parent)
    guard = root_guard(roots or parents)
    for path in (model, d3plot):
        guard(path.absolute())
    model, d3plot, output = model.resolve(strict=True), d3plot.resolve(strict=True), output.resolve()
    require(model != d3plot and all(not output.is_relative_to(p.parent) and os.pathsep not in str(p.parent)
                                   for p in (model, d3plot)), "Use an output directory away from both inputs")
    with confined(guard):
        with confined(root_guard((model.parent,))):
            deck = KeywordDeck.load(model, max_files=1, max_references=0)
        snapshot = plan_family(d3plot, guard).capture()
        reject_adaptive_family(d3plot)
    original = deck.main.original_sha256
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    env = dict(os.environ, LSPP_WORKSPACE=str(work), LSPP_TOOL_PROFILE=profile,
               LSPP_ALLOWED_ROOTS=os.pathsep.join(map(str, (model.parent, d3plot.parent))),
               PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    for key in ("LSPP_EXECUTABLE", "LSPP_EXECUTABLES"):
        env.pop(key, None)
    options = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                    cwd=str(output), env=env)
    async with stdio_client(options) as (rx, tx), ClientSession(rx, tx) as session:
        await session.initialize()
        first = await call(session, profile, "result_info", path=str(d3plot), native_check=False)
        info = JobResult.model_validate(first)
        raw = info.data
        require(info.operation == "result_info" and info.status == "partial" and not info.error
                and raw["part_id_scope"] == "unconfirmed_title_ids" and raw["part_title_mapping"] == "unconfirmed"
                and {c.name for c in info.checks if c.status == "missing"} == {"part_identity"}
                and set(raw["elements"]) == {"solid"} and all(p["title"] is None for p in raw["parts"]),
                "This workflow requires a solid result with unconfirmed title IDs only")
        _manifest(work, info, snapshot)
        require(0 < raw["elements"]["solid"]["count"] <= 1_000_000, "Solid count exceeds field export limits")
        if state is None:
            state = raw["states"]
        require(state <= raw["states"], "State exceeds the inventory")
        with confined(guard), reading_family(d3plot, snapshot=snapshot):
            db, mapping = selected_database(d3plot, [state], ["element_solid_is_alive", "element_solid_stress"])
            require(mapping == {state: 0} and db.header.has_element_deletion_data, "Stored deletion records required")
            model_info, owners = register(deck, d3plot, db)
        guard(model)
        require(model.resolve(strict=True) == model and model_info["solids"] == raw["elements"]["solid"]["count"]
                and len(model_info["titles"]) == len(raw["parts"]) and digest(model) == original,
                "Changed model, result entity or Part count")
        response = await call(session, profile, "extract_field", path=str(d3plot), family="solid", quantity="stress",
                              state=state, stored_point=point, units="as_stored", mask="alive",
                              output_format="csv", native_check=False)
        field = JobResult.model_validate(response)
    require(field.operation == "extract_field" and field.status == "succeeded" and field.data["part_ids"] is None,
            f"Unfiltered field extraction failed: {field.error}")
    _manifest(work, field, snapshot)
    csv_path = checked_csv(field, work)
    saved = read_field(csv_path)
    groups = _group(model_info, owners, db.arrays, state, point, saved)
    if state == raw["states"]:
        require(sum(row["deleted"] for row in groups) == raw["elements"]["solid"]["deleted_at_last_state"],
                "Grouped deletion count disagrees with the inventory")
    with confined(guard):
        snapshot.verify()
        guard(model)
        require(model.resolve(strict=True) == model and digest(model) == original, "Paired keyword changed")
    _manifest(work, info, snapshot)
    _manifest(work, field, snapshot)
    require(checked_csv(field, work) == csv_path, "Stress artifact changed")
    path = output / "solid-stress.csv"
    with path.open("x", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["element_id", "keyword_part_id", *lb.STRESS, "alive"])
        for uid, stress in zip(saved["ids"].tolist(), saved["values"].tolist(), strict=True):
            writer.writerow([uid, owners[uid], *stress, 1])
    report = dict(scope="Keyword Part IDs for this exact mesh pair only. Bare d3plot user IDs remain unconfirmed.",
                  keyword_sha256=original, family_sha256={Path(r["path"]).name: r["sha256"] for r in snapshot.records},
                  input_status=info.status, inventory_job=info.job_id, field_job=field.job_id, profile=profile,
                  nodes=model_info["nodes"], solids=model_info["solids"], sequential=model_info["sequential"],
                  state=state, stored_point=point, time=saved["meta"]["time"], units="as_stored",
                  parts=groups, csv=path.name, sha256=digest(path), raw_field_sha256=field.artifacts[0].sha256)
    atomic_json(output / "inventory.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("model", "d3plot", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--state", type=int)
    parser.add_argument("--point", type=int, default=1)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    print(json.dumps(asyncio.run(run(**vars(parser.parse_args()))), indent=2, ensure_ascii=False))
