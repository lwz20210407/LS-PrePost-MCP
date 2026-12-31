"""Strict mesh join for solid d3plots with sequential Part numbering and no user PID array.

LS-DYNA Database Manual (March 2014), pp. 17–19. A sequential numbering section
has 10 control words. The trailing three material arrays are explicitly unused.
The user PID for each solid comes from its matching keyword record, never those
unused words, an ordinal title, or the position of the Part in a text file.
"""

import numpy as np

from examples.workflows.engineering_request import require
from ls_prepost_mcp.domain.model import basic_elements, geometry
from ls_prepost_mcp.domain.results import lasso_backend as lb


def _declarations(deck, *, named_elements):
    require(not deck.includes and not deck.warnings and len(deck.files) == 1, "Expected one complete model")
    for prefix in ("*NODE", "*ELEMENT", "*PART"):
        exact = "*ELEMENT_SOLID" if prefix == "*ELEMENT" else prefix
        cards = deck.blocks(prefix + "*")
        require(cards and all(b.name == exact for b in cards), f"Unsupported {prefix} definition")
        for block in cards:
            if exact == "*ELEMENT_SOLID" and not named_elements:
                # The standard reader validates every solid card below. NODE and PART are built in.
                require(deck.format == "standard" and block.data(), "Expected standard single-line solids")
                continue
            rows = deck.layout(block).rows
            width = 2 if exact == "*PART" else 1
            require(len(rows) > 0 and len(block.data()) == width * len(rows),
                    f"Duplicate or incomplete {exact} record")
    titles = {}
    for block in deck.blocks("*PART"):
        for pid in deck.layout(block).rows:
            title = deck.get(block, "heading", row=pid).value
            require(type(pid) is int and pid > 0 and pid not in titles and type(title) is str
                    and title.strip() and title.isprintable(), "Invalid or duplicate keyword Part")
            titles[pid] = title.strip()
    return titles


def _flat_geometry(path, db):
    """Check a bounded classic D3PLOT geometry block independently of the LASSO Part-title path."""
    h, a = db.header, db.arrays
    n, m, p, word = h.n_nodes, h.n_solids, h.n_parts, h.wordsize
    require("part_ids" not in a and h.has_numbering_section and not h.n_adapted_element_pairs
            and not h.n_shells and not h.n_beams and not h.n_thick_shells,
            "Requires one solid mesh without explicit user Part IDs")
    require(word in (4, 8) and 0 < n <= 2_000_000 and 0 < m <= 1_000_000 and 0 < p <= 10000,
            "Classic 32/64-bit geometry limits exceeded")
    narbs = 10 + n + m + 3 * p
    require(h.n_numbering_section_words == narbs, "Sequential NARBS size required")
    number_start = 64 + 3 * n + 9 * m
    size = (number_start + narbs) * word
    require(path.stat().st_size >= size, "Truncated numbering block")
    with path.open("rb") as stream:
        raw = stream.read(size)
    require(len(raw) == size, "Incomplete d3plot geometry read")
    integers = np.frombuffer(raw, dtype=f"<i{word}")
    require(integers[[11, 15, 16, 23, 24, 28, 31, 39, 40, 51]].tolist() ==
            [1, 4, n, m, p, 0, 0, narbs, 0, p], "Unsupported d3plot control words or layout")
    header = integers[number_start:number_start+10]
    first = int(header[0])
    require(first > 0 and header.tolist() == [first, first+n, first+n+m, first+n+m, first+n+m, n, m, 0, 0, 0],
            "Expected a positive NSORT and consecutive number pointers")
    start = number_start + 10
    nodes, elements = integers[start:start+n], integers[start+n:start+n+m]
    require(np.array_equal(nodes, a["node_ids"]) and np.array_equal(elements, a["element_solid_ids"]),
            "Stored node or solid numbers differ")
    xyz = np.frombuffer(raw, dtype=f"<f{word}", offset=64 * word, count=3*n).reshape(n, 3)
    require(np.isfinite(xyz).all() and np.array_equal(xyz, a["node_coordinates"]),
            "Reference coordinates differ from the binary file")
    solids = integers[64+3*n:number_start].reshape(m, 9)
    require(np.all((solids[:, :8] >= 1) & (solids[:, :8] <= n))
            and np.array_equal(solids[:, :8]-1, a["element_solid_node_indexes"])
            and np.array_equal(solids[:, 8]-1, a["element_solid_part_indexes"]),
            "Solid corners or owner indexes differ from the binary file")
    return nodes, xyz, elements, solids, dict(nsort=first, narbs=narbs, word_bytes=word,
                                            numbering_offset_bytes=number_start*word)


def register(deck, path, db):
    """Verify every stored ID and corner before allowing a deck-scoped Part label."""
    named_elements = basic_elements.named_elements_available()
    titles = _declarations(deck, named_elements=named_elements)
    nodes, xyz, elements, solids, raw = _flat_geometry(path, db)
    require(set(titles) == set(range(1, db.header.n_parts + 1)), "Keyword Part numbers are not sequential")
    node_ids, coordinates = geometry.nodes(deck)
    require(len(set(node_ids)) == node_ids.size == nodes.size, "Node population differs")
    join = lb._index(nodes, node_ids.tolist(), "node")
    require(np.array_equal(xyz[join], coordinates.astype(xyz.dtype)), "Keyword reference coordinates differ")
    if named_elements:
        eids, owners, corners = geometry.elements(deck, "*ELEMENT_SOLID", 8)
    else:
        eids, owners, corners = basic_elements.read_standard_elements(deck, "*ELEMENT_SOLID", 8)
        require(eids.size == sum(len(block.data()) for block in deck.blocks("*ELEMENT_SOLID")),
                "Every standard solid needs one complete row")
    require(len(set(eids)) == eids.size == elements.size and set(owners.tolist()) == set(titles),
            "Solid population or represented Part set differs")
    order = lb._index(elements, eids.tolist(), "solid")
    require(np.array_equal(nodes[solids[order, :8]-1], corners), "Ordered solid corners differ")
    require(np.array_equal(owners, solids[order, 8]), "Solid Part assignment differs")
    a = db.arrays
    labels = np.asarray(a["part_titles_ids"])
    records = np.asarray(a["part_titles"])
    require(labels.dtype.kind in "iu" and records.dtype.kind == "S"
            and labels.shape == records.shape == (len(titles),) and len(set(labels)) == len(titles),
            "Incomplete or duplicate title records")
    printed = {int(i): value.decode("utf8").strip() for i, value in zip(labels, records, strict=True)}
    require(printed == titles, "Part headings differ from the explicitly paired keyword")
    # Avoid changing any loader array, even locally. The output owner map is valid only for this pair.
    by_eid = dict(zip(eids.tolist(), owners.tolist(), strict=True))
    return dict(titles=titles, nodes=len(nodes), solids=len(by_eid), sequential=raw), by_eid
