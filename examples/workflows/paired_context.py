"""Cross-check the selected element's corner nodes and owning Part on an explicitly paired mesh."""

from __future__ import annotations

import math

import numpy as np

from examples.workflows.engineering_request import call, require
from ls_prepost_mcp.core.contracts import JobResult, Selector
from ls_prepost_mcp.domain.model import geometry
from ls_prepost_mcp.domain.model.operations import inspect_loaded_deck
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.entity_query import keyword_part_rows
from ls_prepost_mcp.result_entities import binary_tables, missing_links


def expected_context(deck, arrays, info):
    """Call after paired_mesh. Use user IDs for both the nodal and Part axes."""
    node_ids = np.asarray(arrays["node_ids"])
    registry = lb._part_ids(arrays)
    parts, scope, tables = binary_tables(arrays, node_ids, len(registry))
    require(scope == "stored_user_ids" and np.array_equal(parts, registry), "Unconfirmed Part axis")
    pid = info["part_id"]
    part_index = int(lb._index(parts, [pid], "Part")[0])
    energies = np.asarray(arrays.get("part_internal_energy"))
    require(energies.shape == (1, parts.size) and energies.dtype.kind in "iuf"
            and np.isfinite(energies[0, part_index]), "Expected stored internal energy for each Part")
    declarations = keyword_part_rows(deck, inspect_loaded_deck(deck))
    mids = {p["pid"]: p["mid"] for p in declarations}
    members = []
    counts = {}
    owners = {nid: set() for nid in sorted(set(info["node_ids"]))}
    for family, (_, pids, conn) in tables.items():
        chosen = conn[pids == pid]
        counts[family] = len(chosen)
        members.extend(chosen.ravel().tolist())
        for nid, links in owners.items():
            links.update(pids[(conn == nid).any(axis=1)].tolist())
    require(all(pid in links for links in owners.values()), "Missing corner ownership")
    k_ids, k_xyz = geometry.nodes(deck)
    used = sorted(set(members))
    initial = k_xyz[lb._index(k_ids, used, "node")]
    current = np.asarray(arrays["node_displacement"][0], dtype=float)[lb._index(node_ids, used, "node")]
    require(np.isfinite(current).all(), "Part contains non-finite coordinates")
    nodes = []
    for nid, links in owners.items():
        materials = [mids.get(owner) for owner in sorted(links)]
        require(all(type(mid) is int and mid > 0 for mid in materials), "Incomplete node material links")
        pos = info["node_ids"].index(nid)
        xyz = info["coordinates"]
        delta = info["displacement"][pos]
        nodes.append(dict(node_id=nid, part_ids=sorted(links), declared_material_ids=sorted(set(materials)),
                          keyword=xyz["keyword"][pos], reference=xyz["reference"][pos], current=xyz["current"][pos],
                          displacement=delta, displacement_magnitude=math.hypot(*delta)))

    def bounds(xyz):
        return [xyz.min(axis=0).tolist(), xyz.max(axis=0).tolist()]

    part = dict(part_id=pid, material_id=info["declarations"]["material"]["id"],
                section_id=info["declarations"]["section"]["id"], node_count=len(used), element_counts=counts,
                keyword_bounds=bounds(initial), current_bounds=bounds(current),
                internal_energy=float(energies[0, part_index]))
    return {"corner_nodes": nodes, "part": part, "state": info["state"], "time": info["time"],
            "units": "as_stored", "scope": "Mesh ownership includes deleted elements. Beams use N1/N2 only. "
            "Materials and sections are keyword declarations. Displacements use stored reference coordinates."}


def verify_rows(job, info, kind, binary):
    """Match every requested row and keep unknown d3plot material metadata explicit."""
    context = info["context"]
    nodes, part = context["corner_nodes"], context["part"]
    objects = nodes if kind == "node" else [part]
    quantity = "displacement_magnitude" if kind == "node" else "internal_energy"
    data = job.data
    require(not job.error and job.operation == "query_entities" and job.status in {"succeeded", "partial"}
            and job.backend == (lb.backend() if binary else "keyword-engine")
            and any(c.name == "input_bytes_unchanged" and c.status == "passed" for c in job.checks),
            f"Context identification failed: {job.error or job.warnings}")
    require(data["source_kind"] == ("d3plot" if binary else "keyword") and data["entity_type"] == kind
            and data["state"] == (context["state"] if binary else None) and data["read_only"]
            and data["configuration"] == ("deformed" if binary else "reference") and data["validity"] == "all"
            and data["count"] == len(data["entities"]) == len(objects), "Wrong context or entity count")
    if binary:
        warnings = missing_links([part["part_id"]]) | {
            "Material user IDs are unavailable for one or more identified Parts; no numeric fallback was used"
        }
        require(data["part_id_scope"] == "stored_user_ids" and data["state_time"] == context["time"]
                and job.status == "partial" and set(job.warnings) == warnings, "Unverified result ownership")
    else:
        # MASS_PART specifies lumped mass with no extra corner connectivity.
        skipped = [key for key in info["other_element_keywords"] if key != "*ELEMENT_BEAM"]
        require(skipped in ([], ["*ELEMENT_MASS_PART"]) and data.get("omitted_element_keywords", []) == skipped
                and list(job.warnings) == (["Ownership/bounds omit unsupported element connectivity"] if skipped else [])
                and job.status == ("partial" if skipped else "succeeded"), "Incomplete keyword links")
    for expected, row in zip(objects, data["entities"], strict=True):
        require(row["entity_id"] == expected[kind + "_id"] and row["entity_type"] == kind, "Wrong user ID")
        if kind == "node":
            require(row["part_ids"] == expected["part_ids"]
                    and row["material_ids"] == (None if binary else expected["declared_material_ids"])
                    and row["coordinates"] == expected["current" if binary else "keyword"],
                    "Wrong corner coordinates, ownership or material")
        else:
            require(row["material_id"] == (None if binary else part["material_id"])
                    and row["section_id"] == (None if binary else part["section_id"])
                    and row["element_counts"] == part["element_counts"] and row["node_count"] == part["node_count"]
                    and row["bounds"] == part["current_bounds" if binary else "keyword_bounds"], "Wrong Part context")
        if binary:
            result = row["result"]
            require(result["quantity"] == quantity and result["state"] == context["state"]
                    and result["backend"] == lb.backend() and result["units"] == context["units"]
                    and result["time"] == context["time"] and math.isfinite(result["value"])
                    and math.isclose(result["value"], expected[quantity], rel_tol=1e-12), "Wrong context value")
        else:
            require("result" not in row, "Unexpected result on keyword input")


async def identify_context(session, profile, model, d3plot, info):
    """Query all corners in one call and the owning Part in another per source."""
    nodes = [n["node_id"] for n in info["context"]["corner_nodes"]]
    jobs = {}
    for source, path in (("keyword", model), ("d3plot", d3plot)):
        binary = source == "d3plot"
        cfg = dict(configuration="deformed", state=info["state"]) if binary else {}
        for kind, ids, name in (("node", nodes, "displacement_magnitude"),
                                ("part", [info["part_id"]], "internal_energy")):
            choice = Selector(entity_type=kind, predicate=dict(kind="ids", ids=ids), **cfg)
            extra = dict(quantity=name, units="as_stored") if binary else {}
            result = await call(session, profile, "query_entities", path=str(path), source_kind=source,
                                selector=choice.model_dump(mode="json"), **extra)
            job = JobResult.model_validate(result)
            verify_rows(job, info, kind, binary)
            jobs[f"{source}_{kind}"] = job
    require(len({j.job_id for j in jobs.values()}) == len(jobs), "Repeated context job")
    return jobs
