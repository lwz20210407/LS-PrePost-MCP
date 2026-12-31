"""Check one solid Part-to-Part contact. An explicit translation creates a separate candidate.

No translation is inferred from a penetration vector. Use the model's length unit.
Supply --native-executable for an independent LS-PrePost Contact Check both before
and after a requested move. Host geometry alone is never reported as native clearance.
"""

import argparse
import asyncio
import json
import os
from pathlib import Path

import numpy as np

from examples.workflows import contact_window as window
from examples.workflows import feature_angle_edit as mesh
from examples.workflows.engineering_request import call, connect, require
from examples.workflows.macro_pick import digest
from examples.workflows.mcp_macro_replay import checked_path
from ls_prepost_mcp.automation.contact_check import MAX_MODEL, recipe_for
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck, SourceFile, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.native.versions import require_capability


def movement(part_id, translate, tolerance):
    if translate is None:
        require(part_id is None and tolerance is None, "A correction requires an explicit translation")
        return None
    require(type(part_id) is int and part_id > 0 and isinstance(translate, (tuple, list))
            and len(translate) == 3 and all(window.finite(v) for v in translate)
            and window.finite(tolerance) and 0 <= tolerance < max(map(abs, translate)),
            "Specify a positive Part ID, finite move and a smaller nonnegative coordinate tolerance")
    return dict(op="transform_nodes", selector=dict(entity_type="node", predicate=dict(kind="parts", ids=[part_id])),
                translate=list(translate))


def inspect_parts(path):
    """Deliberately narrow the mover to isolated, explicitly numbered solid geometry."""
    with confined(root_guard((path.parent,))):
        deck = KeywordDeck(SourceFile.read(path), [], max_files=1, network=False, max_references=0)
        require(not deck.includes and not deck.warnings and not deck.references(True).dangling(),
                "Expected a flat keyword file with verified references")
        blocks = deck.blocks("*CONTACT_*")
        require(len(blocks) == 1, "Use a single contact")
        contact = blocks[0]
        fields = {f.name: f for f in deck.fields(contact)}
        keys = ("surfa", "surfb", "surfatyp", "surfbtyp")
        require(all(k in fields and not fields[k].parameter and type(fields[k].value) is int for k in keys),
                "Use explicitly numbered contact sides")
        a, b, ta, tb = [fields[k].value for k in keys]
        require(a > 0 and b > 0 and a != b and (ta, tb) == (3, 3), "Use two different solid Part IDs")
        recipe, _, _ = recipe_for(contact.name, ta, tb)
        require(all(block.name == "*ELEMENT_SOLID" for block in deck.blocks("*ELEMENT_*")),
                "Only plain solid connectivity is supported")
        ids, xyz = geometry.nodes(deck)
        eids, parts, cells = geometry.elements(deck, "*ELEMENT_SOLID", 8)
        require(a in parts and b in parts and len(set(ids)) == len(ids) and len(set(eids)) == len(eids)
                and np.isfinite(xyz).all() and np.isin(cells, ids).all(), "Invalid solid topology or Part scope")
        moving = np.unique(cells[parts == a])
        require(not np.isin(moving, cells[parts != a]).any(), "The selected Part shares nodes with other Parts")
        return deck, dict(recipe=recipe, slave_part=a, master_part=b, keyword=contact.name), moving.tolist()


async def inspect(session, profile, path, sides, native, destination):
    before = digest(path)
    reply = await call(session, profile, "check_model", model=str(path), native_contact=native,
                       contact_geometry=dict(tolerance=0.0))
    with destination.open("x", encoding="utf8") as stream:
        json.dump(reply, stream, allow_nan=False, indent=2)
    job = JobResult.model_validate(reply)
    require(digest(path) == before and job.operation == "check_model" and job.execution_accepted,
            f"Read-only contact check unavailable: {job.error}")
    window.coverage(job, 0.)
    g = job.data["contact_geometry"]
    require(g["coverage"]["complete"] and len(g["evaluated"]) == 1 and not g["not_checked"],
            "Incomplete geometric coverage")
    side = g["evaluated"][0]
    require(side["keyword"] == sides["keyword"] and side["slave"] == {"parts": [sides["slave_part"]]}
            and side["master"] == {"parts": [sides["master_part"]]}, "Unexpected contact target")
    out = dict(input_sha256=before, receipt_sha256=digest(destination), host_a_to_b=side["penetrating"])
    if native:
        row = job.data["contact_check"]
        count = row["native_count"]
        require(row["model_sha256"] == before and row["keyword"] == sides["keyword"] and row["read_only"]
                and not row["repair_performed"] and not row["solver_validated"] and not row["nodes_truncated"]
                and job.data["recipe"]["id"] == sides["recipe"]
                and job.data["recipe"]["parameters"] == {k: sides[k] for k in ("slave_part", "master_part")}
                and type(count) is int and count == len(row["nodes"]) == sum(row["side_counts"].values())
                and len(row["passes"]) == 1 + int(count > 0)
                and job.check_status == ("failed" if count else "passed") and job.data["ok"] is (count == 0),
                "Unexpected native contact reading")
        out.update(native_count=count, side_counts=row["side_counts"], max_depth=row["max_depth"],
                   native_jobs=[p["job_id"] for p in row["passes"]], file_version=row["file_version"])
    return out


async def run(*, model, output, part_id=None, translate=None, tolerance=None,
              profile="compact", native_executable=None):
    edit = movement(part_id, translate, tolerance)
    require(profile in ("full", "compact"), "Invalid profile")
    model = checked_path(model)
    roots = tuple(Path(p) for p in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    if roots:
        root_guard(roots)(model)
    require(0 < model.stat().st_size <= MAX_MODEL, "Use a single local keyword file up to 64 MiB")
    root_guard((output.absolute().parent,))(output.absolute())
    output = output.resolve()
    require(not output.exists(), "Use a fresh output folder")
    exe = checked_path(native_executable) if native_executable else None
    if exe:
        require_capability(exe, "batch")
    raw = model.read_bytes()
    backup = output / "work/before.k"
    output.mkdir(parents=True)
    backup.parent.mkdir()
    with backup.open("xb") as stream:
        stream.write(raw)
    original, sides, moved_ids = inspect_parts(backup)
    require(edit is None or part_id == sides["slave_part"], "Explicit Part does not match contact side A")

    def verify_backup():
        require(model.read_bytes() == backup.read_bytes() == raw, "Input or pre-correction copy changed")

    verify_backup()
    async with connect(backup.parent, profile, exe) as session:
        before = await inspect(session, profile, backup, sides, bool(exe), output / "before.json")
        report = dict(profile=profile, units="model_coordinates", contact=sides, backup="work/before.k",
                      before=before, native=bool(exe), status="inspection_only", correction=None)
        if edit:
            require(before.get("native_count", before["host_a_to_b"]) > 0, "No observed penetration to correct")
            verify_backup()
            reply = await call(session, profile, "mesh_ops", model=str(backup), operations=[edit])
            result = JobResult.model_validate(reply)
            require(result.operation == "mesh_ops" and result.check_status == "passed", "Unverified translation")
            path, receipt = window.edited(result, backup.parent, backup, [edit])
            verify_backup()
            changed, targets, others = inspect_parts(path)
            require(targets == sides and others == moved_ids, "Contact or body membership changed")
            error = mesh.check_move(original, changed, moved_ids, translate, tolerance)
            after = await inspect(session, profile, path, sides, bool(exe), output / "after.json")
            require(after["input_sha256"] == receipt["sha256"] != before["input_sha256"],
                    "Recheck did not use the distinct candidate")
            clear = after["host_a_to_b"] == 0 and after.get("native_count", 0) == 0
            report.update(after=after, status=("native_clear" if exe else "host_clear") if clear else "remaining",
                          correction=dict(receipt, operation=edit, candidate=path.relative_to(output).as_posix(),
                                          moved_nodes=len(moved_ids), max_coordinate_error=error, tolerance=tolerance))
    verify_backup()
    with (output / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("model", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--native-executable", type=Path)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    parser.add_argument("--part-id", type=int)
    parser.add_argument("--translate", nargs=3, type=float)
    parser.add_argument("--tolerance", type=float, help="Maximum coordinate error in model units")
    result = asyncio.run(run(**vars(parser.parse_args())))
    print(result["status"], result["before"], result.get("after"))
