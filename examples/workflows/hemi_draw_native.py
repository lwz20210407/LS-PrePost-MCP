"""Q01/Q02. Check the original VTK hemi.draw family with two serial MCP run_script calls.

Without --execute this only prepares the requested state. --verify reads a prior run in place.
Neither mode starts a native process. All units are those of the original record.
"""

import argparse
import asyncio
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows import hemi_draw_source as raw
from examples.workflows import inventory_observation as probe
from examples.workflows.engineering_request import ROOT, call
from examples.workflows.hemi_draw_source import require
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.family import plan_family
from ls_prepost_mcp.fringe_image import compare, read_fringe
from ls_prepost_mcp.fringe_sampling import _table, match
from ls_prepost_mcp.fringe_validation import (
    OUTPUTS,
    artifact_paths,
    compare_rows,
    confirm_staging,
    digest,
    make_program,
    verify_batch,
)
from ls_prepost_mcp.gui_fringe import parse_field
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.native.versions import require_installation
from ls_prepost_mcp.native_results import STRESS_KEYS, field_script
from ls_prepost_mcp.program_bundle import identity

QUANTITY = "von_mises"
EXPECTED = {**OUTPUTS, "tensor.csv": "csv"}
OUTPUT = [dict(name=k, kind=v) for k, v in EXPECTED.items()]
PARAMS = {"channels": {}}


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def prepare(source, state, view):
    """Compute the display range independently, without using LS-PrePost or a translated file."""
    require(type(state) is int and 2 <= state <= 32, "Select a noninitial state from 2 to 32")
    data = raw.read_inputs(source)
    snapshot = plan_family(source / "hemi_draw.d3plot", guard=root_guard((source,))).capture()
    expected_inputs = {k: d for k, (_, d) in raw.INPUTS.items() if ".d3plot" in k}
    require({Path(r["path"]).name: r["sha256"] for r in snapshot.records} == expected_inputs,
            "Unrecognized original d3plot family")
    arrays = raw.raw_arrays(data)
    ids = raw.workpiece(data, arrays)
    time = float(arrays["timesteps"][state - 1])
    # The input check establishes that IDs 1..528 occupy the first 528 shell slots.
    stored = arrays["element_shell_stress"][state - 1, :len(ids)].astype(float)
    expected = dict(zip(ids, raw.mises(stored[:, 1]).tolist(), strict=True))
    lo, hi = min(ids, key=expected.get), max(ids, key=expected.get)
    require(expected[hi] > expected[lo], "A nonconstant part field is required")
    # This is only a candidate. Refuse an ambiguous match or any inexact tensor below.
    match(stored, stored[:, 1])
    tensor = field_script("shell", ids, [state], STRESS_KEYS, "INNER", "tensor.csv")
    field, commands = make_program(state, time, 1, expected[lo], expected[hi], view,
                                   family="shell", quantity=QUANTITY, stored_point=2, layer="inner")
    lines = commands.splitlines()
    require(lines[0] == nc.state(state) and nc.run_script("field.scl", "scl") in lines, "Unknown command sequence")
    lines.insert(1, nc.run_script("tensor.scl", "scl"))
    programs = {"field.scl": field, "tensor.scl": tensor}
    plan = dict(source=raw.SOURCE, original_sha256=expected_inputs, compatibility_copy=False,
                profile="compact", operation="run_script", state=state, time=time, view=view, part=1,
                ids=len(ids), units="as_stored", quantity=QUANTITY, candidate_layer="inner",
                candidate_point=2, minimum=dict(id=lo, value=expected[lo]), maximum=dict(id=hi, value=expected[hi]),
                commands="\n".join(lines), scripts={k: sha(v) for k, v in programs.items()}, inventory=sha(probe.SCRIPT))
    return plan, programs, snapshot, expected, stored, arrays


def inspect_field(folder, work, job, bundle, exe, conf):
    plan, programs, snap, expected, stored, _ = bundle
    files = artifact_paths(job, work, EXPECTED)
    require(job.operation == "run_script" and job.backend == "lsprepost"
            and job.data["counts"] == dict(nodes=1603, elements=1453, states=32)
            and job.data["rendered_source"] == plan["commands"]
            and json.loads((folder / "script-result.json").read_bytes()) == job.model_dump(mode="json"),
            "Unexpected native job or source")
    confirm_staging(folder, snap)
    manifest = json.loads((folder / "job.json").read_bytes())
    proc = manifest["process"]
    cfg = proc["configuration"]
    require(Path(cfg["source"]) == conf and cfg["source_sha256"] == digest(conf) and not cfg["source_modified"]
            and Path(cfg["directory"]) == folder / "native-config", "Unknown native configuration")
    contract = json.loads((folder / "contract.json").read_bytes())
    content = (folder / "program.cfile").read_bytes()
    dependencies = []
    for name, body in programs.items():
        source = conf.parents[1] / "inputs" / name
        require(source.resolve(strict=True) == source and source.read_bytes() == body.encode()
                and (folder / name).resolve(strict=True) == folder / name
                and (folder / name).read_bytes() == body.encode(), "Changed native dependency")
        dependencies.append(dict(name=name, source=str(source), size=len(body.encode()), sha256=sha(body)))
    require(contract["dependencies"] == dependencies and contract["outputs"] == OUTPUT
            and contract["language"] == "cfile" and contract["source_sha256"] == hashlib.sha256(content).hexdigest()
            and identity(content, contract) == contract["sha256"] == job.data["bundle_sha256"]
            == manifest["parameters"]["sha256"], "Unbound C-file program")
    version = verify_batch(folder, programs["field.scl"], plan["commands"], exe=exe)
    state, time = plan["state"], plan["time"]
    observed = _table(files["tensor.csv"], list(expected), state, time)
    proof = match(stored, observed)
    require(proof["point"] == 2 and np.array_equal(observed, stored[:, 1]), "Native tensor differs from point 2")
    rows, total = parse_field(files["native.csv"], files["field-ready.txt"], "shell", QUANTITY, state, time, [1])
    require(total == 1453 and len(rows) == 528, "Unexpected shell population")
    native, diff = compare_rows(rows, expected)
    labels = read_fringe(files["fringe.png"], QUANTITY)
    for values in (expected, native):
        require(not compare(labels, time=time, values=values, quantity=QUANTITY), "Unconfirmed image labels")
    return dict(job=job.job_id, version=version, point=proof, rows=len(rows), image=labels, max_abs_error=diff,
                files={k: digest(v) for k, v in files.items()}, bundle=contract["sha256"],
                pid=proc["pid"], graphics=proc["graphics"], returncode=proc["returncode"])


def verify(root, source, exe, config, bundle):
    """Read back both MCP replies and verify the unmodified PNG against two independent sources."""
    plan, _, snapshot, _, _, arrays = bundle
    conf, work = root / "config/lsppconf", root / "work"
    require(conf.resolve(strict=True) == conf and digest(conf) == digest(config), "Configuration source changed")
    snapshot.verify()
    field = JobResult.model_validate_json((root / "field.json").read_bytes())
    inventory = JobResult.model_validate_json((root / "inventory.json").read_bytes())
    require(field.job_id != inventory.job_id, "Expected distinct field and inventory jobs")
    checked = inspect_field(work / "jobs" / field.job_id, work, field, bundle, exe, conf)
    native, proof = probe.observe(inventory, work, exe, conf, snapshot, PARAMS)
    ids = arrays["element_shell_ids"].tolist()
    require((native["num_nodes"], native["num_elements"], native["num_states"], native["current_state"])
            == (1603, 1453, 32, 32) and np.array_equal(native["times"], arrays["timesteps"])
            and native["num_active"] == 1453 and sorted(native["active"]) == sorted(native["elements"]["shell"]["ids"]) == ids
            and [p["id"] for p in native["parts"]] == [1, 2, 3, 4, 5], "Inventory differs from raw records")
    require(proof["version"] == checked["version"] == require_installation(exe)["file_version"],
            "Different native builds")
    snapshot.verify()
    raw.read_inputs(source)
    return dict(plan=plan, field=checked, inventory=dict(proof, nodes=1603, active_shells=1453, times=native["times"],
                parts=native["parts"], current_state=32), executable=digest(exe), config=digest(config))


async def execute(root, source, exe, config, bundle):
    plan, programs, snapshot, *_ = bundle
    require_installation(exe)
    root.mkdir(parents=True, exist_ok=False)
    tmp, inputs = root / "tmp", root / "inputs"
    conf = root / "config/lsppconf"
    for p in (tmp, inputs, conf.parent):
        p.mkdir()
    conf.write_bytes(config.read_bytes())
    deps = []
    for name, body in programs.items():
        path = inputs / name
        path.write_bytes(body.encode())
        deps.append(dict(name=name, path=str(path), sha256=sha(body)))
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LSPP_", "LS_PREPOST_", "LSPREPOST_"))}
    env.update(LSPP_TOOL_PROFILE="compact", LSPP_ALLOWED_ROOTS=os.pathsep.join((str(source), str(inputs))),
               LSPP_CONFIG_SOURCE=str(conf), LSPP_EXECUTABLE=str(exe), LSPP_EXECUTABLES="{}",
               LSPP_WORKSPACE=str(root / "work"), PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))),
               TMP=str(tmp), TEMP=str(tmp))
    server = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                   cwd=str(root), env=env)
    requests = {"field": dict(language="cfile", code=plan["commands"], dependencies=deps, outputs=OUTPUT),
                "inventory": dict(language="python", code=probe.SCRIPT, outputs=probe.OUTPUTS, parameters=PARAMS)}
    async with stdio_client(server) as (rx, tx), ClientSession(rx, tx) as session:
        await session.initialize()
        for name, args in requests.items():
            snapshot.verify()
            response = await call(session, "compact", "run_script", model=str(source / "hemi_draw.d3plot"),
                                  file_type="d3plot", **args)
            with (root / f"{name}.json").open("x", encoding="utf8") as stream:
                json.dump(response, stream, allow_nan=False, indent=2)
            job = JobResult.model_validate(response)
            require(job.status == "succeeded", f"Native {name} failed in {job.job_id}: {job.error}")
            snapshot.verify()
            require(digest(conf) == digest(config), "Native configuration changed")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("--state", type=int, default=30)
    p.add_argument("--view", choices=("isometric", "right", "top", "front"), default="isometric")
    p.add_argument("--executable", type=Path)
    p.add_argument("--config", type=Path)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--execute", type=Path, metavar="NEW_DIR")
    mode.add_argument("--verify", type=Path, metavar="EXISTING_DIR")
    a = p.parse_args()
    source = a.source.resolve(strict=True)
    bundle = prepare(source, a.state, a.view)
    if not (a.execute or a.verify):
        return bundle[0]
    if not (a.executable and a.config):
        p.error("--executable and --config are required for execution or verification")
    exe, config = a.executable.resolve(strict=True), a.config.resolve(strict=True)
    root = (a.execute or a.verify).resolve()
    require(not root.is_relative_to(source), "Keep the output outside the source directory")
    if a.execute:
        asyncio.run(execute(root, source, exe, config, bundle))
    report = verify(root, source, exe, config, bundle)
    if a.execute:
        with (root / "summary.json").open("x", encoding="utf8") as stream:
            json.dump(report, stream, allow_nan=False, indent=2)
    return report


if __name__ == "__main__":
    print(json.dumps(main(), allow_nan=False, indent=2))
