"""Compare stored and native solid or shell scalars by user ID, then read the actual PNG.

Requires Lasso, an explicit batch executable and a fresh external output directory.
Solids require one stored point. Shells require an independent stored point and native
layer. Agreement applies only to the requested field, elements and state. Values use
as-stored units, including the material-dependent effective plastic strain channel.
"""
import argparse
import json
from pathlib import Path

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.family import plan_family
from ls_prepost_mcp.fringe_image import compare as compare
from ls_prepost_mcp.fringe_image import read_fringe as read_fringe
from ls_prepost_mcp.fringe_render import capture as capture_field
from ls_prepost_mcp.fringe_validation import (
    LAYERS,
    OUTPUTS,
    QUANTITY,
    READERS,
    all_visible,
    artifact_paths,
    check_population,
    compare_rows,
    digest,
    make_program,
    nearest_frame,
    reader_values,
    require,
    resolve_frame,
    selector,
    stored_layout,
    time_at,
    verify_batch,
)
from ls_prepost_mcp.service import Service

__all__ = [
    "LAYERS",
    "OUTPUTS",
    "QUANTITY",
    "READERS",
    "all_visible",
    "artifact_paths",
    "check_population",
    "compare_rows",
    "digest",
    "make_program",
    "nearest_frame",
    "reader_values",
    "require",
    "resolve_frame",
    "selector",
    "stored_layout",
    "time_at",
    "verify_batch",
    "run",
]


def run(source, state, output, native_executable, *, part_id=None, view="isometric",
        family="solid", quantity=QUANTITY, stored_point=None, layer=None, requested_time=None, zoom=None,
        averaging="none"):
    request = dict(family=family, quantity=quantity, stored_point=stored_point, layer=layer)
    selector(**request)
    require(averaging in ("none", "minmax", "nodal"), "Unknown display averaging")
    if averaging != "none":
        require(family == "shell" and part_id is None and view == "isometric-fit" and zoom is None,
                "Averaged readback requires the complete visible shell sheet in isometric-fit")
    plan = plan_family(source, guard=root_guard((source.absolute().parent,)))
    source, output = source.resolve(strict=True), output.resolve()
    exe = native_executable.resolve(strict=True)
    require(not output.is_relative_to(source.parent), "Choose a fresh directory outside the result folder")
    snapshot = plan.capture()
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    service = Service(Settings(work, exe, allowed_roots=(source.parent, output)))
    averaging_program = None
    if averaging != "none":
        from examples.workflows.fringe_averaging import averaging_program
    summary = capture_field(service, source, snapshot, output, exe, state, requested_time, part_id, view,
                      averaging=averaging, zoom=zoom, averaged=averaging_program, **request)
    if averaging != "none":
        from examples.workflows.fringe_averaging import check

        fingerprint, version = summary["family_sha256"], summary["file_version"]
        state, time = summary["state"], summary["time"]
        job_id = summary["jobs"]["render"]
        low, high = (summary["extrema"][k]["value"] for k in ("min", "max"))
        raw = dict(status="raw_verified", avg_opt=0, averaging=averaging, legacy_spelling=False,
                   source_sha256=fingerprint, job_id=job_id, file_version=version,
                   quantity=quantity, state=state, time=time, range=[low, high], layer=layer,
                   stored_point=stored_point, hashes={name: summary["sha256"][name] for name in OUTPUTS})
        capture = output / "probe.json"
        with capture.open("x", encoding="utf8") as stream:
            json.dump(raw, stream, indent=2, allow_nan=False)
        inspection = check(source, capture)
        require(json.loads(capture.read_bytes()) == raw and inspection["status"] == "succeeded"
                and inspection["observed"] == averaging and inspection["job_id"] == job_id,
                "Image does not confirm requested display averaging")
        summary["display"] = inspection
        summary["scope"] = "Raw values by ID, PNG labels and averaging at distinct interior patches."
        snapshot.verify()
        for name in OUTPUTS:
            require(digest(work / "jobs" / job_id / name) == summary["sha256"][name], "Artifact changed")
    (output / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    frame = parser.add_mutually_exclusive_group(required=True)
    frame.add_argument("--state", type=int)
    frame.add_argument("--time", type=float, dest="requested_time",
                       help="Nearest stored frame in model units. The earlier frame wins ties.")
    parser.add_argument("--zoom", type=float, help="Explicit camera zoom after auto-centering")
    parser.add_argument("--part-id", type=int)
    parser.add_argument("--family", choices=("solid", "shell"), default="solid")
    parser.add_argument("--quantity", choices=sorted(READERS), default=QUANTITY)
    parser.add_argument("--stored-point", type=int, help="Shell storage index, 1-based")
    parser.add_argument("--layer", choices=LAYERS, help="Shell SCL layer, verified for these rows only")
    parser.add_argument("--view", choices=["isometric", "right", "isometric-fit", "top", "front"], default="isometric")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--native-executable", type=Path, required=True)
    print(json.dumps(run(**vars(parser.parse_args())), indent=2, allow_nan=False))
