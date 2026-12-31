"""Owned impact fixture helpers and raw save/re-export checks for standalone keyword decks."""

import hashlib
from pathlib import Path

import numpy as np

from examples.workflows import include_impact as impact
from examples.workflows.engineering_request import ROOT, call, require
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard

FIXTURES = ROOT / "tests/l3/fixtures"
PINS = {
    "impact.k": "97b990a37dd85f355f891e7176d41bcf44b6839dbb516f0d55a731cd611ca0f8",
    "impact_mesh.k": "bad263084dbac7fae7f48a2cd1c3f71615f524e12ae6c9bc1955356f394ca13f",
}
EXPECT = dict(expected_counts=dict(nodes=77, elements=24), expected_part_ids=[1, 2])


def fixture():
    """Only these two reviewed fixture revisions may form a standalone for export_keyword."""
    contents = {}
    for name, sha in PINS.items():
        source = FIXTURES / name
        require(source == source.resolve(strict=True) and source.is_file()
                and source.stat().st_size < 10000, "Invalid fixture path or size")
        data = source.read_bytes().replace(b"\r\n", b"\n")
        require(hashlib.sha256(data).hexdigest() == sha, "Fixture revision changed")
        contents[name] = data
    return contents["impact.k"].removesuffix(b"*INCLUDE\nimpact_mesh.k\n*END\n") + \
        contents["impact_mesh.k"].removeprefix(b"*KEYWORD\n")


def mesh(path):
    """Bind all coordinates, ordered element corners, part assignments and user IDs."""
    with confined(root_guard((path.parent,))):
        deck = KeywordDeck.load(path, max_references=0)
        require(len(deck.files) == 1 and not deck.warnings and not deck.includes
                and not deck.references(True).dangling(), "Unexpected include, warning or dangling reference")
        ids, xyz = geometry.nodes(deck)
        eids, pids, conn = geometry.elements(deck, "*ELEMENT_SOLID", 8)
        require(len(ids) == len(set(ids)) == 77 and len(eids) == len(set(eids)) == 24
                and set(pids) == {1, 2} and np.isfinite(xyz).all() and set(conn.flat) == set(ids),
                "Invalid block or plate mesh")
        ni, ei = np.argsort(ids), np.argsort(eids)
        rows = np.column_stack((eids[ei], pids[ei], conn[ei])).astype("<i8")
        return hashlib.sha256(ids[ni].astype("<i8").tobytes() + xyz[ni].astype("<f8").tobytes()
                              + rows.tobytes()).hexdigest()


async def reopen_export(service, session, profile, model, caps, expected=None):
    """Bind a before/after raw save pair and a separate native keyword export of the saved copy."""
    expected = EXPECT if expected is None else expected
    part_ids = sorted(expected["expected_part_ids"])
    tree = service.settings.native_keyword_report(model)
    require(tree["reference_count"] == 0 and len(tree["files"]) == 1, "Expected a standalone deck")
    row = dict(root=model.name, tree_sha256=tree["tree_sha256"], reference_count=0, file_count=1)
    result = JobResult.model_validate(await call(session, profile, "save_model", model=str(model), **expected))
    require(result.operation == "save_model" and service.jobs.get(result.job_id)["result"]
            == result.model_dump(mode="json"), "Save result differs from the workspace receipt")
    proof = impact._verify(service, model, result, row)
    saved = Path(result.data["main"])
    require(saved.read_bytes() == model.read_bytes() and sorted(proof["part_ids"]) == part_ids
            and all(proof["counts"][k] == n for k, n in expected["expected_counts"].items()), "Unexpected raw reopen")
    export = await call(session, profile, "export_keyword", model=str(saved))
    manifest = service.jobs.get(export["job_id"])
    require(export["status"] == manifest["status"] == "succeeded" and manifest["action"] == "export_keyword"
            and Path(manifest["input"]["path"]) == saved and manifest["input"]["sha256"] == impact._sha(saved)
            and manifest["data"] == export["data"] and manifest["artifacts"] == export["artifacts"]
            and sorted(export["data"]["part_ids"]) == part_ids
            and export["data"]["counts"] == proof["counts"], "Unverified native export")
    jobs = [*proof["native_jobs"], export["job_id"]]
    require(len(set(jobs)) == 3, "Native jobs must be distinct")
    for job_id in jobs:
        process = service.jobs.get(job_id)["process"]
        require(process["capabilities"]["file_version"] == caps["file_version"]
                and process["returncode"] == 0 and process["graphics"] is process["timed_out"] is False
                and "-nographics" in process["argv"] and process["configuration"]["source_modified"] is False,
                "Unexpected native process")
    item, = export["artifacts"]
    out = service.settings.workspace / "jobs" / export["job_id"] / "model.k"
    require(out.resolve(strict=True) == out == Path(item["path"]) and out.is_file() and out.stat().st_nlink == 1
            and item["validated"] is True and item["kind"] == "keyword" and item["size"] == out.stat().st_size
            and item["sha256"] == impact._sha(out), "Unverified exported keyword artifact")
    proof.update(export_job=export["job_id"], export_sha256=item["sha256"], file_version=caps["file_version"])
    return out, proof
