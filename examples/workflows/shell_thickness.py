"""Verify live shell thickness and its change from the first saved state.

Requires Lasso and an explicit headless LS-PrePost executable. This checks a single
stored user Part, not a through-thickness integration point. The PNG shows current
thickness. Signed thinning in the CSV is relative to each shell's first saved value.
"""
import argparse
import json
from pathlib import Path

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.family import plan_family
from ls_prepost_mcp.fringe_thickness import (
    OUTPUTS,
    check_image,
    program,
    reference,
    run_frame,
    table_file,
    table_values,
    write_changes,
)
from ls_prepost_mcp.fringe_validation import require
from ls_prepost_mcp.service import Service

__all__ = ['OUTPUTS', 'reference', 'table_values', 'program', 'check_image', 'table_file', 'write_changes', 'run']


def run(source, state, output, native_executable, *, part_id, zoom=1.2):
    plan = plan_family(source, guard=root_guard((source.absolute().parent,)))
    source, output = source.resolve(strict=True), output.resolve()
    exe = native_executable.resolve(strict=True)
    require(not output.is_relative_to(source.parent), "Choose a fresh output folder outside the results")
    snapshot = plan.capture()
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    service = Service(Settings(work, exe, allowed_roots=(source.parent, output)))
    summary = run_frame(service, snapshot, output, exe, state, part_id, zoom, jobs={})
    (output / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--state", type=int, required=True)
    parser.add_argument("--part-id", type=int, required=True)
    parser.add_argument("--zoom", type=float, default=1.2)
    parser.add_argument("--native-executable", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    print(json.dumps(run(**vars(parser.parse_args())), indent=2, allow_nan=False))
