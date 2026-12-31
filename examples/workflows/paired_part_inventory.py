"""Verify a standalone solid model against a sequentially numbered d3plot.

Run python -m examples.workflows.paired_part_inventory model.k d3plot proof
for a reader-only mesh, declaration and last-state check. Adding --native-executable PATH
also reads both models separately in LS-PrePost and checks the keyword export.
The unpaired reader still reports missing user Part IDs.
"""

import argparse
import asyncio
import json
import os
from pathlib import Path

from examples.workflows import paired_part_audit as audit
from examples.workflows import paired_part_probe as probe
from examples.workflows.engineering_request import call, require
from examples.workflows.inventory_readback import reader, siblings
from examples.workflows.paired_mcp import opened
from examples.workflows.sequential_parts import register
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.fringe_validation import digest
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.post_backend import selected_database
from ls_prepost_mcp.result_validity import reject_adaptive_family


def _load(model):
    with confined(root_guard((model.parent,))):
        return KeywordDeck.load(model, max_files=1, max_references=0)


def _admit(job, data):
    """Refuse mixed families and incomplete registries before asking for native connectivity."""
    require(job.status == "partial" and data["part_id_scope"] == "unconfirmed_title_ids"
            and data["part_title_mapping"] == "unconfirmed" and all(p["title"] is None for p in data["parts"])
            and set(data["elements"]) == {"solid"} and type(data["elements"]["solid"]["count"]) is int
            and 0 < data["elements"]["solid"]["count"] <= 200_000 and 0 < len(data["parts"]) <= 10_000
            and type(data["states"]) is int and 0 < data["states"] <= 100_000,
            "Expected a bounded solid result with missing user Part IDs")


async def run(model, d3plot, output, *, profile="compact", native_executable=None):
    roots = tuple(Path(p) for p in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    guard = root_guard(roots or (model.absolute().parent, d3plot.absolute().parent))
    for path in (model, d3plot):
        guard(path.absolute())
    model, d3plot, output = model.resolve(strict=True), d3plot.resolve(strict=True), output.resolve()
    require(model != d3plot, "Expected two separate inputs")
    with confined(guard):
        deck = _load(model)
        attributes = audit.attributes(deck)
        family = plan_family(d3plot, guard).capture()
        reject_adaptive_family(d3plot)
        nearby = siblings(d3plot.parent, guard)
    original = deck.main.original_sha256
    work = output / "work"

    def verify():
        with confined(guard):
            guard(model)
            require(model.resolve(strict=True) == model and digest(model) == original, "Keyword changed")
            family.verify()
            require(siblings(d3plot.parent, guard) == nearby, "Results inventory changed")

    try:
        async with opened((model, d3plot), output, profile, native_executable) as (session, native):
            job = JobResult.model_validate(await call(session, profile, "result_info",
                                                        path=str(d3plot), native_check=False))
            data = reader(job, work, family, nearby)
            _admit(job, data)
            state = data["states"]
            with confined(guard), reading_family(d3plot, snapshot=family):
                db, mapping = selected_database(d3plot, [state], ["element_solid_is_alive"])
                require(mapping == {state: 0} and db.header.has_element_deletion_data,
                        "Stored last-state deletion records required")
                meta, _ = register(deck, d3plot, db)
            require(0 < meta["nodes"] <= 200_000, "Mesh node limit exceeded")
            audit.reader_activity(data, db.arrays)
            summary = dict(profile=profile, reader_job_id=job.job_id, reader_status=job.status,
                           reader_part_id_scope=data["part_id_scope"], keyword_sha256=original,
                           family_sha256={Path(r["path"]).name: r["sha256"] for r in family.records},
                           scope="Part declarations apply only to this explicit mesh pair.",
                           mesh=meta, declarations=attributes, native_run=bool(native))
            if native:
                async def observe(path, result):
                    verify()
                    native.verify()
                    response = await call(session, profile, "run_script", model=str(path),
                                          **probe.request(native.version, result))
                    verify()
                    return probe.observe(JobResult.model_validate(response), work, native.executable,
                                         native.config, native.version, family=family if result else None,
                                         model=None if result else model)

                registered, _, rp = await observe(d3plot, True)
                keyword, exported, kp = await observe(model, False)
                saved = _load(exported)
                with confined(guard), reading_family(d3plot, snapshot=family):
                    comparison = audit.compare(deck, saved, d3plot, db, data, registered, keyword)
                summary.update(comparison=comparison, result=rp, keyword=kp, version=native.version,
                               executable_sha256=native.exe_sha256, config_sha256=native.config_sha256)
            reader(job, work, family, nearby)
    finally:
        verify()
    atomic_json(output / "summary.json", summary)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "d3plot", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    parser.add_argument("--native-executable", type=Path)
    print(json.dumps(asyncio.run(run(**vars(parser.parse_args()))), allow_nan=False, indent=2))
