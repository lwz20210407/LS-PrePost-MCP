"""Opt-in, serial shell registry pilot. See paired_shell_native.md for scope and limitations."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path

import numpy as np
import psutil

from examples.workflows import paired_part_inventory as paired
from examples.workflows import paired_shell_inventory as shells
from examples.workflows import paired_shell_probe as probe
from examples.workflows.engineering_request import call, require
from examples.workflows.inventory_readback import clock, reader, siblings
from examples.workflows.paired_mcp import opened
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.domain.results.time_validation import validate_d3plot_times
from ls_prepost_mcp.fringe_validation import digest
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.post_backend import selected_database
from ls_prepost_mcp.result_validity import reject_adaptive_family


def compare(observation, arrays, declarations, last, times, *, result):
    """Use only validated keyword ownership and heading provenance. Never join by title label or row."""
    native, titles, owners, faces = observation
    require(native["result"] is result, "Wrong native input kind")
    expected_titles = {pid: row["heading"].strip() for pid, row in declarations["parts"].items()}
    require({pid: text.strip() for pid, text in titles.items()} == expected_titles,
            "Native Part IDs or titles differ from keyword declarations")
    expected = {eid: part["pid"] for part in last["parts"]
                for eid in part["active_eids"] + part["deleted_eids"]}
    require(faces.keys() == expected.keys(), "Native shell EIDs differ")
    require(owners == expected, "Native shell Part membership differs")
    nodes, ids = arrays["node_ids"], arrays["element_shell_ids"]
    require(set(nodes.tolist()) == set(native["node_ids"]), "Native node IDs differ")
    order = lb._index(nodes, native["node_ids"], "node")
    xyz = arrays["node_coordinates"][order].astype(float)
    actual = np.array(native["coordinates"], dtype=float).T
    require(np.allclose(actual, xyz, rtol=1e-6, atol=0), "Native reference coordinates differ")
    eids = sorted(faces)
    order = lb._index(ids, eids, "shell")
    corners = nodes[arrays["element_shell_node_indexes"][order]]
    require(np.array_equal(corners, [faces[eid] for eid in eids]), "Ordered shell connectivity differs")
    table = np.column_stack((eids, [owners[eid] for eid in eids], corners)).astype("<i8")
    summary = dict(nodes=len(nodes), shells=len(ids), parts=len(titles), max_abs_coordinate_difference=float(
        np.max(np.abs(actual - xyz))), coordinate_rtol=1e-6, coordinate_atol=0,
        ownership_and_connectivity_sha256=hashlib.sha256(table.tobytes()).hexdigest())
    if result:
        validate_d3plot_times(native["times"])
        summary["clock"] = clock(times, native)
        active = {eid for row in last["parts"] for eid in row["active_eids"]}
        require(set(native["active"]) == active, "Native last-state active shell EIDs differ")
        summary.update(active=len(active), deleted=len(eids) - len(active), state=native["current_state"])
    return summary


def _processes(exe):
    return {(p.info["pid"], p.info["create_time"]) for p in psutil.process_iter(["pid", "name", "create_time"])
            if (p.info["name"] or "").casefold() == exe.name.casefold()}


def _install(native, exe):
    if exe is None:
        require(native is None, "Unexpected native configuration during dry run")
        return
    require(os.name == "nt" and native and native.version == probe.VERSION and native.exe_sha256 == probe.EXE
            and native.executable == exe.resolve(strict=True) and os.getenv("LSPP_CONFIG_SOURCE")
            and native.config == Path(os.environ["LSPP_CONFIG_SOURCE"]).resolve(strict=True),
            "Require explicit 4.13.0.1 pilot executable and LSPP_CONFIG_SOURCE")
    native.verify()


async def run(model, d3plot, output, *, profile="compact", native_executable=None):
    """Reader-only unless an explicit executable is supplied. Stop before the second job on any mismatch."""
    roots = tuple(Path(p) for p in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    guard = root_guard(roots or (model.absolute().parent, d3plot.absolute().parent))
    for path in (model, d3plot):
        guard(path.absolute())
    model, d3plot, output = model.resolve(strict=True), d3plot.resolve(strict=True), output.resolve()
    require(model != d3plot, "Two separate inputs required")
    if native_executable is not None:
        require(os.getenv("LSPP_CONFIG_SOURCE"), "Explicit LSPP_CONFIG_SOURCE required for native pilot")
    with confined(guard):
        deck = paired._load(model)
        declarations = shells.declarations(deck)
        family = plan_family(d3plot, guard).capture()
        reject_adaptive_family(d3plot)
        _, n, m, _, _, _ = shells.header(d3plot)
        require(max(n, m) <= probe.LIMIT and model.stat().st_size <= 32 * 1024**2,
                "Native shell pilot budget exceeded")
        nearby = siblings(d3plot.parent, guard)
    work = output / "work"
    report = dict(profile=profile, native_run=False, status="reader_only", keyword_sha256=declarations["sha256"],
                  family_sha256={Path(row["path"]).name: row["sha256"] for row in family.records},
                  scope="Explicit shell pair only. No solver material, section or native export verification.",
                  script_lf_sha256=hashlib.sha256(probe.SCRIPT.encode()).hexdigest())

    def verify():
        with confined(guard):
            guard(model)
            require(model.resolve(strict=True) == model and digest(model) == report["keyword_sha256"],
                    "Keyword changed")
            family.verify()
            require(siblings(d3plot.parent, guard) == nearby, "Result siblings changed")

    try:
        async with opened((model, d3plot), output, profile, native_executable) as (session, native):
            _install(native, native_executable)
            response = await call(session, profile, "result_info", path=str(d3plot), native_check=False)
            job = JobResult.model_validate(response)
            data = reader(job, work, family, nearby)
            paired._admit(job, data, family="shell")
            state = data["states"]
            with confined(guard), reading_family(d3plot, snapshot=family) as source:
                membership = shells.last_membership(data, source)
                db, mapping = selected_database(d3plot, [state], ["element_shell_is_alive"])
                require(mapping == {state: 0}, "Unexpected selected-state mapping")
                mesh, last = shells.register(deck, d3plot, db, data, declarations, membership)
            require(max(db.arrays["node_ids"].max(), db.arrays["element_shell_ids"].max()) <= 99999999,
                    "Pilot requires eight-column IDs")
            report.update(mesh=mesh, last_state=last, declarations=declarations, reader_status=job.status,
                          reader_job_id=job.job_id, reader_part_id_scope=data["part_id_scope"],
                          reader_title_mapping=data["part_title_mapping"],
                          unconfirmed_title_labels=sorted(r["id"] for r in data["parts"]))
            verify()
            if native is not None:
                receipts = {}
                used = {job.job_id}
                for name, result, path in (("keyword", False, model), ("result", True, d3plot)):
                    verify()
                    native.verify()
                    before = _processes(native.executable)
                    try:
                        response = await call(session, profile, "run_script", model=str(path),
                                              **probe.request(native.version, result))
                    finally:
                        require(not _processes(native.executable) - before, "New LS-PrePost process remains")
                        native.verify()
                        verify()
                    observation, proof = probe.observe(
                        JobResult.model_validate(response), work, native, model=None if result else model,
                        family=family if result else None)
                    ids = {proof["job_id"], proof["prepared"]}
                    require(len(ids) == 2 and used.isdisjoint(ids), "Reused shell job identity")
                    used.update(ids)
                    proof["comparison"] = compare(observation, db.arrays, declarations, last, data["times"],
                                                  result=result)
                    receipts[name] = proof
                for entry in receipts.values():
                    for filename, sha in entry["sha256"].items():
                        artifact = work / "jobs" / entry["job_id"] / filename
                        require(artifact.resolve(strict=True) == artifact and digest(artifact) == sha,
                                "Prior registry evidence changed")
                native.verify()
                report.update(native_run=True, status="compared", observations=receipts, version=native.version,
                              executable_sha256=native.exe_sha256, config_sha256=native.config_sha256)
            reader(job, work, family, nearby)
    finally:
        verify()
    atomic_json(output / "summary.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "d3plot", "output"):
        parser.add_argument(name, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--native-executable", type=Path)
    mode.add_argument("--dry-run", action="store_true")
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    args = vars(parser.parse_args())
    args.pop("dry_run")
    print(json.dumps(asyncio.run(run(**args)), allow_nan=False, indent=2))
