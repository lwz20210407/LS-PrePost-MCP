
"""Verify the missing-PID solid example against an explicit matching deck and two native observations.

The native d3plot and keyword registries are collected separately. This comparison never fills
a missing reader PID table, changes a model or attributes solver material provenance to a mesh.
"""

import hashlib
import math

import numpy as np

from examples.workflows.engineering_request import require
from examples.workflows.inventory_readback import clock, positive_ids
from examples.workflows.sequential_parts import register
from ls_prepost_mcp.domain.model import basic_elements, geometry
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.domain.results.physical import active_materials
from ls_prepost_mcp.domain.results.time_validation import validate_d3plot_times

PART = ("pid", "secid", "mid", "eosid", "hgid", "grav", "adpopt", "tmid", "heading")
MATERIAL = ("mid", "ro", "e", "pr", "sigy", "etan", "beta", "src", "srp", "fs", "vp")
SECTION = ("secid", "elform", "aet", "cohoff", "gaskeit")


def _records(deck, keyword, fields):
    """Use the keyword engine for named attributes. Keep blanks distinct from written zeros."""
    rows = {}
    for block in deck.blocks(keyword):
        keys = list(deck.layout(block).rows) if keyword == "*PART" else [None]
        if keyword == "*PART":
            require(len(block.data()) == 2 * len(keys), "Duplicate or incomplete Part")
        else:
            require(len(block.data()) == (1 if keyword in ("*SECTION_SOLID", "*MAT_ELASTIC") else 2),
                    "Unsupported Section or material layout")
        for key in keys:
            record = {}
            for field in fields:
                cell = deck.get(block, field, row=key)
                value = cell.value if cell.raw.strip() else None
                require(not cell.error and not cell.parameter, "Unresolved or parameterized attribute")
                if field == "heading":
                    require(type(value) is str and value.strip() and value.isprintable(), "Invalid Part heading")
                elif value is None:
                    require(not cell.raw.strip(), "Unparsed numeric attribute")
                else:
                    require(type(value) in (float, int) and math.isfinite(value), "Nonfinite attribute")
                record[field] = value
            uid = record[fields[0]]
            require(type(uid) is int and uid > 0 and uid not in rows, f"Invalid or repeated {keyword} ID")
            rows[uid] = record
    return rows


def attributes(deck):
    """Only the measured standalone MAT_003 and SECTION_SOLID layout is admitted."""
    require(len(deck.files) == 1 and not deck.includes and not deck.warnings
            and all(b.name == "*PART" for b in deck.blocks("*PART*"))
            and all(b.name == "*MAT_PLASTIC_KINEMATIC" for b in deck.blocks("*MAT_*"))
            and all(b.name == "*SECTION_SOLID" for b in deck.blocks("*SECTION_*")),
            "Expected standalone Parts with MAT_PLASTIC_KINEMATIC and SECTION_SOLID")
    parts = _records(deck, "*PART", PART)
    materials = _records(deck, "*MAT_PLASTIC_KINEMATIC", MATERIAL)
    sections = _records(deck, "*SECTION_SOLID", SECTION)
    require(parts and all(type(p[k]) is int for p in parts.values() for k in ("secid", "mid"))
            and {p["mid"] for p in parts.values()} == set(materials)
            and {p["secid"] for p in parts.values()} == set(sections)
            and all(p[k] in (None, 0) for p in parts.values() for k in PART[3:-1])
            and all(s["elform"] == 0 for s in sections.values()),
            "Incomplete material/section references or unsupported optional Part references")
    return dict(parts=parts, materials=materials, sections=sections)


def compare_attributes(original, exported):
    """Allow only the explicit source blanks expanded to zero by the measured native writer."""
    blanks = {"parts": PART[3:-1], "materials": ("etan", "src", "srp", "vp"), "sections": SECTION[2:]}
    expanded = []
    for family, optional in blanks.items():
        before, after = original[family], exported[family]
        require(before.keys() == after.keys(), "Changed declaration IDs")
        for uid, record in before.items():
            actual = after[uid]
            require(record.keys() == actual.keys(), "Changed attribute set")
            for key, value in record.items():
                if value is None and key in optional and actual[key] == 0:
                    expanded.append([family, uid, key])
                else:
                    require(actual[key] == value, f"Changed {family} {uid} attribute: {key}")
    return expanded


def compare_registry(observed, arrays, titles, owners):
    """Join by user IDs and ordered corners. Both channels must include even the deleted solids."""
    rows = observed["parts"]
    require(type(rows) is list and type(observed["num_parts"]) is int
            and observed["num_parts"] == observed["num_validparts"] and all(type(r["title"]) is str for r in rows)
            and positive_ids([r["id"] for r in rows], observed["num_validparts"], "native Part") == set(titles)
            and {r["id"]: r["title"].strip() for r in rows} == titles, "Native Part registry differs")
    groups = observed["members"]
    require(type(groups) is list and positive_ids([p for p, _ in groups], len(titles), "membership") == set(titles),
            "Missing Part membership")
    linked = {}
    for pid, eids in groups:
        values = positive_ids(eids, len(eids), "owned solid")
        require(values and not values.intersection(linked), "Empty or overlapping Part membership")
        linked.update(dict.fromkeys(values, pid))
    require(linked == owners, "Native solid ownership differs")
    ids, xyz = observed["node_ids"], observed["coordinates"]
    node_ids = arrays["node_ids"]
    require(positive_ids(ids, observed["num_nodes"], "native node") == set(node_ids.tolist())
            and type(xyz) is list and len(xyz) == 3 and all(type(axis) is list and len(axis) == len(ids)
            and all(type(value) in (float, int) and math.isfinite(value) for value in axis) for axis in xyz),
            "Invalid native nodes or reference coordinates")
    expected = arrays["node_coordinates"][lb._index(node_ids, ids, "node")].astype(float)
    actual = np.asarray(xyz, dtype=float).T
    require(np.isfinite(expected).all() and np.allclose(actual, expected, rtol=1e-6, atol=0),
            "Native reference coordinates differ")
    require(set(observed["families"]) == {"solid"}, "Native inventory requires solids only")
    elements = observed["families"]["solid"]
    require(type(elements) is list
            and positive_ids([uid for uid, _ in elements], observed["num_elements"], "native solid") == set(owners)
            and all(type(c) is list and len(c) == 8 and all(type(v) is int for v in c) for _, c in elements),
            "Incomplete native solid registry")
    ordered = sorted(elements)
    eids = [uid for uid, _ in ordered]
    indexes = arrays["element_solid_node_indexes"][lb._index(arrays["element_solid_ids"], eids, "solid")]
    corners = node_ids[indexes]
    require(np.array_equal(corners, [c for _, c in ordered]), "Ordered solid corners differ")
    joined = np.column_stack((eids, [linked[eid] for eid in eids], corners)).astype("<i8")
    return dict(nodes=len(node_ids), coordinate_components=expected.size,
                max_abs_coordinate_difference=float(np.max(np.abs(actual-expected))),
                coordinate_rtol=1e-6, coordinate_atol=0, solids=len(owners), ordered_corners=corners.size,
                ownership_and_connectivity_sha256=hashlib.sha256(joined.tobytes()).hexdigest())


def verify_export(deck, arrays, owners):
    """Recheck every exported solid. Textual coordinate precision is not used to establish the pair."""
    require(all(b.name == "*ELEMENT_SOLID" for b in deck.blocks("*ELEMENT*")), "Unexpected export family")
    if basic_elements.named_elements_available():
        elements, pids, corners = geometry.elements(deck, "*ELEMENT_SOLID", 8)
    else:
        elements, pids, corners = basic_elements.read_standard_elements(deck, "*ELEMENT_SOLID", 8)
    require(sum(len(block.data()) for block in deck.blocks("*ELEMENT_SOLID")) == len(elements),
            "Unexpected solid export records")
    require(len(elements) == len(owners) and dict(zip(elements.tolist(), pids.tolist(), strict=True)) == owners,
            "Exported Part membership differs")
    order = lb._index(arrays["element_solid_ids"], elements.tolist(), "solid")
    require(np.array_equal(corners, arrays["node_ids"][arrays["element_solid_node_indexes"][order]]),
            "Exported ordered solid corners differ")
    ids, xyz = geometry.nodes(deck)
    require(set(ids.tolist()) == set(arrays["node_ids"].tolist()) and len(set(ids.tolist())) == len(ids)
            and np.isfinite(xyz).all(), "Invalid exported node registry")
    ref = arrays["node_coordinates"][lb._index(arrays["node_ids"], ids.tolist(), "node")]
    # The measured writer rounds these small coordinates to seven places.
    # Bound even this diagnostic export and reject any change to a zero.
    require(np.array_equal(xyz == 0, ref == 0)
            and np.all(np.abs(xyz-ref) <= 0.5e-7 + np.spacing(np.abs(ref).astype(float))),
            "Text export coordinates exceed the measured decimal precision")
    return dict(max_abs_coordinate_difference=float(np.max(np.abs(xyz-ref))),
                differences_at_1e_6_relative=int(np.count_nonzero(~np.isclose(xyz, ref, rtol=1e-6, atol=0))),
                coordinate_scope="Text export rounding reported separately. Native mesh checks use DataCenter.")


def reader_activity(reader, arrays, *, family="solid"):
    """Check the reader against the selected last state. Title labels are not user PIDs."""
    require(family in ("solid", "shell"), "Unknown activity family")
    parts = reader["parts"]
    require("part_ids" not in arrays and reader["part_id_scope"] == "unconfirmed_title_ids"
            and reader["part_title_mapping"] == "unconfirmed" and type(parts) is list and parts
            and all(p["title"] is None for p in parts) and set(reader["elements"]) == {family},
            "Expected a missing-PID reader inventory")
    labels = np.asarray(arrays.get("part_titles_ids"))
    reported = [p.get("id") for p in parts]
    require(labels.dtype.kind in "iu" and labels.shape == (len(parts),)
            and all(type(i) is int and i > 0 for i in reported)
            and len(set(reported)) == len(parts) and set(reported) == set(labels.tolist()),
            "Invalid, duplicate or mismatched reader title labels")

    times = reader["times"]
    selected = np.asarray(arrays.get("timesteps"))
    require(type(times) is list and type(reader["states"]) is int and reader["states"] == len(times) > 0
            and all(type(t) in (float, int) for t in times) and selected.shape == (1,)
            and selected.dtype.kind in "iuf" and validate_d3plot_times(times)[-1] == float(selected[0]),
            "Reader state count or last time differs")

    row = reader["elements"][family]
    ids = arrays[f"element_{family}_ids"]
    positive_ids(ids.tolist(), row["count"], f"reader {family}")
    flags = np.asarray(arrays.get(f"element_{family}_is_alive"))
    require(flags.shape == (1, len(ids)) and flags.dtype.kind in "iuf", f"Invalid {family} activity records")
    alive = active_materials(flags[0])
    deleted = row.get("deleted_at_last_state")
    require(type(deleted) is int and deleted == int((~alive).sum()), "Reader deletion count differs")
    return set(ids[alive].tolist())


def compare(deck, exported, path, db, reader, result_observation, keyword_observation):
    """Compare all data in the two raw native registry outputs with the explicit model pair."""
    meta, owners = register(deck, path, db)
    titles, arrays = meta["titles"], db.arrays
    active = reader_activity(reader, arrays)
    source = attributes(deck)
    require(titles == {uid: row["heading"] for uid, row in source["parts"].items()}, "Explicit headings differ")
    inventory = compare_registry(result_observation, arrays, titles, owners)
    keyword = compare_registry(keyword_observation, arrays, titles, owners)
    require(inventory["ownership_and_connectivity_sha256"] == keyword["ownership_and_connectivity_sha256"],
            "Keyword and d3plot native mesh registries differ")
    expanded = compare_attributes(source, attributes(exported))
    text = verify_export(exported, arrays, owners)
    require(positive_ids(result_observation["active"], result_observation["num_active"], "active solid") == active,
            "Native active solid set differs")
    ids = arrays["element_solid_ids"]
    groups = []
    for pid in sorted(titles):
        members = {eid for eid, p in owners.items() if p == pid}
        keep = lb._index(ids, sorted(members), "solid")
        n = len(np.unique(arrays["element_solid_node_indexes"][keep]))
        groups.append(dict(pid=pid, solids=len(members), nodes=n, active=len(members & active),
                           deleted=len(members-active)))
    return dict(reader_pid_scope=reader["part_id_scope"], scope="explicitly paired keyword only",
                result=inventory, keyword=keyword, export=text, sequential=meta["sequential"],
                clock=clock(reader["times"], result_observation), parts=groups, declarations=source,
                source_blanks_exported_as_zero=expanded)
