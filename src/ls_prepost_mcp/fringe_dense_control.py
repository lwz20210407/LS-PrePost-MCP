"""Independent shell-thickness render for dense part averaging in LS-PrePost 4.14."""

import csv
import math
import re

from . import fringe_thickness, fringe_window_shell
from .fringe_dense_projection import needs_dense
from .fringe_dense_window import inspect_pair
from .fringe_shell import require
from .fringe_validation import digest


def _read_control(path, summary, control):
    for name in ("file_version", "family", "family_sha256", "family_files", "part_id",
                 "state", "time", "zoom", "total_in_scope", "alive", "native_rows"):
        require(control[name] == summary[name], f"Control disagrees on {name}")
    require(control["status"] == "succeeded" and control["quantity"] == "thickness"
            and control["averaging"] == "none" and control["deleted"] == summary["deleted"] == 0
            and control["reference_state"] == 1, "Incomplete thickness control")
    require(path.resolve(strict=True) == path and digest(path) == control["sha256"]["thickness.csv"],
            "Changed thickness control table")
    values = {}
    with path.open(encoding="utf8", newline="") as stream:
        for row in csv.DictReader(stream):
            uid, value = int(row["element_id"]), float(row["thickness"])
            require(uid > 0 and uid not in values and int(row["state"]) == summary["state"]
                    and float(row["time"]) == summary["time"] and int(row["part_id"]) == summary["part_id"]
                    and math.isfinite(value) and value > 0 and math.isclose(
                        value, float(row["native_thickness"]), rel_tol=1e-6), "Invalid thickness control row")
            values[uid] = value
    require(len(values) == summary["alive"] and min(values.values()) == control["min"]
            and max(values.values()) == control["max"], "Incomplete control population")
    return values


def _check(png, table, reference, summary, control):
    for path, expected in ((png, summary["sha256"]["fringe.png"]), (table, control["sha256"]["thickness.csv"]),
                           (reference, control["sha256"]["fringe.png"])):
        require(path.resolve(strict=True) == path and digest(path) == expected, "Changed paired display evidence")


def inspect_part(service, snapshot, output, exe, summary, png, mesh, live, native):
    version, mode = summary["file_version"], summary["averaging"]
    require(version == "4.14.0.1" and summary["family"] == "shell" and summary["view"] == "isometric"
            and summary["part_id"] is not None and mode in ("nodal", "minmax"), "Invalid selected shell profile")
    if not needs_dense(mesh[1]):
        return fringe_window_shell.inspect_display(png, summary["image"], version, mode, mesh, live, native)
    # Select the dense path solely from geometry. Never try another proof
    # after a failed color, coverage, registration or independent field check.
    directory = output / "thickness-control"
    directory.mkdir()
    jobs = {}
    try:
        control = fringe_thickness.run_frame(
            service, snapshot, directory, exe, summary["state"], summary["part_id"], summary["zoom"],
            jobs=jobs, expected_version=version, render_mode="private_desktop",
        )
    finally:
        summary["jobs"].update({"control_" + name: job for name, job in jobs.items()})
    require(set(jobs) == {"overview", "history", "render"}
            and all(re.fullmatch("[0-9a-f]{32}", job) for job in jobs.values())
            and len(set(summary["jobs"].values())) == len(summary["jobs"]), "Unexpected control jobs")
    reference = service.settings.workspace / "jobs" / jobs["render"] / "fringe.png"
    table = directory / "thickness.csv"
    values = _read_control(table, summary, control)
    _check(png, table, reference, summary, control)
    result = inspect_pair(png, summary["image"], version, mode, mesh, live, native,
                          reference, control["image"], values)
    _check(png, table, reference, summary, control)
    snapshot.verify()
    result["control"] = {key: control[key] for key in (
        "quantity", "averaging", "family_sha256", "part_id", "state", "time", "zoom", "jobs",
        "live", "min", "max", "max_abs_error", "sha256", "image", "titles",
    )}
    return result
