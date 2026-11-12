"""Explicit own-data binary materialization; never rename CSV/NPZ to d3plot.

The committed JSON is the literal source specification, not a result oracle.
The LASSO writer emits a genuine d3plot family; every emitted member is hashed
by Workspace along with the original specification. Optional SDK imports stay
inside this positive-fixture path, so SDK-free graders remain executable.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

from .scenario import Materializer


def materialize(root: Path, item: Materializer) -> list[Path]:
    if item.kind != "lasso_d3plot":
        raise ValueError(f"Unknown materializer {item.kind}")
    from lasso.dyna import ArrayType, D3plot

    spec = json.loads((root / item.fixture).read_text(encoding="utf8"))
    if spec["schema"] != "i09-own-d3plot/v1":
        raise ValueError("Unknown own-data d3plot specification")
    output = root / item.output
    if any(root.glob(item.output + "*")):
        raise ValueError("Materializer refuses an existing family prefix")
    plot = D3plot()
    arrays = plot.arrays
    arrays[ArrayType.global_timesteps] = np.asarray(spec["time"], dtype=float)
    arrays[ArrayType.node_ids] = np.arange(1, 9)
    arrays[ArrayType.node_coordinates] = np.asarray([
        [0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
        [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]], dtype=float)
    arrays[ArrayType.part_ids] = np.asarray(spec["part_ids"])
    for family, width in (("solid", 8), ("shell", 4)):
        data = spec[family]
        arrays[getattr(ArrayType, f"element_{family}_ids")] = np.asarray(data["ids"])
        arrays[getattr(ArrayType, f"element_{family}_part_indexes")] = np.asarray(data["part_indexes"])
        arrays[getattr(ArrayType, f"element_{family}_node_indexes")] = np.tile(np.arange(width), (len(data["ids"]), 1))
        arrays[getattr(ArrayType, f"element_{family}_stress")] = np.asarray(data["stress"], dtype=float)[:, :, None, :]
        arrays[getattr(ArrayType, f"element_{family}_is_alive")] = np.asarray(data["alive"], dtype=float)
    plot.write_d3plot(str(output))
    paths = sorted(root.glob(item.output + "*"))
    if not paths or output not in paths or any(
        not re.fullmatch(re.escape(item.output) + r"\d*", p.name)
        or p.is_symlink() or not p.is_file() or p.resolve().parent != root.resolve() for p in paths
    ):
        raise ValueError("Unexpected materialized family member")
    # Exercise the genuine binary reader, independent of production extraction.
    readback = D3plot(str(output))
    if not np.array_equal(readback.arrays[ArrayType.global_timesteps], np.asarray(spec["time"])):
        raise ValueError("Materialized d3plot time axis did not round trip")
    return paths
