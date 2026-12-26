"""Verify shell- or solid-connected nodal displacement or velocity using D3plot, SCL and a PNG.

Requires the results extra and explicit LS-PrePost executable. The stored user Part
must contain live shells or live solids. Each referenced node appears once, even at a shared edge.
"""
import argparse
import json
from pathlib import Path

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.family import plan_family
from ls_prepost_mcp.fringe_nodes import (
    CHANNELS,
    OUTPUTS,
    connected,
    program,
    read_vectors,
    run_frame,
    validate_capture,
)
from ls_prepost_mcp.fringe_validation import require
from ls_prepost_mcp.service import Service

__all__ = ['CHANNELS', 'OUTPUTS', 'connected', 'read_vectors', 'program', 'validate_capture', 'run']


def run(source, state, output, native_executable, *, part_id, quantity, zoom=1.2):
    require(quantity in CHANNELS, "Unsupported nodal quantity")
    plan = plan_family(source, guard=root_guard((source.absolute().parent,)))
    source, output = source.resolve(strict=True), output.resolve()
    exe = native_executable.resolve(strict=True)
    require(not output.is_relative_to(source.parent), "Choose a fresh directory outside the result folder")
    snapshot = plan.capture()
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    service = Service(Settings(work, exe, allowed_roots=(source.parent, output)))
    summary = run_frame(service, snapshot, output, exe, state, part_id, zoom, quantity, jobs={})
    (output / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--state", type=int, required=True)
    parser.add_argument("--part-id", type=int, required=True)
    parser.add_argument("--quantity", choices=sorted(CHANNELS), required=True)
    parser.add_argument("--zoom", type=float, default=1.2)
    parser.add_argument("--native-executable", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    print(json.dumps(run(**vars(parser.parse_args())), indent=2, allow_nan=False))
