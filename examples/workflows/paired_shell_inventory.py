"""Bounded host-only shell join for the explicit paired_part_inventory workflow.

Only a conventional sequential 3-D d3plot is admitted. Its positive NSORT and
the ownership of every EID are checked before attaching any keyword PID. The
three unused material arrays and the independent title labels never supply PIDs.
"""
from collections import Counter

import numpy as np

from examples.workflows import paired_part_audit as audit
from examples.workflows.engineering_request import require
from ls_prepost_mcp.domain.model import basic_elements, geometry
from ls_prepost_mcp.domain.model.fields import is_free_format
from ls_prepost_mcp.domain.results import lasso_backend as lb
from ls_prepost_mcp.domain.results.time_validation import validate_d3plot_times
from ls_prepost_mcp.result_entities import binary_tables

ALLOWED = {"*KEYWORD", "*END", "*TITLE", "*PART", "*MAT_ELASTIC", "*SECTION_SHELL", "*NODE", "*ELEMENT_SHELL"}
LIMIT = 200_000


def _width(line, count):
    # No extra fields beyond the supported scalar cards, even if ignored by a named layout.
    require(line.count(",") < count if is_free_format(line) else not line[10 * count:].strip(),
            "Unsupported optional declaration fields")


def declarations(deck):
    blocks = list(deck.iter_blocks())
    names = [b.name for b in blocks]
    require(len(deck.files) == 1 and not deck.warnings and not deck.includes and deck.format == "standard"
            and names and names[0] == "*KEYWORD" and names[-1] == "*END" and names.count("*KEYWORD") == 1
            and names.count("*TITLE") <= 1 and set(names) <= ALLOWED
            and all(not b.keyword.extra for b in blocks)
            and all(not line.strip() or line.lstrip().startswith("$") for b in deck.main.blocks
                    if b.kind != "keyword" for line in b.lines), "Expected one plain shell-only keyword deck")
    for kind, limit in (("*NODE", LIMIT), ("*ELEMENT_SHELL", LIMIT), ("*PART", 20_000),
                        ("*MAT_ELASTIC", 10_000), ("*SECTION_SHELL", 20_000)):
        require(0 < sum(len(b.data()) for b in deck.blocks(kind)) <= limit,
                f"Missing or excessive {kind} declarations")
    for block in blocks:
        lines = block.data()
        if block.name in ("*NODE", "*ELEMENT_SHELL"):
            require(lines and not any("&" in line for _, line in lines), "Empty or parameterized mesh")
            if block.name == "*NODE":
                rows = deck.layout(block).rows
                slots = [rows.locate(k) for k in ("nid", "x", "y", "z")]
                require(all(spot is not None for spot in slots)
                        and all(rows.cell(indices, spot).strip() for _, indices in rows.lines() for spot in slots),
                        "Explicit node IDs and coordinates required")
                require(all(line.count(",") <= 5 if is_free_format(line) else not line[72:].strip()
                            for _, line in lines), "Unsupported node fields")
        elif block.name in ("*KEYWORD", "*TITLE", "*END"):
            require(len(lines) == int(block.name == "*TITLE"), "Unexpected deck prologue or trailer")
        elif block.name == "*PART":
            require(len(lines) > 0 and len(lines) % 2 == 0, "Incomplete Part")
            for _, line in lines[1::2]:
                _width(line, 8)
        else:
            counts = [4] if block.name == "*MAT_ELASTIC" else [2, 4]
            require(len(lines) == len(counts), "Unsupported declaration layout")
            for (_, line), count in zip(lines, counts, strict=True):
                _width(line, count)
    parts = audit._records(deck, "*PART", audit.PART)
    sections = audit._records(deck, "*SECTION_SHELL", ("secid", "elform", "t1", "t2", "t3", "t4"))
    materials = audit._records(deck, "*MAT_ELASTIC", ("mid", "ro", "e", "pr"))
    require(set(parts) == set(range(1, len(parts) + 1))
            and all(type(row[key]) is int for row in parts.values() for key in ("secid", "mid"))
            and all(row[k] in (None, 0) for row in parts.values() for k in audit.PART[3:-1])
            and {row["mid"] for row in parts.values()} == set(materials)
            and {row["secid"] for row in parts.values()} == set(sections),
            "Require sequential Parts and complete, uniquely referenced shell declarations")
    require(all(s["elform"] == 2 and all(s[k] is not None and s[k] > 0 for k in ("t1", "t2", "t3", "t4"))
                for s in sections.values()), "Expected ELFORM 2 and four positive thicknesses")
    require(all(m["ro"] is not None and m["ro"] > 0 and m["e"] is not None and m["e"] > 0
                and m["pr"] is not None and -1 < m["pr"] < .5 for m in materials.values()),
            "Incomplete or unsupported MAT_ELASTIC")
    for kind, key, records in (("*PART", "pid", parts), ("*SECTION_SHELL", "secid", sections),
                               ("*MAT_ELASTIC", "mid", materials)):
        for block in deck.blocks(kind):
            keys = list(deck.layout(block).rows) if kind == "*PART" else [deck.get(block, key).value]
            for uid in keys:
                records[uid].update(keyword=kind, keyword_line=block.line_number)
    require(not deck.warnings, "Incomplete declaration provenance")
    return dict(parts=parts, sections=sections, materials=materials, file=deck.main.path.name,
                sha256=deck.main.original_sha256, scope="keyword declaration only")


def last_membership(data, source):
    # Repeated times are legal. A matching last timestamp alone cannot certify a state number.
    times = source.open(state_array_filter=["timesteps"], buffered_reading=True).arrays["timesteps"]
    require(type(data["state_index_base"]) is int and data["state_index_base"] == 1
            and len(times) == data["states"] and np.array_equal(validate_d3plot_times(times), data["times"]),
            "Wrong reader state count or clock")
    # Cross-check the 1-based state selected by the workflow with the reader's independent final-state index.
    final = source.open(state_filter={-1}, state_array_filter=["timesteps", "element_shell_is_alive"],
                        buffered_reading=True)
    require(final.header.has_element_deletion_data, "Missing final shell activity provenance")
    live = audit.reader_activity(data, final.arrays, family="shell")
    return set(final.arrays["element_shell_ids"].tolist()), live


def header(path):
    """Bound classic geometry before result_info loads its arrays. Reject extra geometry families."""
    with path.open("rb") as stream:
        prefix = stream.read(512)
    possible = []
    for word in (4, 8):
        if len(prefix) < 64 * word:
            continue
        h = np.frombuffer(prefix, dtype=f"<i{word}", count=64)
        n, m, p = map(int, h[[16, 31, 51]])
        if not (0 < n <= LIMIT and 0 < m <= LIMIT and 0 < p <= min(m, 10_000)):
            continue
        narbs = 10 + n + m + 3 * p
        offset = 64 + 3 * n + 5 * m
        if (h[11] == 1 and h[15] == 4 and h[32] == p and h[39] == narbs
                and not h[[23, 24, 28, 29, 37, 38, 40, 41, 47, 48, 49, 50, 52, 54, 55, 57]].any()
                and -10100 <= h[36] < -10000 and path.stat().st_size >= (offset + narbs) * word):
            possible.append((word, n, m, p, narbs, offset))
    require(len(possible) == 1, "Require bounded classic shell geometry with MDLOPT2 and sequential numbering")
    return possible[0]


def _stored_mesh(path, db):
    word, n, m, p, narbs, offset = header(path)
    h, arrays = db.header, db.arrays
    require("part_ids" not in arrays and h.has_numbering_section and h.has_element_deletion_data
            and not any((h.n_adapted_element_pairs, h.n_solids, h.n_beams, h.n_thick_shells))
            and (h.wordsize, h.n_nodes, h.n_shells, h.n_parts, h.n_numbering_section_words)
            == (word, n, m, p, narbs), "Inconsistent result provenance")
    size = word * (offset + narbs)
    with path.open("rb") as stream:
        raw = stream.read(size)
    require(len(raw) == size, "Truncated geometry block")
    words = np.frombuffer(raw, dtype=f"<i{word}")
    first = int(words[offset])
    require(first > 0 and words[offset:offset+10].tolist() ==
            [first, first+n, first+n, first+n, first+n+m, n, 0, 0, m, 0], "Invalid sequential shell pointers")
    nodes = np.asarray(arrays["node_ids"])
    lb._index(nodes, [], "node")
    stored, scope, tables = binary_tables(arrays, nodes, p)
    require(stored is None and scope == "unconfirmed_title_ids"
            and all(not ids.size for family, (ids, _, _) in tables.items() if family != "shell"),
            "Mixed families or missing title labels")
    ids, _, connectivity = tables["shell"]
    start = offset + 10
    require(np.array_equal(nodes, words[start:start+n]) and np.array_equal(ids, words[start+n:start+n+m]),
            "Stored node or shell IDs differ")
    xyz = np.frombuffer(raw, dtype=f"<f{word}", offset=64*word, count=3*n).reshape(n, 3)
    cells = words[64+3*n:offset].reshape(m, 5)
    require(np.isfinite(xyz).all() and np.array_equal(xyz, arrays["node_coordinates"])
            and np.array_equal(cells[:, :4]-1, arrays["element_shell_node_indexes"])
            and np.array_equal(cells[:, 4]-1, arrays["element_shell_part_indexes"]),
            "Stored geometry or Part indexes differ")
    return nodes, xyz, ids, connectivity, cells[:, 4], dict(nsort=first, narbs=narbs, word_bytes=word,
                                                           numbering_offset_bytes=offset * word)


def register(deck, path, db, data, attributes, membership):
    nodes, xyz, ids, conn, ordinal, numbering = _stored_mesh(path, db)
    parts = attributes["parts"]
    require(len(parts) == db.header.n_parts and attributes["sha256"] == deck.main.original_sha256
            and attributes["file"] == deck.main.path.name,
            "Wrong keyword provenance")
    labels = np.asarray(db.arrays.get("part_titles"))
    headings = [r["heading"].strip() for r in parts.values()]
    require(labels.dtype.kind == "S" and labels.shape == (len(parts),) == (len(data["parts"]),)
            and Counter(t.decode("utf8").strip() for t in labels) == Counter(headings),
            "Unconfirmed title text population differs")
    k_nodes, coords = geometry.nodes(deck)
    require(len(set(k_nodes)) == k_nodes.size == nodes.size == sum(len(b.data()) for b in deck.blocks("*NODE"))
            and np.array_equal(xyz[lb._index(nodes, k_nodes.tolist(), "node")], coords.astype(xyz.dtype)),
            "Keyword node population or reference coordinates differ")
    eids, owners, corners = basic_elements.read_standard_elements(deck, "*ELEMENT_SHELL", 4)
    require(eids.size == ids.size and set(owners.tolist()) == set(parts), "Shell population or Part set differs")
    order = lb._index(ids, eids.tolist(), "shell")
    corners, triangle = geometry._shell_corners(corners)
    require(all(len(set(row)) == (3 if tri else 4) for row, tri in zip(corners, triangle, strict=True))
            and np.array_equal(corners, conn[order]), "Invalid or mismatched ordered shell corners")
    require(np.array_equal(owners, ordinal[order]), "Shell Part ownership differs")
    live = audit.reader_activity(data, db.arrays, family="shell")
    final_ids, final_active = membership
    require(set(ids.tolist()) == final_ids and live == final_active, "Final active shell EIDs differ")
    groups = {pid: dict(pid=pid, active_eids=[], deleted_eids=[]) for pid in sorted(parts)}
    for eid, pid in sorted(zip(eids.tolist(), owners.tolist(), strict=True)):
        groups[pid]["active_eids" if eid in live else "deleted_eids"].append(eid)
    for group in groups.values():
        group.update(active=len(group["active_eids"]), deleted=len(group["deleted_eids"]))
    mesh = dict(nodes=len(nodes), shells=len(ids), triangles=int(triangle.sum()), sequential=numbering,
                owner_source="explicit keyword verified by EID against sequential shell ordinals")
    last = dict(state=data["states"], state_index_base=1, time=data["times"][-1], units="as_stored",
                active=len(live), deleted=len(ids)-len(live), parts=list(groups.values()))
    return mesh, last
