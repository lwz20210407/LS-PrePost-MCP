"""Create a Taylor model from a reviewed local installation, optionally reopen and export it.

Use integer speeds in mm/ms. All installation-derived files stay in the new local output.
"""
from __future__ import annotations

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

from examples.workflows.engineering_request import ROOT, call, require
from examples.workflows.force_history import digest
from examples.workflows.installation_audit import candidate, checksum, inventory
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.jobs import fingerprint
from ls_prepost_mcp.native.versions import require_capability

TEMPLATE = "template-513e25678e9eae27"
FILTER = "filter-584c52ae2ced3047"
PINS = {
    TEMPLATE: ("7ffc796843a7555bf5e8df028b86e8c2db597bce6809c3bead6e7a0437d8dc77",
               "63293a3e4074cb1c21667d4d7e59b81024a7ee6907d9a2eba4e97eb24fb01ea2"),
    FILTER: ("53a287368d4306422a42ee568ead6bd2d7b37ccfd6318d35ec796b49bcc22725",),
}
MATCHES = "285d911e02d2a351eeabb580d1ab08618d50447556723cd538799aba669aeaa9"
UNITS = "mm-ms-kg-GPa"


def speed_values(speed):
    require(type(speed) is int and 1 <= speed <= 9999, "Supply a positive 1–4 digit speed in mm/ms")
    return dict(VELT=speed, VELTN=-speed, MATID=9999, EOSID=0, ENDTIM=.05, ADT=2.5e-6, NPLTC=40)


def asset_snapshot(catalog, root):
    selected = {kind: [row for row in catalog[kind] if row["id"] == ident]
                for kind, ident in (("templates", TEMPLATE), ("filters", FILTER))}
    require(all(len(entries) == 1 for entries in selected.values()), "Expected the reviewed Taylor assets")
    sources = inventory(selected, root)
    require({key: tuple(item["sha256"] for item in values) for key, values in sources.items()} == PINS,
            "Template, usage notes or filter differs from the reviewed installation")
    return selected, sources


def unchanged(sources):
    for group in sources.values():
        for record in group:
            path = Path(record["path"])
            require(path.resolve(strict=True) == path and fingerprint(path) == record, "Installation input changed")


def artifact(work, result, name):
    root = work / "jobs" / result["job_id"]
    require(root.is_relative_to(work) and root == root.resolve(strict=True), "Invalid job directory")
    item, = [a for a in result["artifacts"] if Path(a["path"]).name == name]
    path = root / name
    require(path == Path(item["path"]) and path.resolve(strict=True) == path and path.is_file()
            and digest(path) == item["sha256"], "Artifact path or digest mismatch")
    return path


def inspect_deck(path, speed, *, exported=False):
    """Read fields with project schemas. Keep retained parameters distinct from numeric output."""
    with confined(root_guard((path.parent,))):
        deck = KeywordDeck.load(path, max_references=1)
        require(not deck.warnings and not deck.includes and len(deck.files) == 1, "Expected a self-contained input")
        motion, = deck.blocks("*INITIAL_VELOCITY*")
        require(motion.name == "*INITIAL_VELOCITY_GENERATION", "Wrong motion keyword")
        fields = {f.name: f for f in deck.fields(motion)}
        require(fields["id"].value == 10 and fields["styp"].value == 2 and
                all(fields[key].value == 0 for key in ("omega", "vx", "vz", "ivatn", "icid", "phase", "irigid")),
                "Unexpected velocity target, frame or transverse components")
        vy = fields["vy"]
        require(vy.value == -speed and (exported or (vy.parameter or "").upper() == "VELTN"),
                "Wrong initial velocity or parameter link")
        parts = []
        for block in deck.blocks("*PART"):
            values = {f.name: f.value for f in deck.fields(block)}
            parts.append([values[k] for k in ("pid", "secid", "mid", "eosid")])
        require(sorted(parts) == [[10, 10, 9999, 0], [20, 10, 20, 0]], "Part, section or material mapping changed")
        for keyword, name, value in [("*SECTION_SHELL", "elform", 14), ("*CONTROL_TERMINATION", "endtim", .05),
                                     ("*DATABASE_BINARY_D3PLOT", "npltc", 40), ("*DATABASE_ELOUT", "dt", 2.5e-6)]:
            card, = deck.blocks(keyword)
            require(deck.get(card, name).value == value, f"Unexpected {keyword} {name}")
        ids, xyz = geometry.nodes(deck)
        eids, pids, corners = geometry.elements(deck, "*ELEMENT_SHELL", 4)
        require(len(ids) == len(set(ids)) == 3388 and len(eids) == len(set(eids)) == 3168
                and set(pids) == {10, 20} and set(corners.flat) <= set(ids) and np.isfinite(xyz).all(),
                "Unexpected mesh or undefined node references")
        ni, ei = np.argsort(ids), np.argsort(eids)
        links = np.column_stack((eids[ei], pids[ei], corners[ei])).astype("<i8")
        key = hashlib.sha256(ids[ni].astype("<i8").tobytes()+links.tobytes()).hexdigest()
        info = dict(nodes=len(ids), shells=len(eids), motion_part=10, vy_mm_ms=vy.value,
                    velocity_source="parameter" if vy.parameter else "literal",
                    connectivity_sha256=key, part_bindings=sorted(parts))
        return info, xyz[ni].copy()


def recipe(result, reference):
    require(result["status"] == "succeeded" and result["operation"] == "run_recipe",
            "Installed recipe failed. Inspect the local workspace.")
    data = result["data"]
    claims = data["recipe"]
    require(data["backend"] == "installation_adapter" and claims["reference"] == reference
            and claims["origin"] == "installation" and claims["tier"] == "candidate"
            and claims["versions_verified"] == [] and claims["l2_case"] is None
            and data["solver_validated"] is False, "Unexpected recipe identity or scope")
    return data


def generated(work, result, reference, params, native):
    data = recipe(result, reference)
    require(data["resource"]["id"] == TEMPLATE and data["recipe"]["actual_values"] == data["parameters"] == params
            and data["recipe"]["native_check_requested"] is native and data["native_mesh_verified"] is native
            and data["native_reopen"] == ("verified" if native else "not_requested")
            and tuple(x["sha256"] for x in data["inputs"]) == PINS[TEMPLATE], "Wrong template evaluation")
    json_file = artifact(work, result, "parameters.json")
    require(json.loads(json_file.read_bytes()) == params, "Parameter artifact mismatch")
    model = artifact(work, result, "model.k")
    return model, dict(job_id=result["job_id"], model_sha256=digest(model), parameters_sha256=digest(json_file))


def count_check(counts):
    require(counts["nodes"] == 3388 and counts["elements"] == 3168 and counts["states"] == 1,
            "Native reopen count mismatch")


async def execute(session, profile, root, work, speed, native):
    async def invoke(op, **kwargs):
        return await call(session, profile, op, **kwargs)

    values = speed_values(speed)
    catalog = await invoke("list_installation_assets")
    selected, sources = asset_snapshot(catalog, root)
    refs = {}
    for kind, query, key in (("templates", "Taylor", TEMPLATE), ("filters", "control", FILTER)):
        rows = await invoke("find_recipe", query=query, task_id="A08", include_candidates=True, limit=50)
        row, = [r for r in rows if r.get("resource", {}).get("id") == key]
        check = candidate(selected[kind][0], sources[key], row)
        require(check["support"] == "offline_adapter", "Unsupported installation asset")
        refs[key] = row["reference"]

    async def create(reopen):
        unchanged(sources)
        request = dict(values={"VELT": float(speed)}, units=UNITS, native_check=reopen)
        response = await invoke("run_recipe", recipe=refs[TEMPLATE], parameters=request)
        path, record = generated(work, response, refs[TEMPLATE], values, reopen)
        return path, record, response["data"]

    model, first, _ = await create(False)
    info, xyz = inspect_deck(model, speed)
    filtered = await invoke("run_recipe", recipe=refs[FILTER], parameters={}, model=str(model))
    chosen = recipe(filtered, refs[FILTER])
    stored = json.loads(artifact(work, filtered, "filter-result.json").read_bytes())
    legacy = await invoke("apply_keyword_filter", model=str(model), filter_id=FILTER)
    matches = chosen["matches"]
    require(legacy["matches"] == stored["matches"] == matches and len(matches) == 30
            and checksum(matches) == MATCHES and chosen["source"]["sha256"] == first["model_sha256"]
            and chosen["filter_source"]["sha256"] == PINS[FILTER][0] and chosen["model_modified"] is False
            and chosen["native_mesh_verified"] is False, "Filter changed the model or returned different blocks")
    report = dict(profile=profile, assets=PINS, units=UNITS, speed_mm_ms=speed, generated=first,
                  filter=dict(job_id=filtered["job_id"], matches=len(matches), matches_sha256=checksum(matches)),
                  host_fields=info, native=False, solver_validated=False, exported=None)
    if native:
        reopened, second, data = await create(True)
        require(second["model_sha256"] == first["model_sha256"] and
                second["parameters_sha256"] == first["parameters_sha256"], "Native input differs from preflight")
        count_check(data["native_counts"])
        result = await invoke("export_keyword", model=str(reopened))
        require(result["status"] == "succeeded", "Native keyword export failed")
        exported = artifact(work, result, "model.k")
        count_check(result["data"]["counts"])
        require(sorted(result["data"]["part_ids"]) == [10, 20], "Native part IDs changed")
        fields, xyz2 = inspect_deck(exported, speed, exported=True)
        require(fields["connectivity_sha256"] == info["connectivity_sha256"], "Native element IDs or topology changed")
        delta = float(np.max(np.abs(xyz2 - xyz)))
        require(delta <= 1e-5, "Unexpected coordinate difference in native export")
        report.update(native=True, repeated=second, inspect_job_id=data["native_job_id"],
                      exported=dict(job_id=result["job_id"], model_sha256=digest(exported),
                                    max_coordinate_error_mm=delta, fields=fields))
        require(digest(reopened) == second["model_sha256"], "Reopened input changed")
    unchanged(sources)
    require(digest(model) == first["model_sha256"], "Generated input changed")
    return report


async def run(template_root, output, speed, *, profile="compact", executable=None):
    speed_values(speed)
    require(profile in ("full", "compact"), "Unknown profile")
    root, output = template_root.absolute(), output.absolute()
    root_guard((root,))(root)
    root_guard((output.parent,))(output)
    require(root == root.resolve(strict=True) and root.is_dir() and output == output.resolve()
            and not output.is_relative_to(root.parent), "Use a plain template root and new directory outside the installation")
    work = output / "work"
    env = dict(os.environ, LSPP_WORKSPACE=str(work), LSPP_TEMPLATE_ROOT=str(root), LSPP_TOOL_PROFILE=profile,
               PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    for key in ("LSPP_ALLOWED_ROOTS", "LSPP_EXECUTABLE", "LSPP_EXECUTABLES"):
        env.pop(key, None)
    runtime = None
    if executable is not None:
        require(executable.is_absolute() and executable.is_file(), "Explicit installed LS-PrePost required")
        executable = executable.resolve(strict=True)
        cap = require_capability(executable, "batch")
        require(cap["version_source"] == "file_version_resource" and cap["version"] in ("4.10", "4.11", "4.12", "4.13"),
                "Expected a recognized local runtime")
        env["LSPP_EXECUTABLE"] = str(executable)
        runtime = dict(file_version=cap["file_version"], sha256=digest(executable))
    output.mkdir(parents=True, exist_ok=False)
    host = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                 cwd=str(output), env=env)
    async with stdio_client(host) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        summary = await execute(session, profile, root, work, speed, executable is not None)
    require(not runtime or digest(executable) == runtime["sha256"], "Native executable changed")
    summary["runtime"] = runtime
    with (output / "summary.json").open("x", encoding="utf8", newline="\n") as stream:
        json.dump(summary, stream, allow_nan=False, indent=2)
        stream.write("\n")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template-root", type=Path, required=True)
    parser.add_argument("--speed", type=int, required=True, help="Positive integer speed in mm/ms")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    parser.add_argument("--native-executable", type=Path, help="Opt in to headless reopen and native export")
    args = parser.parse_args()
    summary = asyncio.run(run(args.template_root, args.output, args.speed, profile=args.profile,
                              executable=args.native_executable))
    print(args.output / "summary.json")
    print(args.output / "work" / "jobs" / summary["generated"]["job_id"] / "model.k")
