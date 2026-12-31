"""Extract registered DEFORC or SECFORC histories by name through MCP.

Example: python -m examples.workflows.discrete_section binout0005 deforc
resultant_moment fresh-dir --ids 1500521. Add --native-executable to
cross-check the selected channel and the entire ID registry via SCLBinout.
"""

import argparse
import asyncio
from pathlib import Path

import numpy as np

from examples.workflows import registered_readback as shared
from ls_prepost_mcp.domain.results import mpp_shards
from ls_prepost_mcp.fringe_validation import require
from ls_prepost_mcp.native_binout_scl import FORCES

# LSDA uses the same five columns for both discrete element types. Keep
# the original CSV labels, even for the rotational aliases.
CHANNELS = {
    "deforc": {
        "displacement": ("translation", "displacement", "DISPLACEMENT"),
        "resultant_force": ("translation", "resultant_force", "RESULTANT_FORCE"),
        "relative_rotation": ("rotation", "displacement", "RELATIVE_ROTATION"),
        "resultant_moment": ("rotation", "resultant_force", "RESULTANT_MOMENT"),
        **{name: ("translation" if name.endswith("_force") else "rotation", name[0] + "_force", token)
           for name, token in FORCES.items()},
    },
    "secforc": {
        "total_force": ("section", "total_force", "FORCE_TOTAL"),
        "total_moment": ("section", "total_moment", "MOMENT_TOTAL"),
        **{name: ("section", name, token) for name, token in FORCES.items()},
    },
}


def selector(database, component):
    entry = CHANNELS.get(database, {}).get(component)
    require(entry, "Choose a supported named discrete or section channel")
    return entry


def groups(database, raw, flags):
    """Admit only static stored IDs and the observed LSDA DEFORC irot layout."""
    ids = shared.selection(raw, None)
    if database == "secforc":
        return {"section": ids}
    # The registered file stores the bit patterns of single-precision
    # 0.0 and 1.0 in an integer vector. Other conventions need evidence.
    require(database == "deforc" and flags is not None and flags.shape == raw.shape and flags.dtype.kind in "iu"
            and np.isin(flags, (0, 1065353216)).all(), "Unsupported or misaligned DEFORC irot flags")
    return {"translation": raw[flags == 0].tolist(), "rotation": raw[flags == 1065353216].tolist()}


def reference(owner, database, component, requested):
    """Read the raw ID axis, clock and signed stored column without interpolation."""
    from lasso.dyna import Binout

    group, column, _ = selector(database, component)
    db = mpp_shards._open(Binout, owner)
    available = set(db.read(database))
    require({"ids", "time", column} <= available, "Missing registered binout column or entity IDs")
    raw = np.asarray(db.read(database, "ids"))
    flags = np.asarray(db.read(database, "irot")) if database == "deforc" and "irot" in available else None
    registry = groups(database, raw, flags)
    require(registry[group], "No stored IDs for this discrete or section channel")
    ids = shared.selection(np.asarray(registry[group]), requested)
    require(len(ids) <= 1000, "Select fewer binout entities")
    clock = np.asarray(db.read(database, "time"))
    require(clock.ndim == 1 and len(clock) and len(clock) * len(raw) <= 1_000_000
            and np.isfinite(clock).all() and (np.diff(clock) > 0).all(), "Invalid or oversized binout clock")
    stored = np.asarray(db.read(database, column))
    if stored.shape == clock.shape and raw.size == 1:
        stored = stored[:, None]
    require(stored.shape == (len(clock), len(raw)), "Stored values do not align with the entity registry")
    columns = {uid: i for i, uid in enumerate(raw.tolist())}
    indexes = [columns[uid] for uid in ids]
    values = stored[:, indexes].astype(float).T
    require(np.isfinite(values).all(), "Nonfinite stored sample")
    return dict(branch=None, registry=raw.tolist(), groups=registry, ids=ids, time=clock.astype(float),
                stored_columns=indexes, values=values)


async def run(source, database, component, output, ids=None, units="as_stored", time_units="as_stored",
              profile="compact", native_executable=None):
    group, column, _ = selector(database, component)
    async with shared.connect(source, output, units, time_units, profile, native_executable) as client:
        owners = mpp_shards.catalog(client.source)["entries"].get(database, [])
        require(len(owners) == 1, "Supply one unambiguous DEFORC or SECFORC shard")
        owner = client.owner(owners[0])
        record = reference(owner, database, component, ids)
        reader = await client.extract(owner, database, column, units, time_units, record)
        clock = record["time"]
        summary = dict(
            profile=profile, database=database, component=component, column_name=column, group=group,
            units=units, time_units=time_units, states=len(clock), time_range=[float(clock[0]), float(clock[-1])],
            sources={p.name: r["sha256"] for p, r in client.files.items()}, owner=owner.name,
            registered={kind: len(v) for kind, v in record["groups"].items()}, reader=reader,
            scope="Stored column values with declared units. No vector norm, basis change or unit conversion.",
            native_run=bool(client.executable),
        )
        if client.executable:
            from examples.workflows import discrete_section_scl as scl

            summary["native"] = await client.observe(
                owner, database, lambda staged: scl.program(staged, database, component, record),
                lambda job, work, exe, config, code: scl.verify(job, work, exe, config, code, record))
    return shared.save(output.resolve(), summary, [reader])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("database", choices=CHANNELS)
    parser.add_argument("component", help="DEFORC " + ", ".join(CHANNELS["deforc"])
                        + " / SECFORC " + ", ".join(CHANNELS["secforc"]))
    parser.add_argument("output", type=Path)
    parser.add_argument("--ids", type=int, nargs="+", help="Stored IDs of the selected type, default all")
    parser.add_argument("--units", default="as_stored")
    parser.add_argument("--time-units", default="as_stored")
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    parser.add_argument("--native-executable", type=Path)
    args = parser.parse_args()
    asyncio.run(run(**vars(args)))
    print(args.output / "summary.json")
