"""ID definitions and cross references between keyword blocks (dangling / duplicate / unused IDs).

Rules are declarative: which keyword fields define an ID of a kind, and which fields refer
to one. Two passes keep large meshes cheap: pass 1 collects defined IDs (row keys of node /
element / part tables are taken as a whole), pass 2 reads references and stores a location
only for dangling references or for explicitly tracked IDs. Blocks whose fields cannot be
read are counted as unchecked, never treated as clean.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from . import links, lists, set_rows
from .blocks import Block
from .fields import FieldError, parse_number, read_text
from .layouts import Layout, RowMap, Unsupported
from .parameters import field_expression, resolve_field
from .schema import DuplicateNodeID, recognized

if TYPE_CHECKING:
    from .deck import KeywordDeck

# (keyword prefix, id field, kind). Longest matching prefix wins.
DEFINITIONS: list[tuple[str, str, str]] = [
    ("*PART", "pid", "part"), ("*CESE_PART", "pid", "part"),  # CESE meshes refer to CESE parts
    ("*CONSTRAINED_NODAL_RIGID_BODY", "pid", "cnrb"),
    ("*SECTION_", "secid", "section"), ("*MAT_", "mid", "material"),
    ("*MAT_THERMAL_", "tmid", "thermal_material"), ("*EOS_", "eosid", "eos"), ("*HOURGLASS", "hgid", "hourglass"),
    ("*DEFINE_CURVE", "lcid", "curve"), ("*DEFINE_TABLE", "tbid", "curve"),
    ("*DEFINE_FUNCTION", "fid", "curve"),  # LS-DYNA accepts a function ID where a curve ID is expected
    ("*DEFINE_COORDINATE_", "cid", "coordinate"), ("*DEFINE_VECTOR", "vid", "vector"),
    ("*DEFINE_BOX", "boxid", "box"), ("*DEFINE_TRANSFORMATION", "tranid", "transformation"),
    ("*SET_DISCRETE", "sid", "discrete_set"),
    ("*SET_NODE", "sid", "node_set"), ("*SET_PART", "sid", "part_set"), ("*SET_SHELL", "sid", "shell_set"),
    ("*SET_SOLID", "sid", "solid_set"), ("*SET_BEAM", "sid", "beam_set"), ("*SET_SEGMENT", "sid", "segment_set"),
    ("*NODE", "nid", "node"), ("*ELEMENT_SHELL", "eid", "shell"), ("*ELEMENT_SOLID", "eid", "solid"),
    ("*ELEMENT_BEAM", "eid", "beam"),
    ("*ELEMENT_TSHELL", "eid", "tshell"), ("*SET_TSHELL", "sid", "tshell_set"),  # thick shells: own ID space
]
NOT_DEFINITIONS = ("*MAT_ADD_",)  # *MAT_ADD_EROSION etc. refer to an existing material
_NODES8 = tuple((f"n{i}", "node") for i in range(1, 9))
# (keyword prefix, ((field, target kind), ...)). Longest matching prefix wins.
REFERENCES: list[tuple[str, tuple[tuple[str, str], ...]]] = [
    ("*PART", (("secid", "section"), ("mid", "material"), ("eosid", "eos"), ("hgid", "hourglass"),
               ("tmid", "thermal_material"))),
    ("*ELEMENT_SHELL", (("pid", "part"),) + _NODES8),
    ("*ELEMENT_SOLID", (("pid", "part"),) + _NODES8),
    ("*ELEMENT_BEAM", (("pid", "part"), ("n1", "node"), ("n2", "node"), ("n3", "node"))),
    ("*MAT_ADD_", (("mid", "material"),)),
    ("*DEFINE_TABLE", (("lcid", "curve"),)),  # builtin rows: VALUE, LCID
    ("*LOAD_SEGMENT", (("lcid", "curve"),)),  # PyDYNA links only N1-N8 of the builtin segment rows
    ("*INTEGRATION_SHELL", (("pid", "part"),)),
    ("*BOUNDARY_FLUX_SEGMENT", (("lcid", "curve"),) + tuple((f"n{i}", "node") for i in range(1, 5))),
    ("*BOUNDARY_FLUX_SET", (("lcid", "curve"),)),  # flux curve (R17 Vol I 5-46); SSID/PSEROD: PyDYNA links  # optional part per integration point (R17 Vol I 29-17)
    ("*DATABASE_CROSS_SECTION_SET", (("ssid", "shell_set"),)),  # PyDYNA links NSID/HSID/BSID/DSID only
    ("*MAT_PIECEWISE_LINEAR_PLASTICITY", (("lcss", "curve"), ("lcsr", "curve"))),
    ("*BOUNDARY_SPC_SET", (("nsid", "node_set"),)), ("*BOUNDARY_SPC_NODE", (("nid", "node"),)),
    ("*BOUNDARY_PRESCRIBED_MOTION_SET", (("nsid", "node_set"), ("lcid", "curve"))),
    ("*BOUNDARY_PRESCRIBED_MOTION_NODE", (("nid", "node"), ("lcid", "curve"))),
    ("*BOUNDARY_PRESCRIBED_MOTION_RIGID", (("pid", "part"), ("lcid", "curve"))),
    ("*BOUNDARY_NON_REFLECTING", (("ssid", "segment_set"),)),
    ("*LOAD_SEGMENT_SET", (("ssid", "segment_set"), ("lcid", "curve"))),
    ("*LOAD_NODE_POINT", (("nid", "node"), ("lcid", "curve"))), ("*LOAD_NODE_SET", (("nsid", "node_set"), ("lcid", "curve"))),
    ("*LOAD_BODY_", (("lcid", "curve"),)),
    ("*INITIAL_VELOCITY", (("nsid", "node_set"),)), ("*INITIAL_VELOCITY_NODE", (("nid", "node"),)),
    ("*CONSTRAINED_NODAL_RIGID_BODY", (("nsid", "node_set"),)),
    # *DATABASE_HISTORY_OPTION, R17 Vol I 16-115: SHELL_SET holds shell sets; TSHELL, TSHELL_ID and
    # TSHELL_SET thick shells (PyDYNA links TSHELL_ID to shells). NODE/NODE_SET/SOLID/BEAM: PyDYNA links.
    ("*DATABASE_HISTORY_SHELL_SET", tuple((f"id{i}", "shell_set") for i in range(1, 9))),
    ("*CONSTRAINED_JOINT_", (("cid", "coordinate"),)),  # FAILURE card 1 (R11 Vol I 10-58)
    ("*DATABASE_HISTORY_TSHELL", tuple((f"id{i}", "tshell") for i in range(1, 9))),
    ("*DATABASE_HISTORY_TSHELL_SET", tuple((f"id{i}", "tshell_set") for i in range(1, 9))),
]
LIST_MEMBERS = {"*SET_NODE_LIST": "node", "*SET_PART_LIST": "part", "*SET_SHELL_LIST": "shell",
                "*SET_NODE": "node", "*SET_PART": "part", "*SET_SHELL": "shell", "*SET_BEAM": "beam",
                "*SET_SOLID": "solid", "*SET_SOLID_LIST": "solid", "*SET_BEAM_LIST": "beam", "*SET_TSHELL_LIST": "tshell",
                "*SET_NODE_ADD": "node_set", "*SET_PART_ADD": "part_set", "*SET_SHELL_ADD": "shell_set",
                "*SET_SOLID_ADD": "solid_set", "*SET_BEAM_ADD": "beam_set", "*SET_SEGMENT_ADD": "segment_set"}
# LS-DYNA contact surface type codes -> referenced kind (5 = all, no reference).
CONTACT_TYPES = {0: "segment_set", 1: "shell_set", 2: "part_set", 3: "part", 4: "node_set", 6: "part_set"}
# (surface ID field, type code field); PyDYNA uses SURFA/SURFATYP or the older SSID/SSTYP names
# (e.g. *CONTACT_AUTOMATIC_SINGLE_SURFACE).
CONTACT_SIDES = (("surfa", "surfatyp"), ("surfb", "surfbtyp"), ("ssid", "sstyp"), ("msid", "mstyp"))
# Fields whose target kind is chosen by a type code in the same card: (id field, code field, code -> kind).
# Only codes verified in the keyword manual are listed; other ID-like fields are guarded in renumber.py.
TYPE_CODED: list[tuple[str, tuple[tuple[str, str, dict[int, str]], ...]]] = [
    ("*CONTACT_", tuple((name, code, CONTACT_TYPES) for name, code in CONTACT_SIDES)),
    # STYP: 1 part set, 2 part, 3 node set (R11 manual, *INITIAL_VELOCITY_GENERATION card 1)
    ("*INITIAL_VELOCITY_GENERATION", (("id", "styp", {1: "part_set", 2: "part", 3: "node_set"}),)),
    # SSTYP (PyDYNA LSTRSTYP): 0 part set, 1 part, 2 segment set; MSTYP (ALESTYP): 0 part set, 1 part (R11 p. 10-99)
    ("*CONSTRAINED_LAGRANGE_IN_SOLID", (("lstrsid", "lstrstyp", {0: "part_set", 1: "part", 2: "segment_set"}),
                                        ("alesid", "alestyp", {0: "part_set", 1: "part"}))),
    # one group per line; IDTYPE: 0 part set, 1 part (R17 manual p. 4-71)
    ("*ALE_MULTI-MATERIAL_GROUP", (("sid", "idtype", {0: "part_set", 1: "part"}),)),
    # ITYPE: 0 rigid body (part), 1 accelerometer, 2 coordinate system (R17 manual, *DATABASE_CROSS_SECTION_SET)
    ("*DATABASE_CROSS_SECTION_SET", (("id", "itype", {0: "part", 2: "coordinate"}),)),
    # LOCAL card: RAID is a rigid body (part) for LST 0, an accelerometer for LST 1 (R11 Vol I 10-57)
    ("*CONSTRAINED_JOINT_", (("raid", "lst", {0: "part"}),)),
]


def coded_rules(base: str) -> tuple[tuple[str, str, dict[int, str]], ...]:
    return tuple(rule for prefix, rules in TYPE_CODED if base.startswith(prefix) for rule in rules)


def coded_pairs(rules: tuple, by_name: dict, block: Block, lookup: dict) -> list[tuple[str, str]]:
    """``(id field, kind)`` of the type-coded references among the fields of one card or row."""
    found = []
    for name, code_name, codes in rules:
        code_info = by_name.get(code_name)
        if code_info is None or name not in by_name:
            continue
        code = _ident(read_text(block.lines[code_info.slot.line], code_info.slot), lookup)
        kind = codes.get(code or 0)
        if kind:
            found.append((name, kind))
    return found
MESH_KINDS = {"node", "shell", "solid", "beam"}
MAX_SITES = 10000


@dataclass
class Site:
    keyword: str
    file: str
    line: int
    field: str
    row: int | None = None


@dataclass
class ReferenceReport:
    defined: dict[str, set[int]] = field(default_factory=lambda: defaultdict(set))
    definition_sites: dict[str, dict[int, list[Site]]] = field(default_factory=lambda: defaultdict(dict))
    referenced: dict[str, set[int]] = field(default_factory=lambda: defaultdict(set))
    dangling_sites: list[tuple[str, int, Site]] = field(default_factory=list)
    dangling_count: int = 0
    tracked: dict[tuple[str, int], list[Site]] = field(default_factory=lambda: defaultdict(list))
    unchecked: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    # Kinds with a definition block that could not be read: their missing IDs are not proof of an error.
    unverified_kinds: set[str] = field(default_factory=set)
    unverified_sites: list[tuple[str, int, Site]] = field(default_factory=list)
    unverified_count: int = 0
    node_set_cycles: list[list[int]] = field(default_factory=list)
    load_issue_count: int = 0
    load_issues: list[dict] = field(default_factory=list)
    invalid_contact_count: int = 0
    invalid_contact_surfaces: list[dict] = field(default_factory=list)
    dangling_counts: Counter[tuple[str, int]] = field(default_factory=Counter)

    def dangling(self) -> list[dict]:
        """Dangling references (locations capped at ``MAX_SITES``; see ``dangling_count``)."""
        return [{"kind": kind, "id": ident, **vars(site)} for kind, ident, site in self.dangling_sites]

    def new_dangling(self, previous: ReferenceReport, limit: int = 200) -> list[dict]:
        """Report missing IDs whose reference count grew, even beyond the location sample."""
        extra = self.dangling_counts - previous.dangling_counts
        if not extra:
            return []
        result = []
        for kind, ident, site in self.dangling_sites:
            key = kind, ident
            if extra[key] and not previous.dangling_counts[key]:
                result.append({"kind": kind, "id": ident, **vars(site)})
                extra[key] -= 1
                if len(result) >= limit:
                    return result
        # For existing broken IDs the sampled location may be an old reference.
        # Give the exact increase without attributing it to an unverified line.
        for (kind, ident), count in extra.items():
            if count:
                result.append({"kind": kind, "id": ident, "additional_references": count})
                if len(result) >= limit:
                    break
        return result

    def unverified(self) -> list[dict]:
        """References to IDs that may be defined in a block that could not be read."""
        return [{"kind": kind, "id": ident, **vars(site)} for kind, ident, site in self.unverified_sites]

    def reserved_pids(self) -> set[int]:
        """IDs unavailable for either a new part or a new nodal rigid body."""
        if self.unverified_kinds.intersection(("part", "cnrb")):
            raise FieldError("Cannot verify PID availability in unreadable parts or nodal rigid bodies")
        return self.defined.get("part", set()) | self.defined.get("cnrb", set())

    def duplicates(self) -> list[dict]:
        """IDs defined more than once; ``*SET_..._COLLECT`` blocks sharing a SID are one merged set."""
        # CNRB and PART share PID allocation. A body alone cannot satisfy an element's
        # part reference, so combine their sites only for the collision check.
        groups = self.definition_sites.copy()
        if bodies := groups.pop("cnrb", None):
            parts = groups["part"] = groups.get("part", {}).copy()
            for pid, sites in bodies.items():
                parts[pid] = [*parts.get(pid, ()), *sites]
        return [{"kind": kind, "id": ident, "sites": [vars(s) for s in sites]}
                for kind, defs in groups.items() for ident, sites in defs.items()
                if len(sites) > 1 and not all(lists.collected(s.keyword) for s in sites)]

    def pid_conflicts(self) -> dict | None:
        """Classify the complete PID allocation check before sampling any sites.

        LS-DYNA R16 Vol I 10-147 and 37-5 define the two PID fields. Reuse
        across them needs review in the consuming context. It does not by
        itself prove repeated definitions of one entity or a solver failure.
        """
        parts = self.definition_sites.get("part", {})
        bodies = self.definition_sites.get("cnrb", {})
        ids = {"same_kind": [], "mixed": [], "cross_kind": []}
        for pid in parts.keys() | bodies.keys():
            n, m = len(parts.get(pid, ())), len(bodies.get(pid, ()))
            if n + m > 1:
                category = "same_kind" if not n or not m else "mixed" if n > 1 or m > 1 else "cross_kind"
                ids[category].append(pid)
        counts = {name: len(values) for name, values in ids.items()}
        if not sum(counts.values()):
            return None
        return {
            "count": sum(counts.values()), "counts": counts,
            "ids": {name: sorted(values)[:200] for name, values in ids.items()},
            "ids_truncated": max(counts.values()) > 200,
            "scope": ("Each PID counted once. same_kind repeats PART or CNRB. mixed repeats a kind "
                      "and spans both. cross_kind has one PART and one CNRB and requires review."),
            "solver_validated": False,
        }

    def unused(self, kinds: tuple[str, ...] = ("section", "material", "eos", "hourglass", "curve")) -> dict:
        return {kind: sorted(self.defined.get(kind, set()) - self.referenced.get(kind, set())) for kind in kinds}

    def load_issue(self, site: Site, value: str, message: str, *, first: bool = True) -> None:
        """Keep unsupported load references distinct from a proven dangling positive ID."""
        self.load_issue_count += 1
        if first:
            self.unchecked[site.keyword] += 1
        if len(self.load_issues) < 20:
            self.load_issues.append({**vars(site), "value": value, "message": message})

    def summary(self) -> dict:
        result = {"defined": {k: len(v) for k, v in self.defined.items() if v},
                "dangling": self.dangling_count, "duplicates": len(self.duplicates()),
                "unverified_dangling": self.unverified_count, "unverified_kinds": sorted(self.unverified_kinds),
                "unchecked_blocks": dict(self.unchecked)}
        if self.load_issue_count:
            result["load_issues"] = {"count": self.load_issue_count, "sample": self.load_issues}
        if self.node_set_cycles:
            result["node_set_cycles"] = len(self.node_set_cycles)
        if conflicts := self.pid_conflicts():
            result["pid_conflicts"] = conflicts
        return result


def _rule(name: str, rules: list) -> object | None:
    best, best_len = None, -1
    for prefix, *rest in rules:
        hit = name == prefix or name.startswith(prefix + "_") or (prefix.endswith("_") and name.startswith(prefix))
        if hit and len(prefix) > best_len:
            best, best_len = rest, len(prefix)
    return best


def _ident(text: str, lookup: dict) -> int | None:
    text = text.strip()
    if not text:
        return None
    if field_expression(text) is not None:
        try:
            value = resolve_field(text, lookup)
        except FieldError:
            return None
    else:
        try:
            value = int(text)
        except ValueError:
            try:
                value = parse_number(text)
            except FieldError:
                return None
    # LS-DYNA IDs have at most 10 digits; larger values are data read through misaligned cards.
    return int(value) if isinstance(value, (int, float)) and float(value).is_integer() and 0 < value < 10**10 else None


@dataclass
class _Plan:
    block: Block
    layout: Layout
    definition: tuple[str, str] | None
    refs: list[tuple[str, str]]
    coded: tuple
    members: str | None
    load_unchecked: bool = False


def _plans(deck: KeywordDeck, include_mesh: bool, report: ReferenceReport) -> list[_Plan]:
    plans = []
    for block in deck.iter_blocks():
        base = lists.base_name(block.name)[0]
        definition = None if base.startswith(NOT_DEFINITIONS) else _rule(base, DEFINITIONS)
        refs = _references(block.name, base, include_mesh)
        coded = coded_rules(base)
        members = LIST_MEMBERS.get(base)
        mesh = (definition and definition[1] in MESH_KINDS) or base.startswith("*ELEMENT_")
        if mesh and not include_mesh:
            continue
        if not (definition or refs or coded or members):
            if not recognized(block.name):  # unknown keyword: its references cannot be known
                report.unchecked[block.name] += 1
            continue
        try:
            layout = deck.layout(block)
        except (Unsupported, FieldError) as error:
            if isinstance(error, DuplicateNodeID):
                # Ambiguous coordinates cannot be used. Keep the conflicting source locations.
                for nid, positions in error.sites.items():
                    sites = report.definition_sites["node"].setdefault(nid, [])
                    sites.extend(Site(block.name, str(block.file.path), block.line_number + line, "nid", nid)
                                 for line in positions)
            report.unchecked[block.name] += 1
            if definition:
                report.unverified_kinds.add(definition[1])
            continue
        if members and not include_mesh and members in MESH_KINDS:
            members = None
        if set_rows.is_general(base):
            report.unchecked[block.name] += 1  # the SID is read; row IDs depend on OPTION and are not checked
        plans.append(_Plan(block, layout, tuple(definition) if definition else None,
                           _expand(refs, layout), coded, members))
    return plans


def _references(name: str, base: str, include_mesh: bool) -> list[tuple[str, str]]:
    """Hand rules first, then PyDYNA link fields; mesh targets only when the mesh is scanned."""
    hand = _rule(base, REFERENCES)
    pairs = list(hand[0]) if hand else []
    named = {field for field, _ in pairs}
    pairs += [(field, kind) for field, kind in links.link_fields(name) if field not in named]
    if set_rows.increment_kind(base):
        pairs = [pair for pair in pairs if pair[0] not in ("bbeg", "bend")]  # range ends, not references
    return [(field, kind) for field, kind in pairs if include_mesh or kind not in MESH_KINDS]


def _expand(pairs: list[tuple[str, str]], layout: Layout) -> list[tuple[str, str]]:
    """Add layout fields that repeat a linked name with a suffix (``lcid_2``)."""
    if not pairs:
        return []
    names = {info.name for info in layout.fields}
    if isinstance(layout.rows, RowMap):
        names |= {column.name for columns in layout.rows.template for column in columns}
    else:
        names |= {info.name for infos in layout.rows.values() for info in infos}
    kinds = dict(pairs)
    extra = [(name, kinds[name.rsplit("_", 1)[0]]) for name in sorted(names)
             if "_" in name and name.rsplit("_", 1)[1].isdigit() and name.rsplit("_", 1)[0] in kinds
             and name not in kinds]
    return list(pairs) + extra


def _site(plan: _Plan, line_index: int, name: str, row: int | None) -> Site:
    return Site(plan.block.name, str(plan.block.file.path), plan.block.line_number + line_index, name, row)


# Restrict the audit to supported typed cards. Zero IDs can mean "all nodes"
# elsewhere (e.g. RIGIDWALL_PLANAR), and signed curve references have other
# interpretations outside this contract. Leave those cases unverified.
_LOAD_TARGETS = {
    "*LOAD_SEGMENT_SET": ("ssid", "lcid"),
    "*LOAD_NODE_SET": ("nsid", "lcid"),
    "*LOAD_NODE_POINT": ("nid", "lcid"),
    "*LOAD_BODY_X": ("lcid",), "*LOAD_BODY_Y": ("lcid",), "*LOAD_BODY_Z": ("lcid",),
    "*BOUNDARY_NON_REFLECTING": ("ssid",),
    "*BOUNDARY_SPC_SET": ("nsid",),
    "*BOUNDARY_PRESCRIBED_MOTION_SET": ("nsid", "lcid"),
    "*BOUNDARY_PRESCRIBED_MOTION_RIGID": ("pid", "lcid"),
    "*INITIAL_VELOCITY_GENERATION": ("styp", "id"),
}


def _check_load(plan: _Plan, fields: dict, lookup: dict, report: ReferenceReport, row: int | None) -> None:
    block = plan.block
    base = lists.base_name(block.name)[0]
    for name in _LOAD_TARGETS.get(base, ()):
        if name not in fields:
            continue
        slot = fields[name].slot
        raw = read_text(block.lines[slot.line], slot).strip()
        value = _ident(raw, lookup)
        if name == "styp":
            if value in (1, 2, 3):
                continue
            reason = "Cannot determine initial velocity target type. Supported STYP values are 1, 2 and 3."
        elif value is None:
            reason = "Cannot verify this target as a positive integer reference"
        else:
            continue
        report.load_issue(_site(plan, slot.line, name, row), raw, reason, first=not plan.load_unchecked)
        plan.load_unchecked = True


def _checked_pairs(plan: _Plan, fields: dict, lookup: dict, report: ReferenceReport,
                   row: int | None = None) -> list[tuple[str, str]]:
    """Keep invalid contact types distinct from a blank (= segment set) type field."""
    block = plan.block
    if fields and block.name.startswith(("*LOAD_", "*BOUNDARY_", "*INITIAL_VELOCITY_GENERATION")):
        _check_load(plan, fields, lookup, report, row)
    if not block.name.startswith("*CONTACT_") or (not fields and plan.layout.rows):
        return coded_pairs(plan.coded, fields, block, lookup)
    from .contact import SUPPORTED_CONTACTS, contact_family

    family = contact_family(block.name.removesuffix("_MPP"))
    if family.endswith(("_MPP_ID", "_MPP_TITLE")):
        family = family.rsplit("_", 2)[0]
    if family not in SUPPORTED_CONTACTS:
        return coded_pairs(plan.coded, fields, block, lookup)

    def cell(name: str) -> str:
        slot = fields[name].slot
        return read_text(block.lines[slot.line], slot).strip()

    def invalid(name: str, reason: str) -> None:
        report.invalid_contact_count += 1
        if len(report.invalid_contact_surfaces) < 20:
            index = fields[name].slot.line if name in fields else 0
            site = _site(plan, index, name, row)
            report.invalid_contact_surfaces.append(
                {**vars(site), "value": cell(name) if name in fields else "", "message": reason})

    if not any(name in fields and typ in fields for name, typ in CONTACT_SIDES):
        invalid("surfa", "Missing contact surface definition card")
        return []
    pairs = []
    for name, type_name in CONTACT_SIDES:
        if name not in fields or type_name not in fields:
            continue
        side_b = name in ("surfb", "msid")
        if side_b and family.endswith("_SINGLE_SURFACE") and cell(name) in ("", "0"):
            continue
        raw = cell(type_name)
        try:
            code = resolve_field(raw, lookup) if field_expression(raw) else parse_number(raw or "0")
        except FieldError:
            code = None
        # R16 Vol I, CONTACT 11-24/25. Type 4 only exists on A. Type 5
        # ignores the ID. Type 7 is legal, but a tree branch needs its own lookup.
        if code not in range(8) or (side_b and code == 4):
            invalid(type_name, "Unknown or inapplicable contact surface type")
        elif code == 5:
            continue
        elif _ident(cell(name), lookup) is None:
            invalid(name, "A positive surface ID is required for this contact type")
        elif code == 7:
            report.unchecked[block.name] += 1
        else:
            pairs.append((name, CONTACT_TYPES[code]))
    return pairs


def _define(report: ReferenceReport, kind: str, ident: int, site: object, track: set) -> None:
    """Record a definition; ``site`` is a Site or a zero-argument factory (built only when needed)."""
    seen = ident in report.defined[kind]
    report.defined[kind].add(ident)
    if kind not in MESH_KINDS or seen or (kind, ident) in track:
        made = site() if callable(site) else site
        if kind not in MESH_KINDS or seen:
            sites = report.definition_sites[kind].setdefault(ident, [])
            if seen and kind in MESH_KINDS and not sites:
                sites.append(Site("?", "", 0, "first definition (mesh, location not kept)"))
            sites.append(made)
        if (kind, ident) in track:
            report.tracked[("def", kind, ident)].append(made)


def _refer(report: ReferenceReport, kind: str, ident: int, site: object, track: set) -> None:
    report.referenced[kind].add(ident)
    dangling = ident not in report.defined.get(kind, ())
    if dangling or (kind, ident) in track:
        made = site() if callable(site) else site
        if dangling and kind in report.unverified_kinds:
            report.unverified_count += 1
            if len(report.unverified_sites) < MAX_SITES:
                report.unverified_sites.append((kind, ident, made))
        elif dangling:
            report.dangling_count += 1
            report.dangling_counts[kind, ident] += 1
            if len(report.dangling_sites) < MAX_SITES:
                report.dangling_sites.append((kind, ident, made))
        if (kind, ident) in track:
            report.tracked[("ref", kind, ident)].append(made)


def collect(deck: KeywordDeck, include_mesh: bool = True, track: set[tuple[str, int]] | None = None) -> ReferenceReport:
    """Scan all blocks. ``include_mesh=False`` skips node/element tables; ``track`` keeps locations."""
    report, track = ReferenceReport(), track or set()
    plans = _plans(deck, include_mesh, report)
    unread_node_sites = {nid: list(sites) for nid, sites in report.definition_sites.get("node", {}).items()}
    for plan in plans:  # pass 1: definitions
        if not plan.definition:
            continue
        name, kind = plan.definition
        rows, lookup = plan.layout.rows, deck.lookup(plan.block)
        if isinstance(rows, RowMap) and plan.layout.key == name:
            located = rows.locate(name)
            for key, indices in rows.lines():
                _define(report, kind, key, lambda i=indices, k=key: _site(plan, i[located[0]], name, k), track)
            continue
        for row, infos in ([(None, plan.layout.fields)] if plan.layout.fields else []) + list(plan.layout.rows.items()):
            for info in infos:
                if info.name == name:
                    ident = _ident(read_text(plan.block.lines[info.slot.line], info.slot), lookup)
                    if ident is not None:
                        _define(report, kind, ident, _site(plan, info.slot.line, name, row), track)
    if sites := report.definition_sites.get("node"):
        # Only revisit readable node rows for a model with conflicts. Do not keep a Site per node.
        for nid in sites:
            sites[nid] = unread_node_sites.get(nid, [])
        for plan in plans:
            if plan.definition != ("nid", "node") or not isinstance(plan.layout.rows, RowMap):
                continue
            for nid, indices in plan.layout.rows.lines():
                if nid in sites:
                    sites[nid].append(_site(plan, indices[0], "nid", nid))
    for plan in plans:  # pass 2: references
        lookup = deck.lookup(plan.block)
        layout = plan.layout
        header = {info.name: info for info in layout.fields}
        pairs = list(plan.refs)
        pairs += _checked_pairs(plan, header, lookup, report)
        for name, target in pairs:
            if name in header:
                info = header[name]
                ident = _ident(read_text(plan.block.lines[info.slot.line], info.slot), lookup)
                if ident is not None:
                    _refer(report, target, ident, _site(plan, info.slot.line, name, None), track)
        if isinstance(layout.rows, RowMap):
            located = {name: layout.rows.locate(name) for name, _ in pairs}
            for key, indices in layout.rows.lines():
                for name, target in pairs:
                    spot = located.get(name)
                    if spot is None:
                        continue
                    ident = _ident(layout.rows.cell(indices, spot), lookup)
                    if ident is not None:
                        _refer(report, target, ident,
                               lambda i=indices, s=spot, n=name, k=key: _site(plan, i[s[0]], n, k), track)
        else:
            for row, infos in layout.rows.items():
                by_name = {info.name: info for info in infos}
                for name, target in pairs + _checked_pairs(plan, by_name, lookup, report, row):
                    if name in by_name:
                        info = by_name[name]
                        ident = _ident(read_text(plan.block.lines[info.slot.line], info.slot), lookup)
                        if ident is not None:
                            _refer(report, target, ident, _site(plan, info.slot.line, name, row), track)
        if plan.members:
            try:
                members = deck.members(plan.block)
            except (FieldError, Unsupported):
                report.unchecked[plan.block.name] += 1
                members = []
            for ident in members:
                _refer(report, plan.members, ident, lambda: _site(plan, 0, "members", None), track)
    from .node_sets import NodeSets

    try:
        report.node_set_cycles = NodeSets(deck).add_cycles()
    except (FieldError, Unsupported):
        report.unchecked["node_set_add_graph"] += 1
    return report


def defined_by(deck: KeywordDeck, block: Block) -> list[tuple[str, int]]:
    """``(kind, id)`` pairs that ``block`` defines (used before deleting it)."""
    base = lists.base_name(block.name)[0]
    definition = None if base.startswith(NOT_DEFINITIONS) else _rule(base, DEFINITIONS)
    if not definition:
        return []
    name, kind = definition
    try:
        layout = deck.layout(block)
    except Unsupported:
        return []
    if isinstance(layout.rows, RowMap) and layout.key == name:
        return [(kind, key) for key in layout.rows]
    lookup = deck.lookup(block)
    found = []
    for _, infos in ([(None, layout.fields)] if layout.fields else []) + list(layout.rows.items()):
        for info in infos:
            if info.name == name:
                ident = _ident(read_text(block.lines[info.slot.line], info.slot), lookup)
                if ident is not None:
                    found.append((kind, ident))
    return found


class ReferencedError(FieldError):
    """A block cannot be deleted because IDs it defines are still referenced."""


def _check_parameter_delete(deck: KeywordDeck, block: Block) -> None:
    """Re-evaluate in the real include scope without the definitions being removed."""
    from .parameter_audit import audit

    removed = [r.definition.name for r in deck.parameters if r.block is block]
    if not removed:
        return
    before, _, unread = audit(deck, True)
    prior = {(r.block, r.definition.key) for r in deck.parameters if r.definition.error}
    source = block.file
    position = source.blocks.index(block)
    source.blocks.pop(position)
    source.invalidate_line_numbers()
    try:
        deck._rebuild()
        after, sample, missing = audit(deck, True)
        errors = [r.definition.error for r in deck.parameters
                  if r.definition.error and (r.block, r.definition.key) not in prior]
        if after > before or errors or len(missing) > len(unread):
            detail = errors or [item["message"] for item in sample] or missing
            raise ReferencedError(f"Deleting parameters {removed} leaves unresolved references: {detail[:5]}")
    finally:
        source.blocks.insert(position, block)
        source.invalidate_line_numbers()
        deck._rebuild()


def _check_unread_elements(deck, owned, unchecked):
    """A missing keyword schema cannot be taken as proof of no mesh users."""
    from . import basic_elements

    targets = {(kind, ident) for kind, ident in owned if kind in {"node", "part"}}
    names = {key for key in unchecked if key.startswith("*ELEMENT_")}
    if not targets or not names or basic_elements.named_elements_available():
        return
    for name in sorted(names):
        try:
            if name == "*ELEMENT_BEAM":
                rows = _plain_beams(deck)
            elif name in ("*ELEMENT_SOLID", "*ELEMENT_SHELL"):
                _, parts, cells = basic_elements.read_standard_elements(
                    deck, name, 8 if name == "*ELEMENT_SOLID" else 4,
                )
                rows = zip(parts, cells, strict=True)
            else:
                raise Unsupported("unrecognised connectivity")
            for part, nodes in rows:
                if ("part", int(part)) in targets:
                    raise ReferencedError(f"part {part} used by {name}.pid")
                for index, nid in enumerate(nodes, 1):
                    if ("node", int(nid)) in targets:
                        raise ReferencedError(f"node {nid} used by {name}.n{index}")
        except Unsupported as error:
            raise ReferencedError(f"Cannot exclude references from {name}: {error}") from error


def _plain_beams(deck):
    """Read the standard EID, PID, N1, N2 and optional orientation node for deletion checks only."""
    import re

    from .fields import is_free_format
    from .schema import block_format
    from .text import body

    seen = set()
    for block in deck.blocks("*ELEMENT_BEAM"):
        if (block.name != "*ELEMENT_BEAM" or block.keyword.extra
                or block_format(block, deck.format) != "standard" or not block.data()):
            raise Unsupported("expected a standard beam card")
        for index, line in block.data():
            text = body(line).rstrip()
            fields = text.split(",") if is_free_format(line) else [text[i:i+8] for i in range(0, len(text), 8)]
            if len(fields) not in (4, 5) or not all(re.fullmatch(r"[0-9]{1,8}", f.strip()) for f in fields):
                raise Unsupported(f"expected explicit beam IDs on data line {index + 1}")
            eid, pid, *nodes = map(int, fields)
            if eid in seen or not eid or not pid or not all(nodes[:2]):
                raise Unsupported(f"invalid beam IDs on data line {index + 1}")
            seen.add(eid)
            yield pid, nodes


def check_delete(deck: KeywordDeck, block: Block, *, row: int | None = None) -> None:
    """Raise :class:`ReferencedError` if deleting ``block`` would leave dangling references."""
    if block.name.startswith("*PARAMETER"):
        _check_parameter_delete(deck, block)
        return
    owned = defined_by(deck, block)
    if row is not None:
        owned = [(kind, ident) for kind, ident in owned if ident == row]
    if not owned:
        return
    track = set(owned)
    # A part's consumers include mesh elements even though the definition itself is not a mesh row.
    mesh = any(kind == "part" or kind in MESH_KINDS for kind, _ in owned)
    report = collect(deck, include_mesh=mesh, track=track)
    _check_unread_elements(deck, owned, report.unchecked)
    inside = range(block.line_number, block.line_number + len(block.lines))
    problems = []
    for kind, ident in owned:
        others = [s for s in report.tracked.get(("def", kind, ident), [])
                  if not (s.file == str(block.file.path) and s.line in inside)]
        if others:
            continue  # another definition of the same ID remains
        for site in report.tracked.get(("ref", kind, ident), []):
            problems.append(f"{kind} {ident} used by {site.keyword}.{site.field} at {site.file}:{site.line}")
    if problems:
        shown = "; ".join(problems[:20]) + (f"; ... {len(problems) - 20} more" if len(problems) > 20 else "")
        raise ReferencedError(f"Deleting {block.name} leaves dangling references: {shown}")
