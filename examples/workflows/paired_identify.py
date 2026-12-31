"""Identify a live element across an explicit keyword/d3plot pair and verify its stress and geometry."""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import os
import sys
from pathlib import Path

import numpy as np
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows.engineering_request import ROOT, call, require
from examples.workflows.macro_pick import digest
from examples.workflows.paired_context import expected_context, identify_context
from examples.workflows.selector_states import paired_mesh
from ls_prepost_mcp.core.contracts import JobResult, Selector
from ls_prepost_mcp.domain.model import KeywordDeck, geometry, quality
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.operations import inspect_loaded_deck
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.domain.results.export import read_field
from ls_prepost_mcp.domain.results.family import plan_family, reading_family
from ls_prepost_mcp.entity_query import keyword_part_rows
from ls_prepost_mcp.post_backend import selected_database


def declaration(deck, family, part_id):
    """Only attribute material and section IDs to explicitly declared, unique keyword cards."""
    info = inspect_loaded_deck(deck)
    info["parts"] = keyword_part_rows(deck, info)
    require(not deck.warnings, "Incomplete keyword declarations")

    def find(name, key, uid):
        rows = info[name]
        require(type(uid) is int and uid > 0 and all(type(r.get(key)) is int for r in rows),
                f"Unresolved {key} declaration")
        found = [row for row in rows if row[key] == uid]
        require(len(found) == 1, f"Missing or duplicate {key} {uid}")
        row = found[0]
        return dict(id=uid, keyword=row["keyword"], line=row["line"],
                    file=Path(row["file"]).relative_to(deck.main.path.parent).as_posix()), row

    part, row = find("parts", "pid", part_id)
    mat, _ = find("materials", "mid", row.get("mid"))
    sec, _ = find("sections", "secid", row.get("secid"))
    key = "*SECTION_" + family.upper()
    require(sec["keyword"] in (key, key + "_TITLE"), "Incompatible section family")
    require(not mat["keyword"].startswith(("*MAT_RIGID", "*MAT_NULL")), "Rigid/null stress is not admitted")
    return dict(part=part, material=mat, section=sec, source="keyword declaration only")


def metrics(family, nodes, xyz):
    """Use the P09 definitions on one normalized cell, preserving signed measures."""
    points = np.asarray([xyz], dtype=float)
    n = len(set(nodes))
    require(points.shape == (1, len(nodes), 3) and np.isfinite(points).all(), "Invalid element coordinates")
    if family == "solid" and len(nodes) == n == 8:
        values = quality._hex_metrics(points)
    elif family == "solid" and len(nodes) == 8 and n == 4 and nodes[4:] == [nodes[3]] * 4:
        values = quality._tet_metrics(points[:, :4])
    elif family == "shell" and len(nodes) == 4 and (n == 4 or (n == 3 and nodes[2] == nodes[3])):
        values = quality._shell_metrics(points, np.array([n == 3]))
    else:
        raise ValueError("Only Hex8, padded Tet4, Quad4 and normalized Tri3 are supported")
    require(all(np.isfinite(x).all() for x in values.values()), "Nonfinite element metric")
    return {key: float(v[0]) for key, v in values.items()}


def mises(stress):
    xx, yy, zz, xy, yz, zx = map(float, stress)
    return math.sqrt(((xx-yy)**2 + (yy-zz)**2 + (zz-xx)**2)/2 + 3*(xy*xy + yz*yz + zx*zx))


def reference(deck, arrays, family, eid, state, point):
    tables, mesh = paired_mesh(deck, arrays)
    ids, owners, conn = tables[family]
    idx = int(lb._index(ids, [eid], family)[0])
    pid, nodes = int(owners[idx]), conn[idx].tolist()
    cards = declaration(deck, family, pid)
    flags = np.asarray(arrays.get(lb.FAMILIES[family][1]))
    require(flags.shape == (1, ids.size) and flags.dtype.kind in "biuf" and np.isfinite(flags).all()
            and (flags >= 0).all() and np.equal(flags, np.floor(flags)).all() and flags[0, idx] > 0,
            "A stored, active element is required")
    keep = (owners == pid) & (flags[0] != 0)
    stress, _ = lb._element_values(arrays, family, "stress", point)
    require(stress.shape == (1, ids.size, 6) and np.isfinite(stress[0, keep]).all(),
            "Stored stress cannot be associated with active geometry")
    require("node_displacement" in arrays, "Deformed coordinates must be stored")
    k_ids, k_xyz = geometry.nodes(deck)
    loc = lb._index(arrays["node_ids"], nodes, "node")
    xyz = dict(keyword=k_xyz[lb._index(k_ids, nodes, "node")],
               reference=arrays["node_coordinates"][loc].astype(float),
               current=arrays["node_displacement"][0, loc].astype(float))
    grades = {k: metrics(family, nodes, v) for k, v in xyz.items()}
    extras = sorted({b.name for b in deck.blocks("*ELEMENT*")
                     if b.name not in {"*ELEMENT_SOLID", "*ELEMENT_SHELL"}})
    summary = dict(family=family, element_id=eid, part_id=pid, declarations=cards, mesh=mesh,
                   other_element_keywords=extras,
                   node_ids=nodes, coordinates={k: v.tolist() for k, v in xyz.items()},
                   displacement=(xyz["current"] - xyz["reference"]).tolist(),
                   geometry=grades, definitions={k: quality.DEFINITIONS[k] for k in grades["reference"]},
                   state=state, time=float(lb._times(arrays)[0]), units="as_stored",
                   sampling=lb._sampling(arrays, family, "stress", point), active_count=int(keep.sum()))
    return summary, ids[keep], stress[0, keep]


def checked_csv(job, work):
    checks = {"input_family_unchanged", "mask_applied"} if job.operation == "extract_field" else {
        "input_family_unchanged", "output_identity", "entities_complete"}
    require(job.status == "succeeded" and not job.error and job.backend == lb.backend()
            and {c.name for c in job.checks if c.status == "passed"} >= checks
            and len(job.artifacts) == 1, f"Result extraction failed: {job.error}")
    artifact, = job.artifacts
    path = Path(artifact.path)
    root_guard((work,))(path)
    require(path.resolve(strict=True).parent == work / "jobs" / job.job_id
            and artifact.kind == "csv" and artifact.verification == "verified"
            and digest(path) == artifact.sha256, "Output identity changed")
    return path


def verify_field(job, work, summary, ids, values):
    saved = read_field(checked_csv(job, work))
    data, meta = job.data, saved["meta"]
    expected = dict(quantity="stress", family=summary["family"], components=list(lb.STRESS),
                    units="as_stored", coordinate_system="as stored", part_ids=[summary["part_id"]],
                    state=summary["state"], state_index_base=1, time=summary["time"], sampling=summary["sampling"])
    require(job.operation == "extract_field" and all(data[k] == meta[k] == v for k, v in expected.items())
            and data["row_count"] == meta["rows"] == len(ids)
            and data["mask_policy"] == meta["mask_policy"] and data["mask_policy"]["mode"] == "alive"
            and data["mask_policy"]["deletion_status"] == "stored", "Q03 metadata mismatch")
    require(np.array_equal(ids, saved["ids"]) and np.array_equal(values, saved["values"])
            and saved["alive"].all(), "Active Part stress rows differ from source")
    row = saved["values"][lb._index(ids, [summary["element_id"]], summary["family"])[0]]
    return dict(stress=dict(zip(lb.STRESS, row.tolist(), strict=True)), von_mises=mises(row))



def _keyword_coverage(extras, job):
    """The paired mesh and keyword reader must agree about beam endpoints."""
    require(set(extras) <= {"*ELEMENT_BEAM", "*ELEMENT_MASS_PART"}, "Unexpected connectivity gap")
    if "*ELEMENT_BEAM" in extras:
        require(job.data.get("beam_scope") ==
                "Plain *ELEMENT_BEAM N1/N2 endpoints only; no orientation nodes or section geometry",
                "Missing beam endpoint verification")
    else:
        require("beam_scope" not in job.data, "Unexpected beam endpoint claim")
    # MASS_PART is attached to the part without contributing corner connectivity.
    omitted = ["*ELEMENT_MASS_PART"] if "*ELEMENT_MASS_PART" in extras else []
    warning = "Ownership/bounds omit unsupported element connectivity"
    require(job.data.get("omitted_element_keywords", []) == omitted
            and list(job.warnings) == ([warning] if omitted else [])
            and job.status == ("partial" if omitted else "succeeded"), "Unexpected connectivity gap")


async def identify(session, profile, path, kind, info):
    binary = kind == "d3plot"
    cfg = dict(configuration="deformed", state=info["state"], validity="alive") if binary else {}
    selector = Selector(entity_type=info["family"], predicate=dict(kind="ids", ids=[info["element_id"]]), **cfg)
    extra = dict(quantity="von_mises", units="as_stored", stored_point=info["sampling"]["index"]) if binary else {}
    payload = await call(session, profile, "query_entities", path=str(path), source_kind=kind,
                         selector=selector.model_dump(mode="json"), **extra)
    job = JobResult.model_validate(payload)
    allowed = {"Material user IDs are unavailable for one or more identified Parts; no numeric fallback was used",
               "d3plot does not identify keyword material/section user IDs; no neighboring model was loaded"}
    if not binary and not job.error:
        _keyword_coverage(info["other_element_keywords"], job)
        allowed.add("Ownership/bounds omit unsupported element connectivity")
    require(job.operation == "query_entities" and job.status in ("succeeded", "partial") and not job.error
            and job.backend == (lb.backend() if binary else "keyword-engine")
            and set(job.warnings) <= allowed and (job.status == "succeeded" or job.warnings)
            and any(c.name == "input_bytes_unchanged" and c.status == "passed" for c in job.checks),
            f"Identification failed: {job.error or job.warnings}")
    data = job.data
    require(data["read_only"] and data["count"] == 1 and data["source_kind"] == kind
            and data["state"] == selector.state and data["configuration"] == selector.configuration
            and data["validity"] == selector.validity, "Wrong identification context")
    row, = data["entities"]
    require(row["entity_type"] == info["family"] and row["entity_id"] == info["element_id"]
            and row["part_id"] == info["part_id"] and row["node_ids"] == info["node_ids"]
            and row["node_coordinates"] == info["coordinates"]["current" if binary else "keyword"],
            "MCP geometry/ownership mismatch")
    for name in ("material", "section"):
        card = info["declarations"]
        expected = None if binary else card[name]["id"]
        require(row[name + "_id"] == expected, f"Unexpected {name} attribution")
    if binary:
        result = row["result"]
        require(result["state"] == info["state"] and result["time"] == info["time"]
                and result["quantity"] == "von_mises" and result["units"] == "as_stored"
                and result["stored_sampling"] == info["sampling"] and result["alive"] is True
                and result["backend"] == lb.backend(), "Wrong scalar context")
    return job, row


def history_value(job, work, info):
    """Only Q05 accepts an explicit stored point for an element scalar history."""
    path = checked_csv(job, work)
    c, = job.data["curves"]
    require(job.operation == "extract_history" and c["domain"] == info["family"]
            and c["source_kind"] == "d3plot" and c["quantity"] == "von_mises"
            and c["entity_id"] == info["element_id"] and c["artifact"] == str(path)
            and c["sampling_spec"] == info["sampling"] and c["deletion_status"] == "stored"
            and c["units"] == dict(time="as_stored", value="as_stored"), "Wrong Q05 curve")
    with path.open(encoding="utf8", newline="") as stream:
        reader = csv.reader(stream)
        require(next(reader) == ["time", "value", "alive"], "Wrong Q05 columns")
        rows = list(reader)
    require(len(rows) == c["samples"] >= info["state"], "Wrong history length")
    time, value, alive = rows[info["state"] - 1]
    require(float(time) == info["time"] and alive == "1", "Wrong Q05 time or deletion mask")
    return float(value)


async def run(model: Path, d3plot: Path, family, element_id, state, output: Path,
              profile="compact", stored_point=None, with_context=False):
    require(profile in ("compact", "full") and family in ("solid", "shell"), "Unknown profile/family")
    require(all(type(v) is int and v > 0 for v in (element_id, state)), "Expected a positive ID and state")
    roots = tuple(Path(x) for x in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if x)
    guard = root_guard(roots or (model.absolute().parent, d3plot.absolute().parent))
    for path in (model, d3plot):
        guard(path.absolute())
    model, d3plot, output = model.resolve(strict=True), d3plot.resolve(strict=True), output.resolve()
    require(all(os.pathsep not in str(p.parent) for p in (model, d3plot)), "Invalid input directory")
    with confined(guard):
        with confined(root_guard((model.parent,))):
            deck = KeywordDeck.load(model, max_references=1000)
        sources = {f.path: f.original_sha256 for f in deck.files.values()}
        identity = plan_family(d3plot, guard).capture()
        fields = ["node_displacement", lb.FAMILIES[family][1], lb.FAMILIES[family][4]]
        if with_context:
            fields.append("part_internal_energy")
        with reading_family(d3plot, snapshot=identity):
            db, _ = selected_database(d3plot, [state], fields)
            arrays = {str(getattr(k, "value", k)): v for k, v in db.arrays.items()}
        info, ids, values = reference(deck, arrays, family, element_id, state, stored_point)
        if with_context:
            info["context"] = expected_context(deck, arrays, info)
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    env = dict(os.environ, LSPP_WORKSPACE=str(work), LSPP_TOOL_PROFILE=profile,
               LSPP_ALLOWED_ROOTS=os.pathsep.join(map(str, (model.parent, d3plot.parent))),
               PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    for key in ("LSPP_EXECUTABLE", "LSPP_EXECUTABLES"):
        env.pop(key, None)
    host = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                 cwd=str(output), env=env)
    jobs = {}
    async with stdio_client(host) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        jobs["keyword"], _ = await identify(session, profile, model, "keyword", info)
        jobs["d3plot"], row = await identify(session, profile, d3plot, "d3plot", info)
        if with_context:
            jobs.update(await identify_context(session, profile, model, d3plot, info))
        common = dict(path=str(d3plot), units="as_stored", stored_point=stored_point, native_check=False)
        jobs["field"] = JobResult.model_validate(await call(
            session, profile, "extract_field", **common, family=family, quantity="stress",
            state=state, part_ids=[info["part_id"]], mask="alive", output_format="csv"))
        info.update(verify_field(jobs["field"], work, info, ids, values))
        scalar = row["result"]["value"]
        if stored_point is not None:
            jobs["history"] = JobResult.model_validate(await call(
                session, profile, "extract_history", **common, domain=family, entity_ids=[element_id],
                quantity="von_mises", time_units="as_stored", source_kind="d3plot"))
            history = history_value(jobs["history"], work, info)
            require(math.isclose(scalar, history, rel_tol=1e-12), "Q05 history differs from the identified value")
            info["history_check"] = dict(value=history, operation="extract_history")
    require(math.isfinite(scalar) and math.isclose(scalar, info["von_mises"], rel_tol=1e-12),
            "Von Mises stress differs from the six Q03 components")
    identity.verify()
    with confined(root_guard((model.parent,))):
        after = KeywordDeck.load(model, max_references=1000)
        require(not after.warnings and sources == {f.path: f.original_sha256 for f in after.files.values()},
                "Keyword family changed")
    info.update(profile=profile, scalar_check=dict(value=scalar, operation="query_entities"),
        keyword_files={p.relative_to(model.parent).as_posix(): h for p, h in sources.items()},
        results={Path(f["path"]).name: f["sha256"] for f in identity.records},
        jobs={k: dict(job_id=j.job_id, status=j.status, warnings=list(j.warnings),
                     csv=[a.sha256 for a in j.artifacts]) for k, j in jobs.items()},
        scope="P09 geometry definitions. Stored stress frame. No native comparison or shell layer inference. "
              "A matched mesh does not prove the solver used the declared material and section.")
    with (output / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(info, stream, indent=2, allow_nan=False)
    return info


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--d3plot", type=Path, required=True)
    parser.add_argument("--family", choices=["solid", "shell"], required=True)
    parser.add_argument("--element-id", type=int, required=True)
    parser.add_argument("--state", type=int, required=True)
    parser.add_argument("--stored-point", type=int)
    parser.add_argument("--with-context", action="store_true",
                        help="Also identify all corner displacements, their owners and the Part internal energy")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profile", choices=["full", "compact"], default="compact")
    print(json.dumps(asyncio.run(run(**vars(parser.parse_args()))), indent=2, allow_nan=False))
