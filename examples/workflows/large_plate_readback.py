"""Read the verified 207-layer Example 20 mesh through a raw save and a native export."""

import argparse
import asyncio
import hashlib
import json
import re
from pathlib import Path

import numpy as np

from examples.workflows import include_impact as impact
from examples.workflows import large_plate_mesh as plate
from examples.workflows.engineering_request import connect, require
from examples.workflows.fixture_roundtrip import reopen_export
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.native.versions import require_capability
from ls_prepost_mcp.service import Service

COPIES = 207
SPLIT = "b7445274a587d56861e50acaa2d6a74ffdb4b8ac89a8a26e4067a1e4e9b0d004"
EDITED = "c9c05d4609aaebfde23988e8caa014a5c0c31ac1f6fef75ad7800b42e25492a3"
EXPECTED = dict(expected_counts=dict(nodes=COPIES * plate.NN, elements=COPIES * plate.NE), expected_part_ids=[1, 2])


def regular(path, maximum):
    require(path.resolve(strict=True) == path and path.is_file() and path.stat().st_nlink == 1
            and 0 < path.stat().st_size <= maximum, "Expected a bounded unique file in the prepared directory")
    return path


def prepared(root, seed):
    receipt = json.loads(regular(root / "receipt.json", 1_000_000).read_bytes())
    jid = receipt["job_id"]
    path = regular(root / "case.k", 34_000_000)
    require(isinstance(jid, str) and re.fullmatch("[0-9a-f]{32}", jid)
            and receipt["seed_sha256"] == plate.SOURCE and receipt["source_sha256"] == plate.sha(path) == SPLIT
            and receipt["status"] == "succeeded" and receipt["verdict"] == "verified" and receipt["clash"] is False
            and receipt["copies"] == COPIES and receipt["operations"] == plate.operations(COPIES, False)
            and receipt["summaries"] == plate.expected_checks(seed, COPIES), "Unverified merge or renumber receipt")
    folder = root / "work" / "jobs" / jid
    job = json.loads(regular(folder / "job.json", 16_000_000).read_bytes())
    result = JobResult.model_validate(job["result"])
    require(result.operation == job["action"] == "mesh_ops" and result.job_id == job["job_id"] == jid
            and job["parameters"] == dict(model=str(path), edits=receipt["operations"])
            and result.status == job["status"] == "succeeded" and result.check_status == "passed"
            and result.data["summaries"] == receipt["summaries"] and not result.data["new_dangling"],
            "Unbound host mesh job")
    artifact, = result.artifacts
    edited = regular(folder / "deck" / "case.k", 34_000_000)
    require(Path(artifact.path) == Path(result.data["main"]) == edited and artifact.kind == "keyword"
            and artifact.verification == "verified" and Path(artifact.metadata["source"]) == path
            and artifact.size_bytes == edited.stat().st_size
            and receipt["edited_sha256"] == artifact.sha256 == plate.sha(edited) == EDITED,
            "Unverified edited mesh")
    return edited, dict(job_id=jid, receipt_sha256=plate.sha(root / "receipt.json"),
                        manifest_sha256=plate.sha(folder / "job.json"), summaries=receipt["summaries"])


def native_digests(seed, copies):
    """Reproduce the embedded reader's network-order SHA-256 inputs from the untouched seed."""
    xyz, owners, conn, _ = seed
    nn, ne = len(xyz), len(conn)
    bases = np.array([0] + [plate.SHIFT - 1 + i * nn for i in range(copies - 1)], dtype=np.int64)
    nodes = (bases[:, None] + np.arange(1, nn + 1)).astype(">i8")
    coords = np.tile(xyz, (copies, 1))
    coords[:, 2] = np.repeat(np.arange(copies), nn)
    eids = np.arange(1, ne * copies + 1)
    links = (bases[:, None, None] + conn).reshape(-1, 4)
    parts = np.tile(owners, copies)
    membership = hashlib.sha256()
    for pid in (1, 2):
        members = eids[parts == pid]
        membership.update(np.asarray([pid, len(members)], dtype=">i8").tobytes())
        membership.update(members.astype(">i8").tobytes())
    connectivity = hashlib.sha256()
    connectivity.update(b"shell" + len(eids).to_bytes(8, "big"))
    rows = np.column_stack((eids, np.full(len(eids), 4), links))
    connectivity.update(rows.astype(">i8").tobytes())
    connectivity.update(b"solid" + bytes(8) + b"beam" + bytes(8))
    return dict(node_ids=hashlib.sha256(nodes.tobytes()).hexdigest(),
                coordinates=hashlib.sha256(coords.T.astype(">f4").astype(">f8").tobytes()).hexdigest(),
                connectivity=connectivity.hexdigest(), part_membership=membership.hexdigest())


def verify_typed(service, path, seed, version):
    """Use the existing headless DataCenter mesh reader independently of the text export."""
    wanted = native_digests(seed, COPIES)
    parameters = {"verify_transformed_mesh": True}
    result = service._native("inspect_model", parameters, model=str(path))
    jid = result["job_id"]
    job = service.jobs.get(jid)
    require(job["action"] == result["action"] == "inspect_model" and job["parameters"] == parameters
            and job["status"] == result["status"] == "succeeded" and job["data"] == result["data"]
            and Path(job["input"]["path"]) == path and job["input"]["sha256"] == EDITED,
            "Unverified DataCenter job")
    proc, observed = job["process"], job["data"]
    require(proc["timed_out"] is proc["graphics"] is proc["configuration"]["source_modified"] is False
            and proc["returncode"] == 0 and not proc["diagnostics"] and "-nographics" in proc["argv"]
            and proc["capabilities"]["file_version"] == version and not observed["warnings"]
            and observed["counts"] == dict(EXPECTED["expected_counts"], states=1)
            and observed["part_ids"] == EXPECTED["expected_part_ids"] and observed["mesh_digest"] == wanted,
            "Native registry, reference coordinates, shell connectivity or part membership changed")
    return dict(job=jid, matched=True, mesh_digest=wanted, reference_coordinate_precision="binary32")


def projected_seed(original):
    """Decimal output observed in this fixture over the inclusive XY range [0, 10]."""
    require(np.isfinite(original).all() and np.all(original[:, 2] == 0.)
            and original.min() >= 0. and original.max() <= 10., "Seed outside the observed coordinate range")
    result = original.copy()
    for point in result:
        for k in (0, 1):
            value = float(np.float32(point[k]))
            point[k] = float(format(value, ".7f" if value < 1. else ".6f"))
    return result


def verify_arrays(seed, copies, nodes, points, ids, owners, conn, *, native=False):
    ni, ei = np.argsort(nodes), np.argsort(ids)
    nodes, points = nodes[ni], points[ni]
    ids, owners, conn = ids[ei], owners[ei], conn[ei]
    require(points.shape == (copies * plate.NN, 3) and np.isfinite(points).all(), "Incomplete coordinates")
    expected = projected_seed(seed[0]) if native else seed[0]
    plate.check_arrays(nodes, points, ids, owners, conn, (expected, *seed[1:]), copies, True)
    delta = np.abs(expected - seed[0])
    delta32 = expected.astype("<f4") != seed[0].astype("<f4")
    element_rows = np.column_stack((ids, owners, conn[:, :4])).astype("<i8")
    node_hash = hashlib.sha256(nodes.astype("<i8").tobytes())
    node_hash.update(points.astype("<f8").tobytes())
    return dict(nodes=len(nodes), shells=len(ids), checked_corners=4 * len(ids),
                max_coordinate_error=float(delta.max()), changed_coordinates=int(np.count_nonzero(delta)) * copies,
                changed_binary32_components=int(np.count_nonzero(delta32)) * copies,
                node_coordinates_sha256=node_hash.hexdigest(),
                shell_ownership_and_connectivity_sha256=hashlib.sha256(element_rows.tobytes()).hexdigest())


def readback(path, seed, *, native=False):
    with confined(root_guard((path.parent,))):
        deck = KeywordDeck.load(path, max_references=0)
        require(len(deck.files) == 1 and not deck.warnings and not deck.includes, "Unexpected deck diagnostics")
        result = verify_arrays(seed, COPIES, *geometry.nodes(deck),
                               *geometry.elements(deck, "*ELEMENT_SHELL", 8), native=native)
        refs = deck.references(True).summary()
        require(refs == dict(defined=dict(part=2, section=1, material=1, node=COPIES * plate.NN,
                                           shell=COPIES * plate.NE, node_set=1, shell_set=1),
                             dangling=0, duplicates=0, unverified_dangling=0, unverified_kinds=[], unchecked_blocks={}),
                "Incomplete reference coverage or changed inventory")
        parts = []
        for part in deck.blocks("*PART"):
            row, = deck.layout(part).rows
            parts.append(tuple(deck.get(part, key, row=row).value for key in ("pid", "secid", "mid")))
        require(sorted(parts) == [(1, 1, 1), (2, 1, 1)], "Changed part assignment")
        ns, = deck.blocks("*SET_NODE_LIST")
        es, = deck.blocks("*SET_SHELL_LIST")
        require(deck.get(ns, "sid").value == 101 and deck.members(ns) == [1, 500001, 816236, 817446]
                and deck.get(es, "sid").value == 102 and deck.members(es) == [1, 301392], "Changed set references")
        return dict(result, references=refs, node_set=deck.members(ns), shell_set=deck.members(es))


async def run(source, host, output, profile="compact", native_executable=None):
    source, host, output = map(impact._local, (source, host, output))
    require(profile in ("compact", "full") and not output.is_relative_to(source.parent)
            and not output.is_relative_to(host), "Use a separate output directory and a supported profile")
    exe = impact._local(native_executable) if native_executable else None
    caps = require_capability(exe, "batch") if exe else None
    seed = plate.inspect_seed(source)
    artifact, receipt = prepared(host, seed)
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    work.mkdir()
    staged = work / "case.k"
    with staged.open("xb") as f:
        f.write(artifact.read_bytes())
    require(plate.sha(staged) == EDITED, "Staged data differs")
    original = readback(staged, seed)
    require(original["max_coordinate_error"] == 0., "Changed host array")
    report = dict(profile=profile, seed_sha256=plate.SOURCE, input_sha256=SPLIT, edited_sha256=EDITED,
                  copies=COPIES, mesh_ops=receipt, host=original, native=None, solver_run=False)
    if exe:
        service = Service(Settings(work, exe))
        memory = verify_typed(service, staged, seed, caps["file_version"])
        async with connect(work, profile, exe) as session:
            out, proof = await reopen_export(service, session, profile, staged, caps, EXPECTED)
        exported = readback(out, seed, native=True)
        require(plate.sha(out) == proof["export_sha256"]
                and exported["shell_ownership_and_connectivity_sha256"] == original["shell_ownership_and_connectivity_sha256"],
                "Native output or shell connectivity changed")
        require(memory["job"] not in [*proof["native_jobs"], proof["export_job"]], "Duplicate readback jobs")
        report["native"] = dict(proof, export=exported, data_center=memory)
    require(plate.sha(source) == plate.SOURCE and plate.sha(staged) == EDITED
            and prepared(host, seed) == (artifact, receipt), "A prepared input changed during verification")
    report["status"] = "native_export_with_precision_change" if exe else "host_only"
    impact._write(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Original Example 20 keyword file")
    parser.add_argument("--host", type=Path, required=True, help="Existing large_plate_mesh --copies 207 output")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    parser.add_argument("--native-executable", type=Path, help="Opt in to raw save, reopen and native export")
    result = asyncio.run(run(**vars(parser.parse_args())))
    print(result["status"], result["host"]["shells"], "shells", result["profile"])


if __name__ == "__main__":
    main()
