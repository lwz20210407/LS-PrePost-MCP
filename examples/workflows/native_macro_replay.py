"""Replay one reviewed macro block as a command file and check the saved model.

Preview by default. Example with the supplied plate and a fresh external output folder:
python examples/workflows/native_macro_replay.py --model examples/native/macro_pick/plate.k \
    --macro pick_node --entity-id 79 --output <new-folder>

The host selects the block. LS-PrePost resolves its parameters in a batch command file.
This does not invoke the native Macro panel or verify interactive picking.
"""

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path

import numpy as np

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.geometry import elements, nodes
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.native_macros import compile_macro
from ls_prepost_mcp.program_bundle import identity
from ls_prepost_mcp.service import Service

EXAMPLE = Path(__file__).resolve().parents[1] / "native/macro_pick/pick.mac"
# Only the reviewed commands with their fixed job-local "picked.k" output are allowed.
SOURCE_SHA256_LF = "9665325be72315ace8db30c3fe9c69ff7d1ef64908900aa8cc7726cfa8085aff"
PARAMETERS = {"pick_node": "N1", "pick_shell": "E1", "shells_of_part": "P1"}
# Additional solid targets belong only to the caller-supplied, inspected .mac workflow.
SOLID_KINDS = {"pick_solid", "solids_of_part"}
# bound.mac is reserved for macro preparation. Use a distinct dependency name for replay.
ENTRY = (
    "\n".join(
        [
            "genselect clear",
            nc.run_script("ready.scl", "scl"),
            nc.run_script("replay.mac", "cfile"),
        ]
    )
    + "\n"
)
READY = """/*LS-SCRIPT*/
define:
void main(void){
FILE *fp;
Int n,s;
n=SCLGetDataCenterInt("num_nodes");
s=SCLGetDataCenterInt("num_selection");
fp=fopen("ready.txt","w");
fprintf(fp,"%d %d\\n",n,s);
fclose(fp);
}
main();
"""
OUTPUTS = [
    {"name": "ready.txt", "kind": "text"},
    {"name": "picked.k", "kind": "keyword"},
]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def bind(macro, entity_id):
    require(macro in PARAMETERS, "Choose a reviewed macro")
    require(type(entity_id) is int and 1 <= entity_id <= 2_000_000_000, "Invalid entity ID")
    source = EXAMPLE.read_text(encoding="utf8")
    require(
        hashlib.sha256(source.encode()).hexdigest() == SOURCE_SHA256_LF,
        "Reviewed macro source changed",
    )
    _, bound, info = compile_macro(source, {PARAMETERS[macro]: entity_id}, macro)
    require(
        info["name"] == macro
        and bound.startswith(f"*lsprepost macro command file\n*macro begin {macro}\n")
        and bound.count("*macro begin ") == bound.count("*macro end") == 1,
        "Expected a single macro block",
    )
    return bound


def reference(path, macro, entity_id):
    """Read node geometry and the expected selection independently of LS-PrePost."""
    return selection_reference(path, macro, entity_id)[0]


def _solid_selection(ids, owners, cells, node_ids, kind, uid):
    """Bind selected user IDs, parts and ordered N1..N8. Preserve degenerate connectivity."""
    require(kind in SOLID_KINDS and type(uid) is int and 1 <= uid <= 2_000_000_000,
            "Expected a solid selection and a positive integer user ID")
    require(len(np.unique(ids)) == len(ids) and np.all(ids > 0), "Invalid or duplicate solid IDs")
    chosen = np.flatnonzero((ids if kind == "pick_solid" else owners) == uid)
    require(0 < len(chosen) <= 10000, "Selection must contain 1 through 10000 entities")
    ordered = chosen[np.argsort(ids[chosen])]
    corners = cells[ordered]
    require(
        np.all(owners[ordered] > 0)
        and np.all(corners > 0)
        and np.isin(corners, node_ids).all()
        and np.all(np.count_nonzero(np.diff(np.sort(corners, axis=1), axis=1), axis=1) >= 3),
        "Invalid solid owner or connectivity",
    )
    rows = np.column_stack((ids[ordered], owners[ordered], corners)).tolist()
    fingerprint = hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode("ascii")).hexdigest()
    return ids[ordered], fingerprint


def selection_reference(path, macro, entity_id):
    """Read the expected selection and the selected solids' topology where applicable."""
    require(macro in PARAMETERS or macro in SOLID_KINDS, "Unknown selection kind")
    solid_sha = None
    guard = root_guard((path.parent,))
    guard(path)
    with path.open("rb") as stream:
        require(
            not any(line.lstrip().upper().startswith(b"*INCLUDE") for line in stream),
            "Use a flat keyword model without INCLUDEs",
        )
    with confined(guard):
        deck = KeywordDeck.load(path, max_files=1, max_references=0)
        skipped = []
        ids, xyz = nodes(deck, skipped)
        if macro == "pick_node":
            chosen = ids[ids == entity_id]
        elif macro in SOLID_KINDS:
            table = elements(deck, "*ELEMENT_SOLID", 8, skipped)
            require(not skipped, "Incomplete keyword geometry. " + "; ".join(skipped[:1]))
            chosen, solid_sha = _solid_selection(*table, ids, macro, entity_id)
        else:
            shells, parts, _ = elements(deck, "*ELEMENT_SHELL", 4, skipped)
            require(len(np.unique(shells)) == len(shells), "Duplicate shell IDs")
            chosen = shells[(shells if macro == "pick_shell" else parts) == entity_id]
    require(
        not skipped and not deck.warnings and len(ids) and np.isfinite(xyz).all(),
        "Incomplete keyword geometry",
    )
    require(len(np.unique(ids)) == len(ids), "Duplicate node IDs")
    require(0 < len(chosen) <= 10000, "Selection must contain 1 through 10000 entities")
    order = np.argsort(ids)
    return (ids[order], xyz[order], sorted(chosen.tolist())), solid_sha


def verify_selection(selection, text, expected):
    values = selection["user_ids"]
    require(
        type(selection["count"]) is int
        and selection["count"] == len(values) == len(expected)
        and all(type(uid) is int for uid in values)
        and sorted(values) == expected
        and text.split() == [str(len(values)), *map(str, values)],
        "Selection readback differs",
    )


def verify_run(
    run,
    summary,
    work,
    model,
    snapshot,
    reference_data,
    dependencies,
    executable,
    *,
    export_name="picked.k",
    selection_kind=None,
):
    """Recheck the staged command, readbacks and saved model for either replay client."""
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}\.k", export_name), "Invalid export name")
    outputs = [OUTPUTS[0], {"name": export_name, "kind": "keyword"}]
    kind = summary["macro"] if selection_kind is None else selection_kind
    require(kind in PARAMETERS or kind in SOLID_KINDS, "Unknown selection kind")
    ids, xyz, expected = reference_data
    require(
        run["action"] == "execute_native_program"
        and run["status"] == "succeeded"
        and run["backend"] == "lsprepost",
        f"Batch replay failed: {run.get('error')}",
    )
    process = run["process"]
    require(
        process["graphics"] is False
        and process["launch_mode"] == summary["launch_mode"]
        and process["argv"][1].startswith(summary["launch_mode"] + "=")
        and process["argv"][2:] == (["-nographics"] if summary["launch_mode"] == "c" else [])
        and process["returncode"] == 0
        and process["timed_out"] is False
        and not process["diagnostics"]
        and Path(process["argv"][0]).resolve(strict=True) == executable,
        "Unexpected native process",
    )
    require(
        run["parameters"]["prepared_job_id"] == summary["prepared_job_id"]
        and run["data"]["bundle_sha256"] == summary["bundle_sha256"]
        and run["data"]["counts"]["nodes"] == len(ids)
        and re.fullmatch("[a-f0-9]{32}", run["job_id"]),
        "Unexpected job or model count",
    )
    job = work / "jobs" / run["job_id"]
    require(
        Path(run["job_directory"]).resolve(strict=True) == job,
        "Unexpected job directory",
    )
    for name in (
        "input_data",
        "selection.txt",
        export_name,
        "ready.txt",
        "program.cfile",
        *dependencies,
    ):
        path = job / name
        require(path.resolve(strict=True) == path and path.is_file(), "Untrusted job file")
    require(
        digest(model) == digest(snapshot) == digest(job / "input_data") == summary["model_sha256"],
        "Model changed during replay",
    )
    require(
        (job / "program.cfile").read_text(encoding="utf8") == ENTRY
        and all(digest(job / name) == sha for name, sha in dependencies.items()),
        "Replay bundle changed",
    )
    require(
        (job / "ready.txt").read_text().split() == [str(len(ids)), "0"],
        "Invalid initial model or selection",
    )
    verify_selection(run["data"]["selection"], (job / "selection.txt").read_text(), expected)
    require(len(run["artifacts"]) == len(outputs), "Unexpected artifacts")
    for item, artifact in zip(outputs, run["artifacts"], strict=True):
        path = job / item["name"]
        require(
            artifact["kind"] == item["kind"]
            and artifact["validated"] is True
            and Path(artifact["path"]).resolve(strict=True) == path
            and path.stat().st_size == artifact["size"]
            and (
                artifact["sha256"] == digest(path)
                or (artifact["sha256"] is None and artifact["size"] > 64 * 1024**2)
            ),
            "Invalid output identity",
        )
    export = job / export_name
    geometry, exported_sha = selection_reference(export, kind, summary["entity_id"])
    exported_ids, exported_xyz, exported_pick = geometry
    if kind in SOLID_KINDS:
        _, original_sha = selection_reference(snapshot, kind, summary["entity_id"])
        require(original_sha == summary.get("solid_topology_sha256") == exported_sha,
                "Selected solid part or connectivity changed")
    require(
        np.array_equal(exported_ids, ids)
        and np.allclose(exported_xyz, xyz, rtol=5e-6, atol=1e-8)
        and exported_pick == expected,
        "Exported node geometry or element selection differs",
    )
    return dict(
        summary,
        status="succeeded",
        native_job_id=run["job_id"],
        selection=run["data"]["selection"],
        export_sha256=digest(export),
        export=str(export),
    )


def run(model, macro, entity_id, output, native_executable=None, launch_mode="c"):
    require(launch_mode in ("c", "runc"), "Choose c or runc")
    bound = bind(macro, entity_id)
    root_guard((model.absolute().parent,))(model.absolute())
    model = model.resolve(strict=True)
    output = output.resolve()
    require(
        model.is_file() and not output.is_relative_to(model.parent),
        "Use a fresh folder outside the model directory",
    )
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    source = output / "source"
    source.mkdir()
    snapshot = source / "model.k"
    checksum = digest(model)
    shutil.copyfile(model, snapshot)
    require(checksum == digest(snapshot) == digest(model), "Source changed while staging")
    reference_data = reference(snapshot, macro, entity_id)
    ids, _, expected = reference_data
    (source / "replay.mac").write_text(bound, encoding="utf8", newline="\n")
    nc.write_scl(source / "ready.scl", READY)
    deps = [{"path": str(source / name), "name": name} for name in ("replay.mac", "ready.scl")]
    hashes = {
        name: hashlib.sha256(text.encode()).hexdigest()
        for name, text in (("replay.mac", bound), ("ready.scl", READY))
    }
    executable = native_executable.resolve(strict=True) if native_executable is not None else None
    service = Service(Settings(work, executable=executable, allowed_roots=(source,)))
    prepared = service.prepare_native_program(
        "cfile",
        code=ENTRY,
        dependencies=deps,
        outputs=OUTPUTS,
        expected_counts={"nodes": len(ids)},
    )
    data = prepared["data"]
    require(
        prepared["status"] == "prepared"
        and data["rendered_source"] == ENTRY
        and data["outputs"] == OUTPUTS
        and data["expected_counts"] == {"nodes": len(ids)}
        and data["script_references"]
        == {
            "program.cfile": ["ready.scl", "replay.mac"],
            "ready.scl": [],
            "replay.mac": [],
        }
        and len(data["dependencies"]) == 2
        and {d["name"]: d["sha256"] for d in data["dependencies"]} == hashes
        and identity(ENTRY.encode(), data) == data["sha256"],
        "Invalid prepared replay",
    )
    require(checksum == digest(snapshot) == digest(model), "Model changed before replay")
    summary = dict(
        status="prepared",
        macro=macro,
        launch_mode=launch_mode,
        entity_id=entity_id,
        model_sha256=checksum,
        node_count=len(ids),
        expected_selection=expected,
        macro_source_sha256_lf=SOURCE_SHA256_LF,
        replay_sha256=hashes["replay.mac"],
        bound_source=bound,
        command=ENTRY,
        prepared_job_id=prepared["job_id"],
        bundle_sha256=data["sha256"],
        scope="Host-selected single block replayed as a command file. No native Macro/Exec or interactive picks.",
    )
    if executable is not None:
        result = service.execute_native_program(
            prepared["job_id"],
            data["sha256"],
            model=str(snapshot),
            file_type="keyword",
            graphics=False,
            inspect_selection=True,
            launch_mode=launch_mode,
        )
        summary = verify_run(result, summary, work, model, snapshot, reference_data, hashes, executable)
    (output / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--macro", choices=tuple(PARAMETERS), required=True)
    parser.add_argument("--entity-id", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--native-executable",
        type=Path,
        help="Explicitly run one batch job",
    )
    parser.add_argument(
        "--launch-mode",
        choices=("c", "runc"),
        default="c",
        help="c uses -nographics. runc requires a compatible installation.",
    )
    result = run(**vars(parser.parse_args()))
    print(result["status"], result["macro"], result["entity_id"], result["bundle_sha256"])
    print(result["bound_source"])
