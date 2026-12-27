"""Compare named NCFORC curves for both sides of one contact using MCP.

Accepts paired LSDA branches with explicit, disjoint node registries. Run
python -m examples.workflows.nodal_contact binout 1 y_force new-dir
--master 4172 --slave 240. Native execution requires --native-executable.
"""

import argparse
import asyncio
import re
from pathlib import Path

import numpy as np

from examples.workflows import registered_readback as shared
from examples.workflows.registered_readback import family as family
from examples.workflows.registered_readback import selection as selection
from ls_prepost_mcp.domain.results import mpp_shards
from ls_prepost_mcp.fringe_validation import require

SIDES = ("master", "slave")
COMPONENTS = {"x_force": "FORCE_X", "y_force": "FORCE_Y", "z_force": "FORCE_Z", "pressure": "PRESSURE"}


def branches(catalogue, contact):
    require(type(contact) is int and 1 <= contact <= 2_000_000_000, "Specify a positive contact ID")
    result = {}
    owners = set()
    for key, names in catalogue.items():
        match = re.fullmatch(r"ncforc/(master|slave)_([0-9]{1,10})", key)
        if not match or int(match[2]) != contact:
            continue
        require(match[1] not in result and len(names) == 1, "Ambiguous or split NCFORC branch")
        result[match[1]] = key.partition("/")[2]
        owners.update(names)
    require(set(result) == set(SIDES) and len(owners) == 1, "Both sides must belong to the same binout shard")
    return result, owners.pop()


def reference(owner, names, component, requested):
    """Read original LSDA records before invoking the MCP exporter. Do not interpolate."""
    from lasso.dyna import Binout

    require(component in COMPONENTS, "Choose a stored NCFORC force component or pressure")
    db = mpp_shards._open(Binout, owner)
    records = {}
    for side in SIDES:
        path = ("ncforc", names[side])
        raw = np.asarray(db.read(*path, "ids"))
        selected = selection(raw, requested[side])
        clock = np.asarray(db.read(*path, "time"))
        require(clock.ndim == 1 and len(clock) and len(clock) * len(raw) <= 1000000
                and np.isfinite(clock).all() and (np.diff(clock) > 0).all(), "Invalid or oversized NCFORC clock")
        stored = np.asarray(db.read(*path, component))
        if stored.shape == clock.shape and raw.size == 1:
            stored = stored[:, None]
        require(stored.shape == (len(clock), len(raw)), "NCFORC values do not align with the node registry")
        columns = {uid: i for i, uid in enumerate(raw.tolist())}
        indexes = [columns[k] for k in selected]
        values = stored[:, indexes].astype(float).T
        require(np.isfinite(values).all(), "Nonfinite stored NCFORC sample")
        records[side] = dict(registry=raw.tolist(), ids=selected, stored_columns=indexes, branch=names[side],
                             values=values, time=clock.astype(float))
    main, other = (records[key] for key in SIDES)
    require(not set(main["registry"]).intersection(other["registry"]),
            "A node on both sides cannot be identified by contact ID and node ID alone")
    require(np.array_equal(main["time"], other["time"]), "The two NCFORC time axes differ")
    width = len(main["ids"]) + len(other["ids"])
    require(width <= 1000 and width * len(main["time"]) <= 1000000, "Select fewer NCFORC nodes")
    return records


def verify_reader(job, work, owner, component, units, time_units, record):
    return shared.verify_reader(job, work, owner, "ncforc", component, units, time_units, record)


async def run(source, contact, component, output, master=None, slave=None, units="as_stored",
              time_units="as_stored", profile="compact", native_executable=None):
    async with shared.connect(source, output, units, time_units, profile, native_executable) as client:
        names, owner_name = branches(mpp_shards.catalog(client.source)["entries"], contact)
        owner = client.owner(owner_name)
        records = reference(owner, names, component, {"master": master, "slave": slave})
        clock = records["master"]["time"]
        summary = dict(profile=profile, database="ncforc", contact=contact, component=component, column_name=component,
                       units=units, time_units=time_units, states=len(clock), time_range=[float(clock[0]), float(clock[-1])],
                       sources={p.name: r["sha256"] for p, r in client.files.items()}, owner=owner.name, sides={},
                       scope="Stored nodal values only. No coordinate, contact area or unit conversion.",
                       native_run=bool(client.executable))
        for side in SIDES:
            summary["sides"][side] = await client.extract(owner, "ncforc", component, units, time_units, records[side])
        if client.executable:
            from examples.workflows import nodal_contact_scl as scl

            summary["native"] = await client.observe(
                owner, "contact", lambda staged: scl.program(staged, contact, component, records),
                lambda job, work, exe, config, code: scl.verify(job, work, exe, config, contact, code, records))
    return shared.save(output.resolve(), summary, summary["sides"].values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("contact", type=int)
    parser.add_argument("component", choices=COMPONENTS)
    parser.add_argument("output", type=Path)
    for side in SIDES:
        parser.add_argument("--" + side, type=int, nargs="+", help=f"Stored {side} node IDs, default all")
    parser.add_argument("--units", default="as_stored")
    parser.add_argument("--time-units", default="as_stored")
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    parser.add_argument("--native-executable", type=Path)
    args = parser.parse_args()
    asyncio.run(run(**vars(args)))
    print(args.output / "summary.json")
