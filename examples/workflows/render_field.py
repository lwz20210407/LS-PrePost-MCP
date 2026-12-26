"""One headless entry for raw fields, visible-sheet display averaging and native captions.

Use stored units and one-based states. Only a successful delivery.json certifies
the comparison. A raw export can survive a failed image or caption check.
"""
import argparse
import json
import math
from pathlib import Path

from examples.workflows import fringe_titles, node_fringe, shell_thickness, solid_fringe
from examples.workflows.layer_evidence import check_pair, check_render
from examples.workflows.solid_fringe import digest, require
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.family import reading_family
from ls_prepost_mcp.native.versions import profile

VIEWS = ("isometric", "isometric-fit", "right", "top", "front")
QUANTITIES = sorted({*solid_fringe.READERS, *node_fringe.CHANNELS, "thickness"})


def route(family, quantity, part_id=None, layer=None, stored_point=None, averaging=None,
          view=None, zoom=None):
    require(family in ("solid", "shell", "node") and quantity in QUANTITIES, "Unknown field")
    require(part_id is None or (type(part_id) is int and 1 <= part_id <= 2_000_000_000), "Invalid part ID")
    require(view is None or view in VIEWS, "Unknown view")
    require(zoom is None or (type(zoom) in (int, float) and .1 <= zoom <= 10), "Invalid zoom")
    if quantity in node_fringe.CHANNELS or quantity == "thickness":
        nodes = quantity in node_fringe.CHANNELS
        require(family == ("node" if nodes else "shell") and part_id is not None, "Specify family and one part")
        require(layer is None and stored_point is None and averaging in (None, "none")
                and view in (None, "isometric"), "Inapplicable layer, averaging or view")
        return dict(channel="node" if nodes else "thickness", part_id=part_id,
                    zoom=1.2 if zoom is None else zoom)
    solid_fringe.selector(family, quantity, stored_point, layer)
    if averaging is None:
        averaging = "minmax" if family == "shell" and part_id is None else "none"
    require(averaging in ("minmax", "nodal", "none"), "Unknown averaging mode")
    if averaging != "none":
        require(family == "shell" and part_id is None and view in (None, "isometric-fit")
                and zoom is None, "Averaging requires the complete visible shell sheet in isometric-fit")
        view = "isometric-fit"
    require(view != "isometric-fit" or zoom is None, "Cannot override fitted zoom")
    return dict(channel="scalar", part_id=part_id, layer=layer, stored_point=stored_point,
                family=family, quantity=quantity, averaging=averaging, view=view or "isometric", zoom=zoom)


def select_time(source, state, requested_time):
    require((state is None) != (requested_time is None), "Specify exactly one of state and time")
    if requested_time is None:
        require(type(state) is int and state > 0, "Expected a one-based state")
    else:
        require(type(requested_time) in (int, float) and math.isfinite(requested_time),
                "Use finite stored time units")
    with reading_family(source, guard=root_guard((source.absolute().parent,))) as reader:
        db = reader.open(state_array_filter=["timesteps"])
        times = [float(t) for t in db.arrays["timesteps"]]
        snapshot = reader.snapshot
    if requested_time is not None:
        state, actual = solid_fringe.nearest_frame(times, requested_time)
    else:
        require(state <= len(times) and math.isfinite(times[state-1]), "No such stored frame")
        actual = times[state-1]
    return state, actual, snapshot


def run(source, output, native_executable, *, family, quantity, state=None, requested_time=None,
        part_id=None, layer=None, stored_point=None, averaging=None, view=None, zoom=None):
    opts = route(family, quantity, part_id, layer, stored_point, averaging, view, zoom)
    channel = opts.pop("channel")
    state, at, snapshot = select_time(source, state, requested_time)
    known = None
    if channel == "scalar" and family == "shell":
        version = profile(native_executable)["file_version"]
        known = check_pair(snapshot.records, version, state, at, part_id, quantity, layer, stored_point)
    if channel == "node":
        report = node_fringe.run(source, state, output, native_executable, quantity=quantity, **opts)
    elif channel == "thickness":
        report = shell_thickness.run(source, state, output, native_executable, **opts)
    else:
        report = solid_fringe.run(source, state, output, native_executable, **opts)
    snapshot.verify()
    summary = output / "summary.json"
    require(summary.resolve(strict=True) == output.resolve() / summary.name and
            json.loads(summary.read_bytes()) == report and report["status"] == "succeeded"
            and report["state"] == state and report["time"] == at and report["quantity"] == quantity
            and report["part_id"] == part_id and report["units"] == "as_stored",
            "Readback differs from the request")
    if channel == "scalar":
        require(all(report[key] == opts[key] for key in ("family", "stored_point", "layer", "averaging")),
                "Readback selector differs")
        if opts["averaging"] != "none":
            require(report["display"]["status"] == "succeeded"
                    and report["display"]["observed"] == report["averaging"], "Unconfirmed display")
    tensor = check_render(known, report, output)
    labels = fringe_titles.check(source, summary)
    png = Path("work") / "jobs" / report["jobs"]["render"] / "fringe.png"
    require(labels["family_sha256"] == report["family_sha256"] and labels["state"] == state
            and labels["quantity"] == quantity and labels["png_sha256"] == digest(output / png)
            and json.loads(summary.read_bytes()) == report, "Image or result changed")
    snapshot.verify()
    result = dict(status="succeeded", family=family, quantity=quantity, requested_time=requested_time,
                  state=state, time=at, time_offset=None if requested_time is None else at-requested_time,
                  part_id=part_id, units="as_stored", layer=layer, stored_point=stored_point,
                  averaging=report.get("averaging", "none"), view=opts.get("view", "isometric"),
                  zoom=report["zoom"], tensor_match=tensor, labels=labels, image=png.as_posix(), summary_sha256=digest(summary),
                  max_abs_error=report["max_abs_error"], display=report.get("display"),
                  jobs=report["jobs"], scope=report["scope"])
    with (output / "delivery.json").open("x", encoding="utf8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--native-executable", type=Path, required=True)
    frame = parser.add_mutually_exclusive_group(required=True)
    frame.add_argument("--state", type=int)
    frame.add_argument("--time", type=float, dest="requested_time")
    parser.add_argument("--family", choices=("node", "solid", "shell"), required=True)
    parser.add_argument("--quantity", choices=QUANTITIES, required=True)
    parser.add_argument("--part-id", type=int)
    parser.add_argument("--stored-point", type=int)
    parser.add_argument("--layer", choices=solid_fringe.LAYERS)
    parser.add_argument("--averaging", choices=("minmax", "nodal", "none"),
                        help="Full shell sheet defaults to MinMax. Other routes use raw values only.")
    parser.add_argument("--view", choices=VIEWS)
    parser.add_argument("--zoom", type=float)
    print(json.dumps(run(**vars(parser.parse_args())), indent=2, allow_nan=False))
