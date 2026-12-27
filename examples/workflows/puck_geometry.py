"""A05. Replay and verify the public MM012 solid-cylinder macro through MCP.

Preview is the default. The original file is supplied locally and never edited.
No solver is launched. The output has references to an undefined material and
section and is suitable for geometry inspection only.
"""

import argparse
import asyncio
import json
import re
from pathlib import Path

import numpy as np

from examples.workflows.cylinder_recipe import checked, sha, write_json
from examples.workflows.engineering_request import call, connect, require
from examples.workflows.macro_pick import digest
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.node_sets import NodeSets
from ls_prepost_mcp.native.versions import require_capability

URL = ("https://github.com/martinventer/musical-dollop/blob/"
       "debb36b87551a68fddee16a3d1194f9961d13756/TMP/MM012/MM012.msg.cfile")
ORIGINAL = "83617817cb6180408c97949e662eaf7181894e8014cb1487e82703e3251a1ae5"
LOCAL = "1109b63b64d4957f2f901f593d0143de2e2db3a1b3b96821391018f67b5fdac9"
PROGRAM = "788e0036fef080bacb183adb2262d23c16e9a0de3da0502a640fd3e519486276"
NAME = "puckgeombuilder.msg"
RADIUS, LENGTH, LAYERS = 0.01, 0.012, 25


def local_macro(raw):
    """Only two reviewed path substitutions, on exactly the published input."""
    require(len(raw) == 1070 and sha(raw) == ORIGINAL, "Expected the pinned MM012 file, including LF endings")
    source = raw.decode("ascii").replace("workingdirectory ./TMP/MM012/\n", "").replace(
        "save keyword ./TMP/MM012/MM012.k\n", "save keyword puck.k\n"
    )
    require(sha(source.encode("ascii")) == LOCAL, "Local macro digest changed")
    return source


def validate_mesh(nids, xyz, eids, pids, conn, ends):
    """Check geometry rather than requiring identical remeshing on different versions."""
    require(
        xyz.shape == (len(nids), 3) and conn.shape == (len(eids), 8) and len(eids) == len(pids)
        and 0 < len(nids) <= 100_000 and 0 < len(eids) <= 100_000
        and np.isfinite(xyz).all() and np.all(pids == 1), "Invalid geometry or Part ownership",
    )
    for ids in (nids, eids):
        require(np.min(ids) > 0 and np.unique(ids).size == len(ids), "Invalid or duplicate user IDs")
    require(np.array_equal(np.unique(conn), np.sort(nids)), "Unknown or unused nodes")
    require(len(np.unique(np.sort(conn, axis=1), axis=0)) == len(conn), "Duplicate solid connectivity")
    xs, planes, sizes = np.unique(xyz[:, 0], return_inverse=True, return_counts=True)
    require(
        xs.size == LAYERS + 1 and np.allclose(xs, np.linspace(0, LENGTH, LAYERS + 1), atol=1e-10, rtol=0)
        and np.all(sizes == sizes[0]), "Missing or uneven axial planes",
    )
    radial = np.hypot(xyz[:, 1], xyz[:, 2])
    require(abs(float(radial.max()) - RADIUS) <= 6e-8, "Unexpected radius")
    index = np.argsort(nids)
    corners = index[np.searchsorted(nids[index], conn)]
    axial = planes[corners]
    lower = axial.min(axis=1)
    require(
        np.all(axial.max(axis=1) == lower + 1)
        and np.all(np.bincount(lower, minlength=LAYERS) * LAYERS == len(eids)),
        "Elements must span one axial interval with equal counts per slice",
    )
    distinct = (np.diff(np.sort(conn, axis=1), axis=1) != 0).sum(axis=1) + 1
    require(np.isin(distinct, [6, 8]).all(), "Unexpected solid connectivity")
    # The original extrusion places three independent edges at the first corner
    # of both its bricks and its collapsed wedges. Reject a reversed orientation.
    edges = xyz[corners[:, [1, 3, 4]]] - xyz[corners[:, [0]]]
    require(np.all(np.linalg.det(edges) > 0), "Degenerate or inverted first corner")
    # Equal projected section coordinates on both faces, independent of node numbering.
    uv = np.ascontiguousarray(xyz[:, 1:], dtype="<f8")
    _, uv_ids = np.unique(uv, axis=0, return_inverse=True)
    faces = np.unique(np.column_stack((planes, uv_ids)), axis=0)
    require(len(faces) == len(nids) and np.unique(uv_ids).size == sizes[0], "Inconsistent section geometry")
    across = uv_ids[corners]
    # An axial slice may reorder solids, but it cannot change the cross-section mesh.
    footprint = np.sort(across, axis=1)
    face_keys = np.unique(np.column_stack((lower, footprint)), axis=0)
    require(len(face_keys) == len(conn) and len(np.unique(footprint, axis=0)) * LAYERS == len(conn),
            "Inconsistent extrusion connectivity")
    for offset in (0, 1):
        valid = axial == (lower + offset)[:, None]
        projected = np.sort(np.where(valid, across, -1), axis=1)
        counts = np.sum(np.diff(projected, axis=1) != 0, axis=1)
        require(np.all(counts * 2 == distinct), "Invalid end-face connectivity")
    for uv_id, layer in zip(across.T, axial.T, strict=True):
        require(np.any((across == uv_id[:, None]) & (axial != layer[:, None]), axis=1).all(),
                "Warped axial extrusion")
    require(set(ends) == {1, 2}, "Need exactly left and right node sets")
    hashes = {}
    for sid, x in ((1, 0.0), (2, LENGTH)):
        expected = np.sort(nids[np.abs(xyz[:, 0] - x) <= 0.0001])
        given = np.asarray(ends[sid], dtype="<i8")
        require(np.array_equal(given, expected), f"Incorrect node membership or order for set {sid}")
        hashes[str(sid)] = sha(given.tobytes())
    canonical = {"nodes": nids, "coordinates": xyz, "elements": eids, "parts": pids, "connectivity": conn}
    return dict(
        nodes=len(nids), solids=len(eids), wedges=int(np.sum(distinct == 6)), bricks=int(np.sum(distinct == 8)),
        axial_planes=len(xs), nodes_per_end=int(sizes[0]), length=float(xs[-1] - xs[0]),
        max_radius=float(radial.max()), end_set_sha256=hashes,
        array_sha256={k: sha(v.astype("<f8" if k == "coordinates" else "<i8").tobytes())
                      for k, v in canonical.items()},
    )


def geometry_report(path):
    with confined(root_guard((path.parent,))):
        deck = KeywordDeck.load(path, max_references=0)
        blocks = [b.name for b in deck.iter_blocks()]
        require(blocks[:1] == ["*KEYWORD"] and blocks[-1:] == ["*END"]
                and sorted(blocks[1:-1]) == [
                    "*ELEMENT_SOLID", "*NODE", "*PART", "*SET_NODE_LIST_TITLE", "*SET_NODE_LIST_TITLE"
                ], "Unexpected deck content")
        part, = deck.blocks("*PART")
        require([deck.get(part, k, row=1).value for k in ("pid", "secid", "mid")] == [1, 1, 1],
                "Unexpected Part links")
        sets = NodeSets(deck)
        require(not sets.unknown and set(sets.blocks) == {1, 2}, "Unidentified node set")
        for sid in (1, 2):
            require(sets.definition(sid).kind == "list" and
                    tuple(sets.resolve(sid)) == tuple(sets.definition(sid).operands), "Repeated set member")
        return validate_mesh(*geometry.nodes(deck), *geometry.elements(deck, "*ELEMENT_SOLID", 8),
                             {sid: sets.resolve(sid) for sid in (1, 2)})


def validate_job(job, work, executable, version):
    """Require matching native receipt and read back the exact declared file."""
    require(job.operation == "run_script" and job.status == "succeeded" and job.job_id
            and re.fullmatch("[a-f0-9]{32}", job.job_id)
            and job.backend == "lsprepost", "Native macro did not complete")
    folder = work / "jobs" / job.job_id
    require(folder.resolve(strict=True) == folder and folder.parent.parent == work, "Invalid job path")
    data = job.data
    require(data["language"] == "macro" and data["transport"] == "compiled_cfile"
            and data["context"] == "batch" and data["declared_contract_verified"] is True
            and data["bundle_sha256"] == PROGRAM and not data["native_echo"]["errors"]
            and not data["native_echo"]["decoding_lossy"], "Unexpected native execution")
    require(len(job.artifacts) == 1, "Expected one deck")
    artifact, = job.artifacts
    path = folder / "puck.k"
    require(artifact.kind == "keyword" and artifact.verification == "verified"
            and Path(artifact.path) == path == path.resolve(strict=True)
            and path.stat().st_size == artifact.size_bytes < 10_000_000 and digest(path) == artifact.sha256,
            "Invalid mesh artifact")
    record = json.loads((folder / "job.json").read_bytes())
    process = record["process"]
    require(record["status"] == "succeeded" and record["job_id"] == job.job_id
            and record["action"] == "execute_native_program" and Path(record["executable"]["path"]) == executable
            and process["graphics"] is False and "-nographics" in process["argv"]
            and process["returncode"] == 0 and process["timed_out"] is False
            and process["process_isolation"] == "windows_job"
            and process["capabilities"]["file_version"] == version, "Wrong process or incomplete launch")
    prepared = record["parameters"]["prepared_job_id"]
    require(isinstance(prepared, str) and re.fullmatch("[a-f0-9]{32}", prepared)
            and record["parameters"]["language"] == "cfile" and record["parameters"]["sha256"] == PROGRAM
            and record["data"]["bundle_sha256"] == PROGRAM, "Unexpected compiled program")
    plan_path = work / "jobs" / prepared / "job.json"
    require(plan_path.resolve(strict=True) == plan_path, "Invalid compiled program path")
    plan = json.loads(plan_path.read_bytes())
    require(plan["job_id"] == prepared and plan["action"] == "prepare_native_program"
            and plan["status"] == "prepared" and plan["data"]["sha256"] == PROGRAM
            and plan["data"]["native_macro"]["source_text_sha256"] == LOCAL
            and plan["data"]["native_macro"]["available_macros"] == [NAME], "Wrong source macro")
    report = geometry_report(path)
    require(data["counts"]["nodes"] == report["nodes"] and data["counts"]["elements"] == report["solids"]
            and digest(path) == artifact.sha256, "Native and independently read counts disagree")
    return dict(job=job.job_id, version=version, mesh_sha256=artifact.sha256, geometry=report,
                deck=str(path.relative_to(work.parent).as_posix()))


async def run(source, output, profile="compact", native_executable=None):
    require(profile in ("compact", "full"), "Unknown MCP profile")
    source, output = checked(source), checked(output, new=True)
    require(source.stat().st_size == 1070, "Unexpected MM012 length")
    code = local_macro(source.read_bytes())
    exe = None
    if native_executable is not None:
        exe = Path(native_executable).resolve(strict=True)
        version = require_capability(exe, "batch")["file_version"]
        binary = digest(exe)
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    spec = dict(language="macro", code=code, macro_name=NAME, outputs=[dict(name="puck.k", kind="keyword")])
    report = dict(profile=profile, url=URL, original_sha256=ORIGINAL, local_macro_sha256=LOCAL,
                  program_sha256=PROGRAM, status="prepared", executed=False, macro=NAME,
                  scope="Compiled batch geometry only. Section 1 and material 1 are referenced but undefined.")
    async with connect(work, profile, exe) as session:
        plan = await call(session, profile, "prepare_native_program", **spec)
        data = plan["data"]
        require(plan["status"] == "prepared" and plan["action"] == "prepare_native_program"
                and data["native_macro"]["available_macros"] == [NAME]
                and data["native_macro"]["source_text_sha256"] == LOCAL
                and data["outputs"] == spec["outputs"] and not data["dependencies"]
                and data["sha256"] == data["source_sha256"] == PROGRAM,
                "Unexpected native program")
        report.update(preview=plan["job_id"])
        if exe:
            require(digest(exe) == binary and digest(source) == ORIGINAL, "Inputs changed before execution")
            job = JobResult.model_validate(await call(session, profile, "run_script", **spec))
            report.update(validate_job(job, work, exe, version), status="succeeded", executed=True,
                          executable_sha256=binary)
            require(digest(exe) == binary, "Executable changed")
    require(digest(source) == ORIGINAL, "Source macro changed")
    write_json(output / "summary.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    parser.add_argument("--native-executable", type=Path)
    print(json.dumps(asyncio.run(run(**vars(parser.parse_args()))), indent=2, allow_nan=False))
