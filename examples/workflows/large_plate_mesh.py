"""Scaling fixture derived from LS-DYNA Example 20. Mesh-only, no native process or solver."""

import argparse
import gc
import hashlib
import time
from pathlib import Path

import numpy as np
import psutil

from examples.workflows.include_impact import _local, _write
from examples.workflows.include_impact import _require as require
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.fields import format_value
from ls_prepost_mcp.service import Service

SOURCE = "106d96fa2564f8940dfd22a7ffc1d28c87ee1da983cf0c8930f6fd947bb52627"
NN, NE, SEAM = 1541, 1456, 25
SHIFT, DUPLICATE = 500_001, 1_000_001
HEADER = """*KEYWORD
*TITLE
Mesh array with intentionally split interfaces. No loads or solver case.
*PART
Region A
1,1,1
*PART
Region B
2,1,1
*SECTION_SHELL
1,16
1,1,1,1
*MAT_ELASTIC
1,1,100,0.3
"""


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def inspect_seed(path):
    require(
        path.is_file() and path.stat().st_size == 185248 and sha(path) == SOURCE,
        "Expected the registered Example 20",
    )
    with confined(root_guard((path.parent,))):
        deck = KeywordDeck.load(path, max_references=0)
        nodes, xyz = geometry.nodes(deck)
        ids, pids, conn = geometry.elements(deck, "*ELEMENT_SHELL", 8)
    require(
        np.array_equal(nodes, np.arange(1, NN + 1))
        and np.array_equal(ids, np.arange(1, NE + 1))
        and np.all(xyz[:, 2] == 0)
        and len(np.unique(xyz, axis=0)) == NN
        and np.all(conn[:, 4:] == 0)
        and np.all(np.diff(np.sort(conn[:, :4], axis=1), axis=1) > 0)
        and np.array_equal(np.unique(conn[:, :4]), nodes)
        and np.bincount(pids).tolist() == [0, 1024, 432],
        "Unexpected source mesh",
    )
    seam = np.intersect1d(conn[pids == 1, :4], conn[pids == 2, :4])
    require(len(seam) == SEAM, "Unexpected interface")
    return xyz, pids, conn[:, :4], seam


def generate(path, seed, copies):
    require(type(copies) is int and 2 <= copies <= 207, "Expected 2 to 207 layers")
    xyz, pids, conn, seam = seed
    xy = [
        "".join(format_value(float(v), 16, "float", symmetric=True)[0].rjust(16) for v in point[:2])
        for point in xyz
    ]
    duplicate_ids = np.arange(DUPLICATE, DUPLICATE + (copies - 1) * SEAM).reshape(-1, SEAM)
    with path.open("x", encoding="ascii", newline="\n") as stream:
        stream.write(HEADER + "*NODE\n")
        for layer in range(copies):
            for n, text in enumerate(xy, 1):
                stream.write(f"{layer * NN + n:8d}{text}{layer:16d}\n")
            if layer:
                for old, new in zip(seam, duplicate_ids[layer - 1], strict=True):
                    stream.write(f"{new:8d}{xy[old - 1]}{layer:16d}\n")
        stream.write("*ELEMENT_SHELL\n")
        for layer in range(copies):
            shifted = conn + layer * NN
            if layer:
                mapping = np.arange(1 + NN) + layer * NN
                mapping[seam] = duplicate_ids[layer - 1]
                shifted[pids == 2] = mapping[conn[pids == 2]]
            for idx, (pid, points) in enumerate(zip(pids, shifted, strict=True), 1):
                stream.write(f"{layer * NE + idx:8d}{pid:8d}" + "".join(f"{v:8d}" for v in points) + "\n")
        stream.write("*SET_NODE_LIST\n101\n")
        values = [int(seam[0]), int(duplicate_ids[0, 0]), int(duplicate_ids[-1, -1]), int(copies * NN)]
        stream.write("".join(f"{v:10d}" for v in values) + "\n")
        stream.write(f"*SET_SHELL_LIST\n102\n{1:10d}{copies * NE:10d}\n*END\n")


def operations(copies, clash=False):
    return [
        dict(op="merge_duplicate_nodes", tolerance=1e-8),
        dict(op="renumber", kind="node", first=NN + 1, last=copies * NN, start=1 if clash else SHIFT),
    ]


def expected_checks(seed, copies):
    _, pids, conn, seam = seed
    pairs = (copies - 1) * len(seam)
    references = (copies - 1) * int(np.isin(conn[pids == 2], seam).sum()) + 2
    return [
        dict(
            edit=0,
            op="merge_duplicate_nodes",
            merged=pairs,
            groups=pairs,
            max_distance=0.0,
            references_changed=references,
            collapsed_elements=0,
        ),
        dict(
            edit=1,
            op="renumber",
            kind="node",
            renumbered=(copies - 1) * NN,
            cells_changed=(copies - 1) * (NN + 4 * NE) + 3,
            blocks_changed=3,
        ),
    ]


def check_arrays(nodes, points, ids, pids, connectivity, seed, copies, edited):
    """Recompute the expected ID of every corner from its original Part and layer."""
    xyz, original_parts, original_conn, seam = seed
    node_count = copies * NN + (0 if edited else SEAM * (copies - 1))
    require(
        nodes.shape == (node_count,)
        and points.shape == (node_count, 3)
        and ids.shape == pids.shape == (copies * NE,)
        and connectivity.shape == (copies * NE, 8)
        and not connectivity[:, 4:].any(),
        "Unexpected mesh size or order",
    )
    start = 0
    for layer in range(copies):
        base = (SHIFT - 1 + (layer - 1) * NN) if edited and layer else layer * NN
        stop = start + NN
        require(
            np.array_equal(nodes[start:stop], np.arange(base + 1, base + NN + 1))
            and np.array_equal(points[start:stop, :2], xyz[:, :2])
            and np.all(points[start:stop, 2] == layer),
            "Node IDs or coordinates changed",
        )
        start = stop
        elements = slice(layer * NE, (layer + 1) * NE)
        require(
            np.array_equal(ids[elements], np.arange(layer * NE + 1, (layer + 1) * NE + 1))
            and np.array_equal(pids[elements], original_parts),
            "Element identity or ownership changed",
        )
        corners = original_conn + base
        if layer and not edited:
            stop = start + SEAM
            duplicate_start = DUPLICATE + (layer - 1) * SEAM
            require(
                np.array_equal(nodes[start:stop], np.arange(duplicate_start, duplicate_start + SEAM))
                and np.array_equal(points[start:stop, :2], xyz[seam - 1, :2])
                and np.all(points[start:stop, 2] == layer),
                "Duplicate nodes missing or misplaced",
            )
            start = stop
            for index, original in enumerate(seam):
                corners[(original_parts[:, None] == 2) & (original_conn == original)] = (
                    duplicate_start + index
                )
        require(np.array_equal(connectivity[elements, :4], corners), "Wrong shell connectivity")
    require(start == node_count, "Unverified node suffix")


def inspect_tree(path, seed, copies, edited):
    with confined(root_guard((path.parent,))):
        d = KeywordDeck.load(path, max_references=0)
        require(len(d.files) == 1 and not d.warnings and not d.includes, "Unexpected mesh inputs")
        n, xyz = geometry.nodes(d)
        e, pids, conn = geometry.elements(d, "*ELEMENT_SHELL", 8)
        check_arrays(n, xyz, e, pids, conn, seed, copies, edited)
        refs = d.references(True).summary()
        expected = dict(part=2, section=1, material=1, node=len(n), shell=len(e), node_set=1, shell_set=1)
        require(
            refs
            == dict(
                defined=expected,
                dangling=0,
                duplicates=0,
                unverified_dangling=0,
                unverified_kinds=[],
                unchecked_blocks={},
            ),
            "Incomplete reference coverage",
        )
        (node_set,) = d.blocks("*SET_NODE_LIST")
        (shell_set,) = d.blocks("*SET_SHELL_LIST")
        seam = seed[3]
        expected_nodes = (
            [
                int(seam[0]),
                SHIFT + int(seam[0]) - 1,
                SHIFT + (copies - 2) * NN + int(seam[-1]) - 1,
                SHIFT + (copies - 1) * NN - 1,
            ]
            if edited
            else [int(seam[0]), DUPLICATE, DUPLICATE + (copies - 1) * SEAM - 1, copies * NN]
        )
        require(
            d.members(node_set) == expected_nodes and d.members(shell_set) == [1, copies * NE],
            "Stale set references",
        )
        for position, part in enumerate(d.blocks("*PART"), 1):
            require(
                list(d.layout(part).rows) == [position]
                and all(d.get(part, k, row=position).value == 1 for k in ("secid", "mid")),
                "Part references changed",
            )
        return dict(references=refs, node_set=expected_nodes, shell_set=[1, copies * NE])


def snap():
    mi = psutil.Process().memory_info()
    return dict(
        rss=mi.rss, peak_rss=getattr(mi, "peak_wset", None), peak_commit=getattr(mi, "peak_pagefile", None)
    )


def validate_result(work, path, result, seed, copies, clash):
    job = work / "jobs" / result.job_id
    require(
        result.operation == "mesh_ops" and result.backend == "keyword-engine" and not result.warnings,
        "Expected a host keyword operation without warnings",
    )
    if clash:
        require(
            result.status == "failed"
            and not result.artifacts
            and result.data.get("failed_edit") == 1
            and result.data.get("applied_before_failure") == 3
            and "New node IDs already in use" in (result.error or {}).get("message", "")
            and not (job / "deck").exists(),
            "Expected an atomic rejection of ID collisions",
        )
        return {"verdict": "expected_collision", "failed_edit": 1, "applied_before_failure": 3}
    require(
        result.status == "succeeded" and result.check_status == "passed" and not result.error,
        f"Mesh operation failed: {result.error}",
    )
    require(
        result.data["summaries"] == expected_checks(seed, copies)
        and not result.data["new_dangling"]
        and result.data["modified_files"] == [str(path)]
        and all(c["exact"] is True and c["file"] == str(path) for c in result.data["changes"]),
        "Wrong edit totals, new references or inexact changes",
    )
    (artifact,) = result.artifacts
    target = job / "deck" / path.name
    require(
        Path(result.data["main"]) == Path(artifact.path) == target == target.resolve(strict=True)
        and not target.samefile(path)
        and artifact.kind == "keyword"
        and artifact.verification == "verified"
        and artifact.metadata["modified"] is True
        and artifact.sha256 == sha(target),
        "Unexpected saved deck",
    )
    after = inspect_tree(target, seed, copies, True)
    require(sha(target) == artifact.sha256, "Output changed during verification")
    return dict(
        verdict="verified",
        after=after,
        edited_sha256=artifact.sha256,
        summaries=result.data["summaries"],
        diff_truncated=result.data["diff_truncated"],
    )


def run(source, output, copies=2, clash=False):
    require(type(copies) is int and 2 <= copies <= 207 and type(clash) is bool, "Use 2..207 layers")
    source, output = _local(source), _local(output)
    require(not output.is_relative_to(source.parent), "Choose an output outside the source directory")
    start = time.perf_counter()
    seed = inspect_seed(source)
    output.mkdir(parents=True)
    path = output / "case.k"
    generate(path, seed, copies)
    digest = sha(path)
    before = inspect_tree(path, seed, copies, False)
    work = output / "work"
    service = Service(Settings(work, allowed_roots=(output,)))
    gc.collect()
    report = dict(
        seed_sha256=SOURCE,
        source_sha256=digest,
        size=path.stat().st_size,
        copies=copies,
        clash=clash,
        before=before,
        operations=operations(copies, clash),
        before_memory=snap(),
        preparation_s=time.perf_counter() - start,
    )
    print("generated", before["references"]["defined"], flush=True)
    mark = time.perf_counter()
    result = JobResult.model_validate(service.mesh_ops(str(path), report["operations"]))
    report.update(
        mesh_ops_s=time.perf_counter() - mark,
        status=result.status,
        job_id=result.job_id,
        after_edit_memory=snap(),
    )
    require(sha(path) == digest and sha(source) == SOURCE, "Input changed during editing")
    report.update(validate_result(work, path, result, seed, copies, clash))
    require(sha(path) == digest and sha(source) == SOURCE, "Input changed during verification")
    report.update(total_s=time.perf_counter() - start, final_memory=snap())
    _write(output / "receipt.json", report)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True, help="Unmodified ex_20_thin_shell_elform_16.k")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument(
        "--copies", type=int, default=2, help="207 for 301392 shells. The default is a small check."
    )
    p.add_argument(
        "--clash", action="store_true", help="Expect the second operation to fail with no output deck."
    )
    a = p.parse_args()
    r = run(a.source, a.output, a.copies, a.clash)
    print(r["verdict"], r["job_id"], round(r["mesh_ops_s"], 3), r["final_memory"])


if __name__ == "__main__":
    main()
