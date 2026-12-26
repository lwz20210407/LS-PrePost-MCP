"""Preview an A05 node macro only when a saved G03 run proves one stable reference and deformed ID."""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import os
import re
from pathlib import Path

import numpy as np

from examples.workflows import mcp_macro_replay as replay
from examples.workflows import selector_states as states
from examples.workflows.engineering_request import require
from examples.workflows.macro_pick import digest, single_node
from ls_prepost_mcp.core.contracts import JobResult, Selector
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.domain.results.family import plan_family, reading_family


def unique_node(saved, state, expected_time):
    require(type(state) is int and state > 0 and type(saved["state"]) is int and saved["state"] == state
            and type(expected_time) in (float, int) and math.isfinite(expected_time)
            and type(saved["time"]) in (float, int) and saved["time"] == expected_time,
            "State or stored time differs from the requested observation")
    selector = Selector.model_validate(saved["selector"])
    require(selector.entity_type == "node" and selector.configuration == "reference"
            and selector.state is None and selector.validity == "all" and saved["units"] == "as_stored",
            "A reference node selector and stored units are required")
    ref, current = saved["reference_ids"], saved["deformed_ids"]
    require(all(isinstance(ids, list) and len(ids) == 1 and type(ids[0]) is int
                and 1 <= ids[0] <= 2_000_000_000 for ids in (ref, current))
            and ref == current and saved["entered"] == saved["left"] == [],
            "Pick requires the same unique node in both selections")
    return selector, ref[0]


def read_receipt(folder, record, action, inputs):
    uid = record["job_id"]
    require(isinstance(uid, str) and re.fullmatch("[a-f0-9]{32}", uid), "Invalid G03 job ID")
    path = folder / "work" / "jobs" / uid / "job.json"
    root_guard((folder,))(path)
    raw = replay.parameter_object(path.read_text(encoding="utf8"))
    job = JobResult.model_validate(raw["result"])
    require(uid == raw["job_id"] == job.job_id and action == raw["action"] == job.operation
            and raw["status"] == job.status and not job.error
            and len(raw["inputs"]) == len(inputs)
            and {item["path"]: item["sha256"] for item in raw["inputs"]} == inputs,
            "Job source or result identity differs")
    return raw["parameters"], job


def check_query(folder, saved, context, source, inputs, uid, xyz):
    record = saved["identification"][context]
    params, job = read_receipt(folder, record, "query_entities", inputs)
    keyword = context == "keyword"
    state = saved["state"] if context == "deformed" else None
    extra = dict(configuration="deformed", state=state) if state else {}
    expected = saved["selector"] if keyword else Selector(
        entity_type="node", predicate=dict(kind="ids", ids=[uid]), **extra).model_dump(mode="json")
    data = job.data
    require(params["path"] == str(source) and params["selector"] == expected
            and params["source_kind"] == data["source_kind"] == ("keyword" if keyword else "d3plot")
            and params["state"] == data["state"] == state and params["quantity"] is None
            and data["configuration"] == expected["configuration"] and data["validity"] == "all"
            and data["read_only"] and data["entity_type"] == "node" and data["count"] == 1
            and record["status"] == job.status and record["warnings"] == list(job.warnings)
            and any(c.name == "input_bytes_unchanged" and c.status == "passed" for c in job.checks),
            "Wrong selector, state or coordinate context")
    row, = data["entities"]
    require(type(row["entity_id"]) is int and row["entity_id"] == uid and row["entity_type"] == "node"
            and np.array_equal(row["coordinates"], xyz), "Recorded node or coordinates differ")
    if keyword:
        require(single_node(job.model_dump(mode="json")) == (job.job_id, uid), "Invalid reference job")
    else:
        allowed = {"Material user IDs are unavailable for one or more identified Parts; no numeric fallback was used",
                   "d3plot does not identify keyword material/section user IDs; no neighboring model was loaded"}
        require(job.backend == lb.backend() and job.status in ("partial", "succeeded")
                and set(job.warnings) <= allowed, "Unexpected binary result limitations")


def check_history(folder, saved, d3plot, inputs, uid, arrays, idx):
    row = saved["history"]
    params, job = read_receipt(folder, row, "extract_history", inputs)
    curve, = job.data["curves"]
    artifact, = job.artifacts
    item, = row["files"]
    axis = row["quantity"].removeprefix("displacement_")
    require(axis in ("x", "y", "z") and row["quantity"] == curve["quantity"] == "displacement_" + axis
            and params["path"] == str(d3plot) and job.status == "succeeded" and job.backend == lb.backend()
            and curve["domain"] == "node" and curve["entity_id"] == item["id"] == uid
            and curve["units"] == dict(time="as_stored", value="as_stored")
            and curve["samples"] == row["samples"] == saved["state_count"], "Wrong Q05 history")
    path = folder / "work" / "jobs" / job.job_id / f"node_{uid}_{row['quantity']}.csv"
    root_guard((folder,))(path)
    require(path.relative_to(folder).as_posix() == item["path"]
            and curve["artifact"] == artifact.path == str(path) and artifact.verification == "verified"
            and item["sha256"] == artifact.sha256 == digest(path), "History artifact differs")
    with path.open(encoding="utf8", newline="") as stream:
        reader = csv.reader(stream)
        require(next(reader) == ["time", "value"], "Unexpected Q05 columns")
        samples = np.asarray(list(reader), dtype=float)
    pos = "xyz".index(axis)
    disp = arrays["node_displacement"][:, idx, pos].astype(float) - arrays["node_coordinates"][idx, pos]
    require(np.array_equal(samples, np.column_stack([lb._times(arrays), disp])), "History samples differ")
    return dict(quantity=row["quantity"], value=float(disp[saved["state"]-1]), sha256=item["sha256"])


async def run(model: Path, d3plot: Path, report: Path, source: Path, macro: str,
              state: int, expected_time: float, output: Path, profile="compact"):
    require(profile in ("compact", "full"), "Unknown profile")
    roots = tuple(Path(x) for x in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if x)
    guard = root_guard(roots or (model.absolute().parent, d3plot.absolute().parent))
    for path in (model, d3plot):
        guard(path.absolute())
    model, d3plot, report, source = map(replay.checked_path, (model, d3plot, report, source))
    output = output.resolve()
    require(not output.exists(), "Use a new output directory")
    recorded = report.read_bytes()
    saved = replay.parameter_object(recorded.decode("utf-8-sig"))
    selector, uid = unique_node(saved, state, expected_time)
    checksum = digest(model)
    require(checksum == saved["model_sha256"] and saved["keyword_files"] == {model.name: checksum},
            "Expected the same single keyword file")
    require(source.suffix.lower() == ".mac" and source.stat().st_size <= 1024**2, "Expected a bounded macro")
    script_sha = digest(source)
    spec, *_ = replay.plan(source.read_text(encoding="utf-8-sig"), macro, {}, selector)
    with confined(guard):
        with confined(root_guard((model.parent,))):
            deck = KeywordDeck.load(model, max_files=1, max_references=0)
        require(not deck.includes and deck.main.original_sha256 == checksum, "A05 needs a flat model")
        identity = plan_family(d3plot, guard).capture()
        inputs = {f["path"]: f["sha256"] for f in identity.records}
        require(saved["results"] == {Path(p).name: h for p, h in inputs.items()}, "Result family differs")
        with reading_family(d3plot, snapshot=identity):
            arrays = lb._arrays(d3plot, ["timesteps", "node_displacement"])
        recomputed = states.selections(deck, arrays, selector, state)
    require(all(saved[k] == v for k, v in recomputed.items()), "Selection or result observation changed")
    nodes, xyz = geometry.nodes(deck)
    idx = int(lb._index(arrays["node_ids"], [uid], "node")[0])
    coordinates = dict(keyword=xyz[lb._index(nodes, [uid], "node")[0]].tolist(),
                       reference=arrays["node_coordinates"][idx].tolist(),
                       deformed=arrays["node_displacement"][state-1, idx].tolist())
    for context, coords in coordinates.items():
        path, files = (model, {str(model): checksum}) if context == "keyword" else (d3plot, inputs)
        check_query(report.parent, saved, context, path, files, uid, coords)
    history = check_history(report.parent, saved, d3plot, inputs, uid, arrays, idx)

    def unchanged():
        identity.verify()
        require(digest(model) == checksum and digest(source) == script_sha
                and report.read_bytes() == recorded, "Inputs changed during preview")

    unchanged()
    preview = await replay.run(model, source, macro, output / "preview",
                               selector=saved["selector"], profile=profile, native_executable=None)
    unchanged()
    require(preview["status"] == "prepared" and preview["selection_kind"] == "pick_node"
            and preview["model_sha256"] == checksum and preview["source_sha256"] == script_sha
            and preview["entity_id"] == uid and preview["expected_selection"] == [uid]
            and preview["parameters"][spec["key"]] == uid
            and set(preview["selector_jobs"]) == {spec["key"]}, "A05 reference pick differs")
    binding = dict(model_sha256=checksum, results=saved["results"], selection_sha256=replay.sha(recorded),
                   state=state, time=expected_time, units="as_stored", node_id=uid, coordinates=coordinates,
                   history=history, selector=saved["selector"], source_sha256=script_sha,
                   macro=macro, bundle_sha256=preview["bundle_sha256"])
    result = dict(status="prepared", profile=profile, state_binding=binding,
                  scope="Host preview only. A05 selects a keyword reference node. "
                        "No deformed model export, native execution or state-aware execution token.")
    with (output / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("model", "d3plot", "report", "source", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--macro", required=True)
    parser.add_argument("--state", type=int, required=True)
    parser.add_argument("--expected-time", type=float, required=True)
    parser.add_argument("--profile", choices=["compact", "full"], default="compact")
    print(json.dumps(asyncio.run(run(**vars(parser.parse_args()))), indent=2, allow_nan=False))
