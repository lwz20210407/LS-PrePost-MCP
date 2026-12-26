"""Check fixed-range shell display averaging on a visible sheet, without launching LS-PrePost.

Use a completed averaging probe. Element values and the legend always refer to the
raw field. Only clear interior color bands discriminate display modes. No claims
about exact interpolated values or hidden, deleted or cross-material interfaces.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

import numpy as np

from examples.workflows.fringe_readback import compare
from examples.workflows.fringe_titles import verify_titles
from examples.workflows.solid_fringe import (
    READERS,
    digest,
    require,
    stored_layout,
    verify_batch,
)
from ls_prepost_mcp import fringe_shell
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.domain.results.family import reading_family
from ls_prepost_mcp.fringe_shell import (
    MODES,
    candidate_pixels,
    classify,
    measure,
    vertex_values,
)
from ls_prepost_mcp.gui_fringe import parse_field
from ls_prepost_mcp.native import commands as nc

__all__ = ['MODES', 'vertex_values', 'candidate_pixels', 'measure', 'classify', 'check']


def averaging_program(s, time, bounds, quantity, layer, point, mode, *, avg_opt=0, legacy_spelling=False):
    require(type(legacy_spelling) is bool and (not legacy_spelling or mode == "nodal"),
            "Only the historical Nodal control has a legacy spelling")
    scl, commands = fringe_shell.averaging_program(s, time, bounds, quantity, layer, point, mode,
                                                   avg_opt=avg_opt)
    if legacy_spelling:
        commands = commands.replace(nc.averaging("nodal"), "range avgfrng nodal")
    return scl, commands


def check(source, capture):
    report = json.loads(capture.read_bytes())
    state, time = report["state"], report["time"]
    mode, field = report["averaging"], report["quantity"]
    # Original probe files used the literal command token. New receipts separate
    # the user-facing mode from the spelling used for the negative control.
    legacy = report.get("legacy_spelling", mode == "nodal")
    if mode == "node":
        mode = "nodal"
    avg_opt = report.get("avg_opt", 0)
    point, layer = report["stored_point"], report["layer"]
    version, job = report["file_version"], report["job_id"]
    require(report["status"] == "raw_verified" and re.fullmatch("[0-9a-f]{32}", job)
            and field in READERS and mode in (*MODES, "default"), "Invalid averaging probe")
    folder = capture.resolve(strict=True).parent / "work" / "jobs" / job
    png, csv, marker = (folder / key for key in ("fringe.png", "native.csv", "field-ready.txt"))

    def verify_outputs():
        for path in (png, csv, marker):
            require(path.resolve(strict=True) == path and digest(path) == report["hashes"][path.name],
                    "Changed or redirected output")

    verify_outputs()
    with reading_family(source, guard=root_guard((source.absolute().parent,))) as reader:
        files = sorted((Path(r["path"]).name, r["sha256"]) for r in reader.snapshot.records)
        fingerprint = hashlib.sha256("".join(f"{k}\t{v}\n" for k, v in files).encode()).hexdigest()
        require(fingerprint == report["source_sha256"], "Wrong source result family")
        data = lb.field(source, "shell", READERS[field], state=state-1, mask="all", stored_point=point)
        require(data["time"] == time and data["sampling"]["index"] == point and np.all(data["alive"]),
                "Expected live shells and the requested layer and time")
        key = "element_shell_" + ("effective_plastic_strain" if field == "effective_plastic_strain" else "stress")
        db = reader.open(state_array_filter=["timesteps", "node_displacement", "element_shell_is_alive", key])
        a = {str(getattr(k, "value", k)): v for k, v in db.arrays.items()}
        values = {int(k): float(v) for k, v in zip(data["ids"], data["values"], strict=True)}
        stored_layout(a, "shell", field, state, time, None, data["sampling"]["count"], values)
        bounds = [min(values.values()), max(values.values())]
        require(bounds == report["range"], "Unexpected display limits")
        scl, commands = averaging_program(state, time, bounds, field, layer, point, mode,
                                          avg_opt=avg_opt, legacy_spelling=legacy)
        require(verify_batch(folder, scl, commands) == version, "Unexpected native version")
        rows, total = parse_field(csv, marker, "shell", field, state, time, range(1, 2_000_000_001))
        native = {uid: value for _, _, uid, _, value in rows}
        require(total == len(values) and native.keys() == values.keys(), "Wrong raw fringe population")
        labels, image = verify_titles(db.header, png, version, field, state, "shell", scl, avg_opt=avg_opt)
        for items in (native, values):
            require(not compare(image, time=time, values=items, quantity=field), "Raw image labels disagree")
        mesh = fringe_shell.geometry(a, state)
    result = fringe_shell.inspect_display(png, image, version, mode, mesh, values, native)
    verify_outputs()
    command = next((line for line in commands.splitlines() if line.startswith("range avgfrng ")), None)
    result.update(file_version=version, avg_opt=avg_opt, legacy_spelling=legacy, command=command,
                  state=state, time=time, labels=labels, layer=layer,
                  stored_point=point, job_id=job, family_sha256=fingerprint, hashes=report["hashes"])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--capture", type=Path, required=True, help="Path to the original probe.json")
    output = check(**vars(parser.parse_args()))
    print(json.dumps(output, indent=2, allow_nan=False))
    raise SystemExit(int(output["status"] == "rejected"))
