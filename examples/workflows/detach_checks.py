"""Read one plain Quad4 patch with the existing keyword engine and verify an exported seam."""

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from examples.workflows.engineering_request import require
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.access import confined, root_guard
from ls_prepost_mcp.domain.model.shell_propagation import checked_faces, validate_linear_shells

MAX_ID = 99_999_999
CARDS = {"*KEYWORD": 0, "*END": 0, "*TITLE": 1, "*PART": 2, "*SECTION_SHELL": 2, "*MAT_ELASTIC": 1}
TABLES = {"*NODE", "*ELEMENT_SHELL"}


def positive_id(value):
    return type(value) is int and 1 <= value <= MAX_ID


def _check_width(block, layout):
    # PyDYNA omits unused columns. Fail closed if input would be silently dropped.
    ends = {}
    if layout.key:
        for _, lines in layout.rows.lines():
            for index, columns in zip(lines, layout.rows.template, strict=True):
                ends[index] = (len(columns), max(c.offset + c.width for c in columns))
    else:
        for field in layout.fields:
            slot = field.slot
            count, width = ends.get(slot.line, (0, 0))
            ends[slot.line] = (count + 1, max(width, slot.offset + slot.width))
    for index, line in block.data():
        count, width = ends[index]
        if block.name == "*MAT_ELASTIC":
            tail = line.split(",")[count:] if "," in line else [line[width:width+10], line[width+10:width+20]]
            require(len(tail) <= 2 and ("," in line or not line[width+20:].strip())
                    and all(v.strip() in ("", "0") for v in tail), "Reserved material columns must be blank or 0")
        else:
            require(len(line.split(",")) <= count if "," in line else not line[width:].strip(),
                    f"Unexpected field on {block.name} line {index}")


def _values(deck, block, row=None):
    values = {}
    for field in deck.fields(block, row):
        # Blank material/section slots have native defaults that may differ from the provider's.
        if not field.raw.strip():
            continue
        value = field.value
        if field.name != "heading":
            require(not field.parameter and not field.error and type(value) in (int, float)
                    and math.isfinite(value), f"Invalid {block.name} field {field.name}")
        values[field.name] = value
    return values


def _properties(deck, blocks):
    part = _values(deck, blocks["*PART"], next(iter(deck.layout(blocks["*PART"]).rows)))
    section = _values(deck, blocks["*SECTION_SHELL"])
    mat = _values(deck, blocks["*MAT_ELASTIC"])
    require(all(positive_id(part.get(k)) for k in ("pid", "secid", "mid"))
            and positive_id(section.get("secid")) and positive_id(mat.get("mid"))
            and part["secid"] == section["secid"] and part["mid"] == mat["mid"],
            "Expected one unambiguous Part, section and material")
    require(section.get("elform") == 2 and all(section.get(f"t{i}", 0) > 0 for i in range(1, 5)),
            "Specify ELFORM 2 and four positive shell thicknesses")
    require(mat.get("ro", 0) > 0 and mat.get("e", 0) > 0 and -1 < mat.get("pr", 1) < 0.5,
            "Specify elastic density, modulus and Poisson ratio")
    require(not any(part.get(k) for k in ("eosid", "hgid", "grav", "adpopt", "tmid"))
            and not section.get("edgset"), "Additional Part/section references are unsupported")
    # 4.13 writes zeros for omitted controls except PROPT and SETYP.
    part = {k: part.get(k) for k in ("heading", "pid", "secid", "mid")}
    section = {**{"propt": 1, "setyp": 1}, **section}
    return part, {k: v for k, v in section.items() if v}, {k: v for k, v in mat.items() if v}


def _rows(deck, block, required, zeros):
    rows = deck.layout(block).rows
    require(0 < len(rows) == len(block.data()) <= 100_000, "Invalid or oversized mesh table")
    for key in rows:
        fields = _values(deck, block, key)
        require(positive_id(key) and required <= fields.keys() and not any(fields.get(k) for k in zeros),
                f"Unsupported {block.name} row {key}")
        yield key, fields


def edges(face):
    return {tuple(sorted(pair)) for pair in zip(face, face[1:] + face[:1])}


@dataclass
class Patch:
    nodes: dict
    shells: dict
    properties: tuple

    def edge_counts(self):
        return Counter(edge for face in self.shells.values() for edge in edges(face))

    def free(self):
        return sum(n == 1 for n in self.edge_counts().values())


def inspect_deck(path: Path):
    raw = path.read_bytes()
    lines = [x for x in raw.decode("ascii").splitlines() if not x.startswith("$")]
    require(lines and lines[0] == "*KEYWORD" and lines[-1] == "*END", "Expected a plain standard deck")
    for line in lines:
        require(line == line.strip("\t") and re.fullmatch(r"[ -~]+", line), "Invalid record")
        if line.lstrip().startswith("*"):
            require(line in CARDS or line in TABLES, f"Unsupported keyword {line}")
    with confined(root_guard((path,))):
        deck = KeywordDeck.load(path, max_files=1)
        require(deck.main.original == raw and deck.format == "standard" and not deck.warnings
                and not deck.includes, "Unresolved or changed deck")
        blocks = {b.name: b for b in deck.iter_blocks()}
        require(len(blocks) == len(list(deck.iter_blocks())) and TABLES <= blocks.keys(),
                "Use a single node and shell table, no repeated cards")
        for name, count in CARDS.items():
            if name == "*TITLE" and name not in blocks:
                continue
            require(name in blocks and len(blocks[name].data()) == count, f"Expected one standard {name}")
        validate_linear_shells(deck, "Detach")
        for name in ("*NODE", "*ELEMENT_SHELL", "*PART", "*MAT_ELASTIC", "*SECTION_SHELL"):
            _check_width(blocks[name], deck.layout(blocks[name]))
        props = _properties(deck, blocks)
        node_rows = _rows(deck, blocks["*NODE"], {"nid", "x", "y", "z"}, ("tc", "rc"))
        nodes = {}
        for key, values in node_rows:
            require(positive_id(values["nid"]) and key == values["nid"], "Expected integer node IDs")
            nodes[key] = tuple(values[k] for k in "xyz")
        shell_rows = _rows(deck, blocks["*ELEMENT_SHELL"], {"eid", "pid", "n1", "n2", "n3", "n4"},
                           ("n5", "n6", "n7", "n8"))
        shells = {}
        for key, values in shell_rows:
            corners = tuple(values[f"n{i}"] for i in range(1, 5))
            require(all(positive_id(v) for v in (values["eid"], values["pid"], *corners))
                    and key == values["eid"] and values["pid"] == props[0]["pid"]
                    and len(set(corners)) == 4, "Expected Quad4 connectivity within the declared Part")
            shells[key] = corners
    require(set(nodes) == {v for corners in shells.values() for v in corners}, "Unresolved or unused nodes")
    checked_faces(np.array(list(nodes)), np.array(list(nodes.values()), dtype=float), np.array(list(shells.values())))
    mesh = Patch(nodes, shells, props)
    require(max(mesh.edge_counts().values()) <= 2, "Non-manifold shell edge")
    return mesh


def plan(mesh, shell_id, first_node=None):
    require(positive_id(shell_id) and shell_id in mesh.shells, "Select an existing shell by user ID")
    face = mesh.shells[shell_id]
    others = {v for eid, row in mesh.shells.items() if eid != shell_id for v in row}
    shared = sorted(others.intersection(face))
    incidence = mesh.edge_counts()
    seam = [edge for edge in edges(face) if incidence[edge] == 2]
    require(seam and set(shared) == {v for edge in seam for v in edge},
            "Select a shell with a shared edge and no point-only attachments")
    first = max(mesh.nodes) + 1 if first_node is None else first_node
    require(positive_id(first) and first > max(mesh.nodes) and first + len(shared) - 1 <= MAX_ID,
            "Reserve a fresh consecutive eight-column node range above every existing ID")
    mapping = {v: first + index for index, v in enumerate(shared)}
    return dict(parameters=dict(shell_id=shell_id, first_node=first), mapping=mapping,
                connectivity=[mapping.get(v, v) for v in face], free_before=mesh.free(),
                free_after=mesh.free() + 2 * len(seam), nodes_after=len(mesh.nodes) + len(shared),
                shells=len(mesh.shells))


def verify_export(before, after, expected):
    require(expected == plan(before, **expected["parameters"]), "Plan differs from source mesh")
    require(after.properties == before.properties, "Part, section or material changed")
    wanted = dict(before.shells)
    wanted[expected["parameters"]["shell_id"]] = tuple(expected["connectivity"])
    require(after.shells == wanted, "Unexpected shell IDs, renumbering or connectivity")
    nodes = dict(before.nodes)
    for old, new in expected["mapping"].items():
        nodes[new] = before.nodes[old]
    require(after.nodes == nodes, "Unexpected node IDs or coordinate changes")
    require(after.free() == expected["free_after"], "Unexpected free edge count")
