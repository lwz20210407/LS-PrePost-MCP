"""Apply four boundary and load definitions on a copy of the public FRF shell plate."""

import argparse
import asyncio
import copy
from pathlib import Path

import numpy as np

from examples.workflows import include_impact as impact
from examples.workflows.engineering_request import call, connect, require
from examples.workflows.fixture_roundtrip import reopen_export
from examples.workflows.surface_sets import digest, query
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model import KeywordDeck, geometry
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.native.versions import require_capability
from ls_prepost_mcp.service import Service

SOURCE = "8d643b9df90d94850eb29ce5b5249cbf708145830463845851be07fa9eb86c8a"
EXPECTED = dict(expected_counts=dict(nodes=651, elements=600), expected_part_ids=[1])
BOUNDARIES = {
    "*BOUNDARY_SPC_SET": dict(nsid=3, cid=0, dofx=1, dofy=1, dofz=1, dofrx=1, dofry=1, dofrz=1),
    "*BOUNDARY_PRESCRIBED_MOTION_SET": dict(nsid=4, dof=3, vad=2, lcid=2, sf=-.001, death=1e28, birth=0.),
    "*LOAD_NODE_SET": dict(nsid=5, dof=3, lcid=2, sf=-5., cid=0, m1=0, m2=0, m3=0),
    "*LOAD_BODY_Z": dict(lcid=2, sf=9.81, lciddr=0, xc=0., yc=0., zc=0., cid=0),
}
MOTION = "*BOUNDARY_PRESCRIBED_MOTION_SET"
FRF = "*FREQUENCY_DOMAIN_FRF"
CURVE_HEADER = dict(sidr=0, sfa=1., sfo=1., offa=0., offo=0., dattyp=0, lcint=0)
UNITS = "m-kg-s"
EDGE = dict(kind="plane", origin=[0., 0., 0.], normal=[1., 0., 0.], tolerance=1e-7)
DRIVEN = dict(kind="box", minimum=[.35999, .001, -.0001], maximum=[.36001, .239, .0001])
CENTER = dict(kind="sphere", center=[.18, .12, 0.], radius=1e-5)
SELECTORS = {sid: dict(entity_type="node", predicate=p) for sid, p in [(3, EDGE), (4, DRIVEN), (5, CENTER)]}
TARGETS = {1: [131], 2: [131, 651], 3: list(range(1, 622, 31)), 4: list(range(62, 621, 31)), 5: [326]}
RAMP = [[0., 0.], [.005, .5], [.01, 1.], [.03, 1.]]


def build_edits(units):
    if units != UNITS:
        raise ValueError("Declare m-kg-s explicitly. This workflow does not convert units")
    add = dict(op="add_boundary", units=units)
    return copy.deepcopy([
        dict(add, kind="spc", target=dict(selector=SELECTORS[3]), dofs="all"),
        dict(add, kind="prescribed_motion", target=dict(selector=SELECTORS[4]),
             dof="z", motion="displacement", curve=dict(points=RAMP), sf=-.001),
        dict(add, kind="nodal_load", target=dict(selector=SELECTORS[5]), dof="z", curve=dict(lcid=2), sf=-5.),
        dict(add, kind="gravity", direction="z", curve=dict(lcid=2), sf=9.81),
    ])


def fields(deck, block):
    rows = deck.layout(block).rows
    require(len(rows) <= 1, f"Unexpected repeated record in {block.name}")
    values = deck.fields(block, row=rows[0] if rows else None)
    record = {}
    for field in values:
        require(field.name not in record, f"Duplicate field {field.name}")
        record[field.name] = field.value
    return record


def verify_boundaries(records):
    require(set(records) == set(BOUNDARIES), "Unexpected load or boundary keywords")
    vid = records[MOTION].get("vid")
    for keyword, wanted in BOUNDARIES.items():
        observed = records[keyword]
        if keyword == MOTION:
            require("vid" in observed and (vid is None or type(vid) is int and vid == 0), "Unexpected motion VID")
            observed = {key: value for key, value in observed.items() if key != "vid"}
        require(observed == wanted and all(type(value) is type(wanted[key]) for key, value in observed.items()),
                f"Changed load or constraint fields in {keyword}")
    return vid


def verify_sets(sets, original=False):
    expected = {k: v for k, v in TARGETS.items() if not original or k < 3}
    require(sets == expected and all(type(i) is int for k, ids in sets.items() for i in [k, *ids]),
            "Changed set ID, member or order")
    return {str(sid): dict(count=len(ids), ordered_sha256=digest(ids)) for sid, ids in sorted(sets.items())}


def verify_curves(points, headers, original):
    ids = {1} if original else {1, 2}
    require(set(points) == set(headers) == ids and all(type(i) is int for i in points)
            and len(points[1]) == 12, "Missing, changed or extra curve")
    require(headers[1] == CURVE_HEADER and np.isfinite(points[1]).all(), "Source damping curve changed")
    if not original:
        require(points[2] == RAMP and set(headers[2]) == set(CURVE_HEADER), "Incorrect load ramp")
        for key, value in headers[2].items():
            require(value is None or value == CURVE_HEADER[key], f"Unexpected load curve {key}")


def readback(path, original=False):
    with confined(root_guard((path.parent,))):
        deck = KeywordDeck.load(path, max_references=0)
        require(not deck.warnings and not deck.references(True).dangling(), "Unexpected deck diagnostics")
        ids, xyz = geometry.nodes(deck)
        eids, pids, cells = geometry.elements(deck, "*ELEMENT_SHELL", 4)
        require(sorted(ids) == list(range(1, 652)) and sorted(eids) == list(range(1, 601)) and set(pids) == {1}
                and set(cells.flat) == set(ids) and np.isfinite(xyz).all(), "Wrong plate mesh")
        sets, curves, headers, records = {}, {}, {}, {}
        for block in deck.iter_blocks():
            name = block.name
            if name.startswith("*SET_"):
                require(name == "*SET_NODE_LIST", "Unexpected set type")
                uid = deck.get(block, "sid").value
                require(uid not in sets, "Duplicate node set")
                sets[uid] = deck.members(block)
            elif name.startswith("*DEFINE_CURVE"):
                require(name == "*DEFINE_CURVE", "Unexpected curve type")
                uid = deck.get(block, "lcid").value
                require(uid not in curves, "Duplicate curve")
                curves[uid] = [list(pair) for pair in deck.points(block)]
                headers[uid] = {key: deck.get(block, key).value for key in CURVE_HEADER}
            elif name.startswith(("*BOUNDARY_", "*LOAD_", "*FREQUENCY_DOMAIN_")):
                require(name not in records, f"Repeated keyword {name}")
                records[name] = fields(deck, block)
        require(FRF in records, "Missing original FRF definition")
        frf = records.pop(FRF)
        require((frf["n1"], frf["n2"], frf["lcdam"]) == (131, 2, 1), "Wrong FRF references")
        verify_curves(curves, headers, original)
        info = dict(sets=verify_sets(sets, original), damping_sha256=digest(curves[1]),
                    damping=curves[1], frf_sha256=digest(frf))
        if original:
            require(not records, "Unexpected existing load or constraint")
        else:
            info.update(vid=verify_boundaries(records), ramp_header=headers[2], ramp_sha256=digest(curves[2]))
        return xyz[np.argsort(ids)], cells[np.argsort(eids)], info


def damping_differences(expected, observed, *, native):
    """Constrain this fixture's two scientific-notation ordinates to exact binary32 formatting."""
    require(len(expected) == len(observed) == 12, "Wrong original damping curve length")
    changes = []
    for (x, y), (u, v) in zip(expected, observed, strict=True):
        require(x == u and np.isfinite([x, y, u, v]).all(), "Changed original damping abscissa or invalid point")
        if y == v:
            continue
        require(native and (x, y) in ((13., .00072), (14., .00083))
                and v == float(format(float(np.float32(y)), ".10e")) and np.float32(y) == np.float32(v),
                "Changed original damping ordinate")
        changes.append(dict(x=x, original=y, exported=v, absolute_error=abs(v - y)))
    return changes


def compare(source, path, *, native):
    xyz, conn, base = source
    after, cells, info = readback(path)
    delta = float(np.max(np.abs(after - xyz)))
    require(np.array_equal(conn, cells) and delta <= (1e-7 if native else 0.), "Topology or coordinates changed")
    require(info["frf_sha256"] == base["frf_sha256"], "Changed original FRF definition")
    differences = damping_differences(base["damping"], info.pop("damping"), native=native)
    return dict(info, max_coordinate_error=delta, damping_changes=differences)


async def selections(session, profile, path, *, by_set):
    result = {}
    for sid, selector in SELECTORS.items():
        if by_set:
            selector = dict(entity_type="node", predicate=dict(kind="sets", set_type="node", ids=[sid]))
        _, result[str(sid)] = await query(session, profile, path, selector, TARGETS[sid])
    return result


async def run(source, output, units, profile="compact", native_executable=None):
    edits = build_edits(units)
    source, output = impact._local(source), impact._local(output)
    require(source.name == "frf_plate_damping.k" and source.is_file() and source.stat().st_size == 100266
            and not output.is_relative_to(source.parent) and impact._sha(source) == SOURCE,
            "Supply the unmodified public plate and a separate output directory")
    require(profile in ("full", "compact"), "Unexpected profile")
    exe = impact._local(native_executable) if native_executable else None
    caps = require_capability(exe, "batch") if exe else None
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    work.mkdir()
    model = work / source.name
    with model.open("xb") as f:
        f.write(source.read_bytes())
    require(impact._sha(model) == SOURCE, "Staging changed the source")
    base = readback(model, original=True)
    service = Service(Settings(work, exe))
    report = dict(profile=profile, source_sha256=SOURCE, declared_units=units, solver_run=False, native=None,
                  connectivity_sha256=digest(base[1].tolist()), boundaries=BOUNDARIES)
    async with connect(work, profile, exe) as session:
        report["selection_jobs"] = await selections(session, profile, model, by_set=False)
        result = JobResult.model_validate(await call(session, profile, "create_entities", model=str(model),
                                                       entities=edits))
        job = service.jobs.get(result.job_id)
        require(result.operation == "create_entities" and result.status == "succeeded"
                and job["parameters"] == dict(model=str(model), edits=edits)
                and job["result"] == result.model_dump(mode="json") and result.check_status == "passed"
                and [(s["edit"], s["op"], s["units"], s["keyword"]) for s in result.data["summaries"]]
                == [(i, "add_boundary", units, key) for i, key in enumerate(BOUNDARIES)]
                and len(result.data["changes"]) == 9 and all(c["exact"] is True for c in result.data["changes"])
                and not result.data["new_dangling"],
                "Unverified boundary transaction")
        edited = work / "jobs" / result.job_id / "deck" / model.name
        item, = result.artifacts
        require(edited == edited.resolve(strict=True) == Path(item.path) == Path(result.data["main"])
                and item.verification == "verified" and impact._sha(edited) == item.sha256
                and edited.stat().st_size == item.size_bytes and Path(item.metadata["source"]) == model,
                "Unverified edited model")
        report.update(create_job=result.job_id, edited_sha256=item.sha256, host=compare(base, edited, native=False),
                      set_queries=await selections(session, profile, edited, by_set=True))
        if exe:
            out, proof = await reopen_export(service, session, profile, edited, caps, EXPECTED)
            report["native"] = dict(proof, export=compare(base, out, native=True),
                                    set_queries=await selections(session, profile, out, by_set=True))
    require(impact._sha(source) == impact._sha(model) == SOURCE and impact._sha(edited) == item.sha256,
            "A source or generated deck changed")
    report["status"] = "native_export_verified" if exe else "host_only"
    if exe and report["native"]["export"]["damping_changes"]:
        report["status"] = "native_export_with_precision_change"
    impact._write(output / "report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--units", choices=(UNITS,), required=True, help="Explicit example convention, no conversion")
    parser.add_argument("--profile", choices=("full", "compact"), default="compact")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--native-executable", type=Path, help="Opt in to raw save, reopen and native export")
    report = asyncio.run(run(**vars(parser.parse_args())))
    print(report["status"], len(report["boundaries"]), "definitions", report["profile"])


if __name__ == "__main__":
    main()
