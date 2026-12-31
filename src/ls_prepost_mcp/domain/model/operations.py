"""JSON-friendly operations on keyword decks, intended as the backend of MCP tools.

* :func:`inspect_deck` - model overview (P01): files, include tree, parameters, parts,
  sections, materials, sets, curves, contacts and reference problems.
* :func:`read_fields` - named fields of matching blocks / rows.
* :func:`edit_deck` - an atomic batch of edits (P02) with dangling-reference guard and
  dry-run / save-as / in-place save (P11). Nothing is written unless every edit succeeds.

Inputs and outputs are plain JSON types; file paths are strings.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from inspect import signature
from pathlib import Path

import numpy as np

from . import (
    contact,
    contact_report,
    contacts,
    controls,
    coordinates,
    generate,
    geometry,
    joint_checks,
    joints,
    lists,
    loads,
    materials,
    mesh,
    parameter_audit,
    persist,
    quality,
    renumber,
    selectors,
    sets,
    solver_rules,
    text,
)
from ._identity import exact_integer, identity_sequence, part_filter
from .blocks import parse_blocks
from .deck import Change, KeywordDeck
from .fields import FieldError, FieldSlot, is_free_format, single_line, stray_text
from .includes import identity
from .layouts import FieldInfo
from .matching import scalar_equal
from .parameters import reference
from .schema import ParameterResolutionError, Unsupported

MAX_DIFF = 20000


def _site(block: object) -> dict:
    return {"keyword": block.name, "file": str(block.file.path), "line": block.line_number}


def _classify_parameter_error(message: str) -> str:
    low = message.lower()
    if "cyclic parameter reference" in low:
        return "cyclic_parameter"
    if "undefined parameter" in low:
        return "undefined_parameter"
    return "parameter_error"


def _values(deck: KeywordDeck, block: object, row: int | None, names: Iterable[str] | None = None) -> dict:
    lay = deck.layout(block)
    infos = list(lay.fields) + (list(lay.rows[row]) if row is not None and lay.key else [])
    wanted = {n.lower() for n in names} if names else None
    records = deck._scopes.visible_records(identity(block.file.path))
    out = {}
    for info in infos:
        if wanted is None or info.name in wanted:
            value = deck._value(block, info)
            entry: dict[str, object] = {
                "value": value.value,
                "raw": value.raw.strip(),
                "parameter": value.parameter,
                "card": value.card,
                "line": value.line,
            }
            # Parameter names are case-insensitive and records are keyed in lower case;
            # the card's spelling (value.parameter) and the definition's own name/raw
            # text are reported unchanged. Only a direct &name / -&name reference maps
            # to one definition; an expression field keeps its text without one.
            ref = reference(value.raw.strip()) if value.parameter else None
            rec = records.get(ref[1].lower()) if ref else None
            if rec is not None:
                entry["definition"] = {
                    "name": rec.definition.name,
                    "raw": rec.definition.raw,
                    "expression": rec.definition.expression,
                    "local": rec.definition.local,
                    "file": str(rec.block.file.path),
                    "line": rec.block.line_number,
                }
            if value.error:
                entry["error"] = value.error
                entry["error_kind"] = _classify_parameter_error(value.error)
            out[info.name] = entry
    return out


def _safe(deck: KeywordDeck, block: object, row: int | None, names: Iterable[str]) -> dict:
    try:
        return {k: v["value"] for k, v in _values(deck, block, row, names).items()}
    except (Unsupported, FieldError, KeyError) as error:
        return {"error": str(error)}


def _set_declaration(deck: KeywordDeck, block: object, base: str) -> dict:
    """Read the set header without treating rule operands or segment nodes as member IDs."""
    title, header, rows = lists.split(block)
    long = deck._long(block)
    width = 20 if long else 10
    first = FieldSlot(header, 0, width, 0 if is_free_format(block.lines[header]) else None)
    sid = exact_integer(deck._value(block, FieldInfo("sid", "int", first, "card1")).value, "sid")
    result = {**_site(block), "sid": sid, "members": None, "member_form": "general"}
    if title is not None:
        result["title"] = block.file.from_text(block.lines[title].strip())
    if base == "*SET_DISCRETE":
        result["member_form"] = "list"
        try:
            spans = [(i * width, width) for i in range(8)]
            if any(stray_text(block.lines[i], spans, long=long, tolerant=False) for i in rows):
                raise FieldError("Unexpected field after the eighth discrete element ID")
            ids = lists.members(block, long)
            if any(n < 1 for n in ids):
                raise FieldError("Expected positive discrete element IDs")
            result["members"] = len(ids)
        except FieldError as error:
            result["error"] = str(error)
            deck.warnings.append(f"{block.name} at {result['file']}:{block.line_number}: {error}")
    elif base == "*SET_SEGMENT":
        result["member_form"] = "segments"
    return result


def inspect_deck(path: str, include_paths: tuple[str, ...] = (), include_mesh: bool = False) -> dict:
    """Overview of a deck without modifying anything."""
    deck = KeywordDeck.load(path, include_paths)
    return inspect_loaded_deck(deck, include_mesh)


def inspect_loaded_deck(deck: KeywordDeck, include_mesh: bool = False) -> dict:
    """The same overview over an already confined snapshot; no second parse."""
    parts, sections, materials, sets, curves, contacts = [], [], [], [], [], []
    elements: dict[str, int] = {}  # element count per *ELEMENT_ keyword (tasks.yaml P01)
    for block in deck.iter_blocks():
        base = lists.base_name(block.name)[0]
        try:
            if base.startswith("*ELEMENT_"):
                rows = deck.layout(block).rows
                elements[block.name] = elements.get(block.name, 0) + sum(1 for _ in rows)
            elif base == "*PART":
                for pid in deck.layout(block).rows:
                    parts.append({**_site(block), "pid": pid,
                                  **_safe(deck, block, pid, ("heading", "secid", "mid", "eosid", "hgid"))})
            elif block.name == "*PART_CONTACT":
                # Unlike the repeatable *PART layout this card has a title and a single PID.
                fields = _safe(deck, block, None, ("pid", "title", "secid", "mid", "eosid", "hgid"))
                if "error" in fields:
                    raise FieldError(fields["error"])
                pid = exact_integer(fields.pop("pid", None), "pid")
                if pid <= 0:
                    raise FieldError("Expected a positive contact Part ID")
                parts.append({**_site(block), "pid": pid, "heading": fields.pop("title", None), **fields})
            elif base.startswith("*SECTION_"):
                sections.append({**_site(block), **_safe(deck, block, None, ("secid", "title"))})
            elif base.startswith("*MAT_") and not base.startswith("*MAT_ADD_"):
                materials.append({**_site(block), **_safe(deck, block, None, ("mid", "tmid", "title"))})
            elif base == "*SET_NODE_ADD":
                sets.append({**_site(block), **_safe(deck, block, None, ("sid", "title")),
                             "members": None, "member_form": "node_set_union", "operand_count": len(deck.members(block))})
            elif base == "*SET_NODE_LIST_GENERATE_INCREMENT":
                from .node_sets import range_rows

                sets.append({**_site(block), **_safe(deck, block, None, ("sid", "title")),
                             "members": None, "member_form": "ranges_with_increment", "range_count": len(range_rows(deck, block))})
            elif lists.is_list_set(block.name):
                ranged = lists.base_name(block.name)[0] in lists.RANGE_SETS
                sets.append({**_site(block), **_safe(deck, block, None, ("sid", "title")),
                             "members": None if ranged else len(deck.members(block)),
                             "member_form": "ranges" if ranged else "list"})
            elif base in {"*SET_DISCRETE", "*SET_SEGMENT", "*SET_SEGMENT_GENERAL", "*SET_NODE_GENERAL",
                          "*SET_BEAM_GENERAL", "*SET_SHELL_GENERAL", "*SET_SOLID_GENERAL", "*SET_PART_GENERAL"}:
                sets.append(_set_declaration(deck, block, base))
            elif lists.is_curve(block.name):
                curves.append({**_site(block), **_safe(deck, block, None, ("lcid", "title")),
                               "points": len(deck.points(block))})
            elif base.startswith("*CONTACT_"):
                names = ("cid", "surfa", "surfb", "surfatyp", "surfbtyp", "ssid", "sstyp", "msid", "mstyp")
                contacts.append({**_site(block), **_safe(deck, block, None, names)})
        except (Unsupported, FieldError) as error:
            deck.warnings.append(f"{block.name} at {_site(block)['file']}:{block.line_number}: {error}")
    report = deck.references(include_mesh)
    return {
        "summary": deck.summary(),
        "include_tree": deck.include_tree(),
        "parameters": [{"name": r.definition.name, "type": r.definition.type, "value": r.definition.value,
                        "raw": r.definition.raw, "expression": r.definition.expression,
                        "local": r.definition.local, "error": r.definition.error, **_site(r.block)}
                       for r in deck.parameters],
        "parts": parts, "sections": sections, "materials": materials, "sets": sets, "elements": elements,
        "curves": curves, "contacts": contacts,
        "references": {**report.summary(), "dangling": report.dangling()[:200],
                       "duplicates": report.duplicates()[:200], "unused": report.unused(),
                       "mesh_checked": include_mesh},
        "read_only": True,
    }


def _candidate_matches(deck: KeywordDeck, block: object, candidate_fields: list[FieldInfo], match: dict) -> bool:
    if not match:
        return True
    by_name: dict[str, list[FieldInfo]] = {}
    for info in candidate_fields:
        by_name.setdefault(info.name, []).append(info)
    for key, wanted in match.items():
        infos = by_name.get(key.lower())
        if not infos:
            return False
        matched = False
        for info in infos:
            fv = deck._value(block, info)
            if fv.error:
                matched = True
                break
            try:
                if scalar_equal(fv.value, wanted, info.kind, mode="find"):
                    matched = True
                    break
            except (ValueError, TypeError, FieldError):
                continue
        if not matched:
            return False
    return True


def read_fields(path: str, keyword: str, match: dict | None = None, fields: list[str] | None = None,
                include_paths: tuple[str, ...] = ()) -> dict:
    """Named fields of every block (and row) matching ``keyword`` and ``match``."""
    if not isinstance(keyword, str) or not keyword.strip():
        raise ValueError("keyword must be a non-empty string")
    if match is not None and not isinstance(match, dict):
        raise ValueError("match must be a dict or None")
    if fields is not None:
        if not isinstance(fields, list) or not fields or not all(isinstance(f, str) and f.strip() for f in fields):
            raise ValueError("fields must be a non-empty list of non-empty field names")
    deck = KeywordDeck.load(path, include_paths)
    criteria = dict(match or {})
    results: list[dict] = []
    errors: list[dict] = []
    matched_pairs = list(_matching(deck, keyword, criteria))
    seen_blocks = {id(block) for block, _ in matched_pairs}
    for block, row in matched_pairs:
        try:
            vals = _values(deck, block, row, fields)
            results.append({**_site(block), "row": row, "fields": vals})
            for fname, fdata in vals.items():
                if "error" in fdata:
                    errors.append({
                        **_site(block),
                        "row": row,
                        "field": fname,
                        "raw": fdata["raw"],
                        "parameter": fdata["parameter"],
                        "kind": fdata["error_kind"],
                        "message": fdata["error"],
                    })
        except ParameterResolutionError as exc:
            results.append({**_site(block), "row": row, "error": str(exc)})
            reported = exc.field_errors or [{
                "field": None,
                "raw": "",
                "parameter": None,
                "kind": _classify_parameter_error(str(exc)),
                "message": str(exc),
                "card": None,
                "line": block.line_number,
            }]
            for err in reported:
                msg = str(err.get("message") or exc)
                errors.append({
                    **_site(block),
                    "row": row,
                    "field": err.get("field"),
                    "raw": err.get("raw", ""),
                    "parameter": err.get("parameter"),
                    "kind": err.get("kind") or _classify_parameter_error(msg),
                    "message": msg,
                })
        except (Unsupported, FieldError, KeyError) as error:
            results.append({**_site(block), "row": row, "error": str(error)})
            errors.append({
                **_site(block),
                "row": row,
                "field": None,
                "raw": "",
                "parameter": None,
                "kind": _classify_parameter_error(str(error)),
                "message": str(error),
            })
    for block in deck.blocks(keyword):
        if id(block) in seen_blocks:
            continue
        try:
            deck.layout(block)
        except ParameterResolutionError as exc:
            if _candidate_matches(deck, block, exc.candidate_fields, criteria):
                reported = exc.field_errors or [{
                    "field": None,
                    "raw": "",
                    "parameter": None,
                    "kind": _classify_parameter_error(str(exc)),
                    "message": str(exc),
                    "card": None,
                    "line": block.line_number,
                }]
                for err in reported:
                    msg = str(err.get("message") or exc)
                    errors.append({
                        **_site(block),
                        "row": None,
                        "field": err.get("field"),
                        "raw": err.get("raw", ""),
                        "parameter": err.get("parameter"),
                        "kind": err.get("kind") or _classify_parameter_error(msg),
                        "message": msg,
                    })
        except Unsupported:
            continue
    return {"keyword": keyword, "match": criteria, "count": len(results), "results": results,
            "errors": errors, "read_only": True}


def _matching(deck: KeywordDeck, keyword: str, match: dict):
    """Node-set identities are discrete for both read and edit entry points."""
    from .node_sets import integer, is_node_set

    identities = [value for key, value in match.items() if key.lower() == "sid"]
    if not identities:
        return deck.find(keyword, **match)
    criteria = {key: value for key, value in match.items() if key.lower() != "sid"}
    candidates = deck.find(keyword, **criteria)
    # Base the policy on actual AST blocks, including glob matches. Preserve
    # legacy non-Node matching if a pattern also selects another set family.
    if not any(is_node_set(block.name) for block, _ in candidates):
        return deck.find(keyword, **match)
    wanted = [integer(value, "Node set SID", positive=True) for value in identities]
    legacy = set(deck.find(keyword, **match)) if any(not is_node_set(block.name) for block, _ in candidates) else set()
    return [(block, row) for block, row in candidates
            if (all(integer(deck.get(block, "sid", row=row).value, "Node set SID", positive=True) == sid for sid in wanted)
                if is_node_set(block.name) else (block, row) in legacy)]


def _target(deck: KeywordDeck, edit: dict) -> tuple[object, int | None]:
    hits = _matching(deck, edit["keyword"], edit.get("match", {}))
    if len(hits) != 1:
        raise FieldError(f"{edit['keyword']} {edit.get('match', {})} matches {len(hits)} targets; need exactly 1")
    return hits[0]


def _file(deck: KeywordDeck, name: str | None) -> object:
    if name is None:
        return deck.main
    wanted = Path(name)
    for source in deck.files.values():
        if identity(source.path) == identity(wanted if wanted.is_absolute() else deck.main_dir / wanted):
            return source
    raise FieldError(f"{name!r} is not a file of this deck")


_TARGETS = {"ids", "select", "selector"}
_TRANSFORMS = {"translate", "rotate", "reflect", "matrix"}


def _target_fields(edit: dict, allowed: set[str] | None = None) -> None:
    if len(_TARGETS.intersection(edit)) > 1:
        raise FieldError("Choose one selection: ids, select or selector")
    if allowed is not None:
        unknown = set(edit) - allowed - _TARGETS - {"op"}
        if unknown:
            raise FieldError(f"Unknown {edit['op']} fields: {sorted(unknown)}")


def _create_set(deck: KeywordDeck, edit: dict) -> Change:
    """Create a set by ids, geometric select, or a Selector.

    For segment sets a reference node Selector keeps complete faces of the solid
    assembly exterior. A Part boundary shared by two solids remains internal.
    A shell Selector keeps each selected shell face in ascending user EID order.
    select.direction filters outward faces. Top-level direction and angle orient
    every chosen face, including faces whose outward normals point the other way.
    """
    kind = edit["kind"]
    representation = edit.get("representation", "list")
    if representation != "list":
        from .node_sets import create_compact

        if kind != "node":
            raise FieldError("Compact GENERATE/ADD creation currently supports only node sets")
        if any(key in edit for key in ("selector", "ids", "select")):
            raise FieldError("Compact node-set definitions cannot also specify a materialized selection")
        allowed = {"op", "kind", "representation", "ranges", "set_ids", "sid", "title", "file"}
        if set(edit) - allowed:
            raise FieldError("Unknown compact node-set request fields")
        sid, blocks, count = create_compact(deck, representation, ranges=edit.get("ranges"), set_ids=edit.get("set_ids"),
            sid=edit.get("sid"), title=edit.get("title"), file=_file(deck, edit.get("file")))
        change = deck.changes[-1]
        change.description = f"created {blocks[0].name} sid={sid} with {count} resolved nodes"
        return change
    if any(key in edit for key in ("ranges", "set_ids")):
        raise FieldError("ranges/set_ids require an explicit compact node-set representation")
    allowed = {"kind", "representation", "sid", "title", "file"}
    if kind == "segment":
        allowed.update({"direction", "angle"})
    _target_fields(edit, allowed)
    sets.require_assembly_ids(deck)
    directed = "direction" in edit
    if "angle" in edit and not directed:
        raise FieldError("Segment angle needs a direction")
    select = {}
    if "selector" in edit:
        if kind == "segment":
            chosen = selectors.selector(edit["selector"])
            if chosen.entity_type == "shell":
                from .shell_segments import create

                return create(deck, chosen, edit, _file(deck, edit.get("file")))
            nodes = np.asarray(_selected(deck, chosen, "node"), dtype=np.int64)
            faces = geometry.exterior_segments(deck)
            items = faces[np.isin(faces, nodes).all(axis=1)].tolist()
        elif kind in ("node", "shell", "solid", "part"):
            items = _selected(deck, edit["selector"], kind)
        else:
            raise FieldError(f"A Selector cannot define a {kind} set; give ids or select")
    elif "ids" in edit:
        items = edit["ids"]
    else:
        select = part_filter(edit.get("select", {}), "Selected")
        if kind == "node":
            items = geometry.select_nodes(deck, **select).tolist()
        elif kind == "segment":
            items = geometry.exterior_segments(deck, **select).tolist()
        elif kind in ("shell", "solid"):
            keyword = "*ELEMENT_SOLID" if kind == "solid" else "*ELEMENT_SHELL"
            items = geometry.select_elements(deck, keyword, **select).tolist()
        else:
            raise FieldError(f"Give explicit ids for a {kind} set")
    if kind == "segment" and "ids" in edit:
        items = sets.segment_rows(items)
    if directed:
        items = geometry.orient_segments(deck, items, edit["direction"], edit.get("angle", 30.0))
    sid, blocks = sets.create_set(deck, kind, items, sid=edit.get("sid"), title=edit.get("title"),
                                  file=_file(deck, edit.get("file")))
    change = deck.changes[-1]
    change.description = f"created {blocks[0].name} sid={sid} with {len(items)} items"
    if kind == "segment":
        target = edit if directed else select
        check = geometry.check_segment_normals(deck, blocks[0], target.get("direction"), target.get("angle", 30.0),
                                               parts=select.get("parts"), require_outward=not directed,
                                               allow_unowned="ids" in edit and not directed)
        if check["failures"]:
            deck.delete(blocks[0], force=True)
            raise FieldError(f"Segment normal check failed on rows {check['failures'][:10]} of the new set")
        if check.get("unowned"):
            change.description += f"; no unique solid owner for {check['unowned']} sampled faces"
        if not check["sampled"]:
            return change
        side = "requested direction" if directed else "all outward"
        change.description += (f"; normals checked on {check['sampled']} sampled segments: {side}"
                               + (f", within {check['max_angle_deg']} deg" if target.get("direction") else ""))
    return change


MESH_OPS = {"detach_shells", "smooth_shells", "transform_nodes", "copy_elements", "array_elements", "offset_shells", "renumber",
            "merge_duplicate_nodes", "delete_elements", "reverse_elements", "unify_shell_normals", "clean_coordinates",
            "quantize_coordinates"}
PROPERTY_OPS = {"add_material": "material", "add_eos": "eos", "add_section": "section", "add_hourglass": "hourglass"}
UNIT_INSERT_PREFIXES = ("*MAT_", "*EOS_", "*SECTION_", "*HOURGLASS", "*LOAD_", "*BOUNDARY_",
                        "*INITIAL_VELOCITY", "*RIGIDWALL_", "*CONSTRAINED_NODAL_RIGID_BODY")
_UNITS_ERROR = "Declare the unit system of the values (units); nothing is converted"
SUMMARY_OPS = MESH_OPS | set(PROPERTY_OPS) | {"add_boundary", "set_control", "add_part", "set_part", "add_contact",
                                             "add_joint"}


def _require_units(edit: dict) -> str:
    units = edit.get("units")
    if not isinstance(units, str) or not units.strip() or len(units) > 100 or not units.isprintable():
        raise FieldError(_UNITS_ERROR)
    return units.strip()


def _requires_units(name: str) -> bool:
    stripped = name.strip()
    if not stripped:
        return False
    if not stripped.startswith("*"):
        stripped = "*" + stripped
    try:
        parsed = text.parse_keyword_line(stripped).name
    except ValueError:
        return False
    return parsed.startswith(UNIT_INSERT_PREFIXES)


def _setup_op(deck: KeywordDeck, edit: dict) -> dict:
    """P05 boundary conditions / loads (``units`` must be declared) and P10 control recipes."""
    if edit["op"] == "set_control":
        return {"cards": controls.apply_recipe(deck, edit["recipe"], dict(edit.get("params") or {}))}
    if edit["op"] == "add_part":
        fields = {k: edit[k] for k in ("title", "secid", "mid", "eosid", "hgid", "tmid", "pid") if k in edit}
        return materials.add_part(deck, **fields, file=_file(deck, edit.get("file")))
    if edit["op"] == "set_part":
        return materials.set_part(deck, edit["pid"], **{k: edit[k] for k in materials.PART_REFS if k in edit})
    if edit["op"] == "add_joint":
        params = {k: v for k, v in edit.items() if k not in ("op", "file")}
        return joints.add_joint(deck, **params, file=_file(deck, edit.get("file")))
    if edit["op"] == "add_contact":
        unknown = set(edit) - {"op", "recipe", "a", "b", "params", "cid", "title", "file"}
        if unknown:
            raise FieldError(f"Unknown add_contact fields: {sorted(unknown)}")
        return contacts.add_contact(deck, edit["recipe"], edit["a"], edit.get("b"), params=edit.get("params"),
                                    cid=edit.get("cid"), title=edit.get("title"), file=_file(deck, edit.get("file")))
    if edit["op"] in PROPERTY_OPS:
        units = _require_units(edit)
        family = PROPERTY_OPS[edit["op"]]
        ident = {"material": "mid", "eos": "eosid", "section": "secid", "hourglass": "hgid"}[family]
        extra = {ident: edit.get(ident), "title": edit.get("title"), "file": _file(deck, edit.get("file"))}
        params = dict(edit.get("params") or {})
        result = (materials.add_hourglass(deck, params, **extra) if family == "hourglass"
                  else materials.KINDS[family](deck, edit["recipe"], params, **extra))
        return {"units": units, **result}
    units = _require_units(edit)
    kind = edit["kind"]
    if not isinstance(kind, str) or kind not in loads.KINDS:
        raise FieldError(f"Unknown boundary kind {kind!r}; use one of {sorted(loads.KINDS)}")
    params = {k: v for k, v in edit.items() if k not in ("op", "kind", "units")}
    action = loads.KINDS[kind]
    try:
        signature(action).bind(deck, **params)
    except TypeError as error:
        raise FieldError(f"Invalid {kind} arguments: {error}") from error
    return {"units": units, **action(deck, **params)}


def _selected(deck: KeywordDeck, value: dict, entity: str) -> list[int]:
    """IDs of a ``core.contracts.Selector`` whose entity type must be ``entity``."""
    chosen = selectors.selector(value)
    if chosen.entity_type != entity:
        raise FieldError(f"Selector entity type {chosen.entity_type!r} does not match the {entity} target")
    return selectors.resolve(deck, chosen).tolist()


def _ids(deck: KeywordDeck, edit: dict, kind: str) -> list[int]:
    """Explicit ``ids``, a geometric ``select`` (box, sphere, plane, parts) or a ``selector``."""
    if "selector" in edit:
        entity = "node" if kind == "node" else ("shell" if edit["keyword"] == "*ELEMENT_SHELL" else "solid")
        return _selected(deck, edit["selector"], entity)
    if "ids" in edit:
        return identity_sequence(edit["ids"], f"{kind} ID")
    select = part_filter(edit.get("select", {}), "Selected")
    if not select:
        raise FieldError("Give ids or select")
    if kind == "node":
        return geometry.select_nodes(deck, **select).tolist()
    return geometry.select_elements(deck, edit["keyword"], **select).tolist()


def _affine(edit: dict) -> tuple[object, object]:
    """``(matrix, offset)`` from ``translate``, ``rotate``, ``reflect`` or ``matrix``/``offset``."""
    if "translate" in edit:
        return None, edit["translate"]
    if "rotate" in edit:
        spec = edit["rotate"]
        matrix = mesh.rotation_matrix(spec["axis"], float(spec["angle_deg"]))
        center = np.asarray(spec.get("center", (0.0, 0.0, 0.0)), dtype=float)
        return matrix, center - matrix @ center
    if "reflect" in edit:
        spec = edit["reflect"]
        return mesh.reflection(spec["normal"], spec.get("point", (0.0, 0.0, 0.0)))
    if "matrix" in edit:
        return edit["matrix"], edit.get("offset")
    raise FieldError("Give translate, rotate, reflect or matrix")


def _transform_options(edit: dict) -> None:
    """A misspelled pivot or a contact option must not become an ordinary transform."""
    for name, allowed in (("rotate", {"axis", "angle_deg", "center"}), ("reflect", {"normal", "point"})):
        if name not in edit:
            continue
        spec = edit[name]
        if not isinstance(spec, Mapping):
            raise FieldError(f"{name} requires an object")
        if name == "reflect" and edit["op"] == "transform_nodes":
            allowed.add("fix_orientation")
            if not isinstance(spec.get("fix_orientation", True), bool):
                raise FieldError("reflect.fix_orientation requires a boolean")
        unknown = set(spec) - allowed
        if unknown:
            raise FieldError(f"Unknown {name} fields: {sorted(unknown)}")


def _require_assembly_mesh(deck: KeywordDeck, operation: str) -> None:
    """An included template's local IDs and coordinates cannot identify an assembly instance."""
    for block in deck.iter_blocks():
        if block.name in ("*INCLUDE_TRANSFORM", "*INCLUDE_AUTO_OFFSET"):
            raise ValueError(f"{operation} cannot apply {block.name} instance offsets or coordinate transforms "
                             f"at {block.file.path}:{block.line_number}. Supply a verified, flattened keyword model.")


def _mesh_op(deck: KeywordDeck, edit: dict) -> dict:
    """P08 operations; each returns its own summary (changes are recorded by the deck)."""
    _require_assembly_mesh(deck, edit["op"])
    op = edit["op"]
    if op in ("detach_shells", "smooth_shells"):
        from . import shell_patch

        _target_fields(edit, set() if op == "detach_shells" else {"iterations", "relaxation", "fixed_nodes"})
        selected = _ids(deck, {**edit, "keyword": "*ELEMENT_SHELL"}, "element")
        if op == "detach_shells":
            return shell_patch.detach(deck, selected)
        fixed = edit.get("fixed_nodes", [])
        if not isinstance(fixed, list):
            raise FieldError("fixed_nodes must be an array")
        return shell_patch.smooth(deck, selected, edit.get("iterations", 1), edit.get("relaxation", 0.5), fixed)
    if op in ("merge_duplicate_nodes", "unify_shell_normals"):
        _target_fields(edit, {"tolerance"} if op == "merge_duplicate_nodes" else {"direction"})
    elif op == "transform_nodes":
        _target_fields(edit, _TRANSFORMS | {"offset"})
    elif op in ("clean_coordinates", "quantize_coordinates", "renumber"):
        if _TARGETS.intersection(edit):
            raise FieldError(f"{op} does not support ids, select or selector")
    else:
        _target_fields(edit)
    if op in ("transform_nodes", "copy_elements", "array_elements"):
        if len(_TRANSFORMS.intersection(edit)) > 1:
            raise FieldError("Choose one transform: translate, rotate, reflect or matrix")
        if "offset" in edit and "matrix" not in edit:
            raise FieldError("offset requires matrix; use translate for a pure translation")
        _transform_options(edit)
    if op in ("copy_elements", "array_elements", "offset_shells") and edit.get("part_id") is not None:
        edit = {**edit, "part_id": exact_integer(edit["part_id"], "Destination Part ID")}
    if op == "clean_coordinates":
        return coordinates.clean_coordinates(deck, edit.get("axes"), edit.get("rel_tol", 1e-9))
    if op == "quantize_coordinates":
        return coordinates.quantize_coordinates(deck, edit.get("axes"), edit.get("magnitude"), edit.get("rel_tol", 1e-9))
    if op == "transform_nodes":
        ids = _ids(deck, edit, "node")
        if "reflect" in edit:
            spec = edit["reflect"]
            return mesh.reflect_nodes(deck, ids, spec["normal"], spec.get("point", (0.0, 0.0, 0.0)),
                                      fix_orientation=spec.get("fix_orientation", True))
        matrix, offset = _affine(edit)
        return mesh.transform_nodes(deck, ids, matrix, offset)
    if op == "copy_elements":
        matrix, offset = _affine(edit) if _TRANSFORMS.intersection(edit) else (None, None)
        return mesh.copy_elements(deck, edit["keyword"], _ids(deck, edit, "element"), matrix=matrix,
                                  offset=offset, part_id=edit.get("part_id"))
    if op == "array_elements":
        matrix, offset = _affine(edit)
        return generate.array_elements(deck, edit["keyword"], _ids(deck, edit, "element"), edit["count"],
                                       matrix=matrix, offset=offset, part_id=edit.get("part_id"))
    if op == "offset_shells":
        return generate.offset_shells(deck, _ids(deck, {**edit, "keyword": "*ELEMENT_SHELL"}, "element"),
                                      edit["distance"], copy=bool(edit.get("copy", True)),
                                      part_id=edit.get("part_id"))
    if op == "renumber":
        if "mapping" in edit:
            if {"first", "last", "start"}.intersection(edit):
                raise FieldError("Choose a mapping or a range of IDs for renumbering")
            return renumber.renumber(deck, edit["kind"], edit["mapping"])
        return renumber.renumber_range(deck, edit["kind"], edit["first"], edit["last"], edit["start"])
    if op == "merge_duplicate_nodes":
        ids = _ids(deck, edit, "node") if _TARGETS.intersection(edit) else None
        return renumber.merge_duplicate_nodes(deck, edit["tolerance"], ids)
    if op == "delete_elements":
        return renumber.delete_elements(deck, edit["keyword"], _ids(deck, edit, "element"),
                                        delete_orphan_nodes=bool(edit.get("delete_orphan_nodes", False)))
    if op == "reverse_elements":
        return mesh.reverse_elements(deck, edit["keyword"], _ids(deck, edit, "element"))
    if op == "unify_shell_normals":
        ids = (_ids(deck, {**edit, "keyword": "*ELEMENT_SHELL"}, "element")
               if _TARGETS.intersection(edit) else None)
        return mesh.unify_shell_normals(deck, ids, edit.get("direction"))
    raise FieldError(f"Unknown mesh op {op!r}")


def _apply(deck: KeywordDeck, edit: dict, *, require_property_units: bool = False) -> list[Change]:
    op = edit.get("op")
    if op == "set":
        block, row = _target(deck, edit)
        return [deck.set(block, edit["field"], edit["value"], card=edit.get("card"), row=row,
                         allow_pending_part_link=False)]
    if op == "set_parameter":
        return [deck.set_parameter(edit["name"], edit["value"], edit.get("file"))]
    if op == "set_members":
        block, _ = _target(deck, edit)
        members = identity_sequence(edit["members"], f"{block.name} member identity")
        return [deck.set_members(block, members)]
    if op == "set_points":
        block, _ = _target(deck, edit)
        return [deck.set_points(block, [(float(a), float(o)) for a, o in edit["points"]])]
    if op == "insert":
        anchor_before = _target(deck, edit["before"])[0] if edit.get("before") else None
        anchor_after = _target(deck, edit["after"])[0] if edit.get("after") else None
        before = len(deck.changes)
        target = _file(deck, edit.get("file")) if edit.get("file") or not (anchor_before or anchor_after) else None
        if "card" in edit:
            card = edit["card"]
            if not isinstance(card, dict) or not isinstance(card.get("keyword"), str) or not card["keyword"].strip():
                raise FieldError("insert card requires a non-empty string 'keyword'")
            fields = card.get("fields", {})
            if not isinstance(fields, dict):
                raise FieldError("insert card 'fields' must be a dict")
            if require_property_units:
                for fname, value in fields.items():
                    if isinstance(value, str):
                        single_line(value, f"{card['keyword']} {fname}")
                if _requires_units(card["keyword"]):
                    _require_units(edit)
                elif edit.get("units") is not None:
                    _require_units(edit)
            deck.insert_card(card["keyword"], fields, options=card.get("options"),
                             file=target, before=anchor_before, after=anchor_after)
        else:
            raw_text = edit.get("text")
            if not isinstance(raw_text, str):
                raise FieldError("insert requires 'card' or string 'text'")
            if require_property_units:
                parsed_blocks = parse_blocks(raw_text.lstrip("\ufeff"))
                if any(blk.kind == "keyword" and _requires_units(blk.name) for blk in parsed_blocks):
                    _require_units(edit)
                elif edit.get("units") is not None:
                    _require_units(edit)
            deck.insert(raw_text, file=target, before=anchor_before, after=anchor_after)
        return deck.changes[before:]
    if op == "create_set":
        return [_create_set(deck, edit)]
    if op == "delete":
        block, row = _target(deck, edit)
        if "row" in edit:
            selected = exact_integer(edit["row"], "Delete row")
            if row is not None and row != selected:
                raise FieldError("Delete row contradicts the matched row")
            row = selected
        force = edit.get("force", False)
        if not isinstance(force, bool):
            raise FieldError("delete.force requires a boolean")
        return [deck.delete(block, force=force, row=row)]
    raise FieldError(f"Unknown edit op {op!r}")


def _needs_mesh_references(edit: dict) -> bool:
    """A raw edit can insert or change a mesh link without being a mesh operation."""
    op = edit.get("op")
    if op == "create_set":
        # Typed node sets already verify all resolved IDs in NodeSets.
        return edit.get("kind") in ("shell", "solid", "segment")
    if op == "add_boundary":
        return edit.get("kind") in ("pressure", "non_reflecting")
    return op in MESH_OPS or op in {"set", "set_parameter", "set_members", "insert", "delete", "add_joint"}


def edit_deck(path: str, edits: list[dict], *, output_dir: str | None = None, in_place: bool = False,
              allow_new_dangling: bool = False, include_paths: tuple[str, ...] = (),
              check_mesh: bool = False, require_property_units: bool = False) -> dict:
    """Apply ``edits`` atomically; save to ``output_dir`` or in place, or only report (dry run).

    The batch fails (nothing written) when any edit fails or, unless ``allow_new_dangling``,
    when the edits create references to IDs that no longer exist.

    Field ops: set, set_parameter, set_members, set_points, insert, delete, create_set.
    Mesh ops (P08, summaries in ``summaries``): transform_nodes (translate / rotate / reflect /
    matrix), copy_elements, array_elements (count + step transform), offset_shells (distance,
    copy?, part_id?), renumber (mapping or first/last/start), merge_duplicate_nodes,
    delete_elements, reverse_elements, unify_shell_normals, clean_coordinates (axes?; one-pass cluster snap),
    quantize_coordinates (axes?, magnitude?; LS-PrePost move-far-and-back);
    targets by ``ids`` or ``select``.
    Setup ops: add_boundary (P05; ``kind`` from loads.KINDS, ``units`` required) and set_control
    (P10; ``recipe`` from controls.RECIPES or ascii, ``params``). Property ops (P03, ``units``
    required): add_material / add_eos / add_section (``recipe``, ``params``), add_hourglass
    (``params``); add_part (title, secid, mid, eosid?, hgid?, tmid?) and set_part (pid + fields).
    Contacts (P06): add_contact (``recipe`` from contacts.RECIPES, sides ``a``/``b``, ``params``
    with fs, ``cid``/``title``).
    """
    if output_dir and in_place:
        raise ValueError("Choose output_dir or in_place, not both")
    deck = KeywordDeck.load(path, include_paths)
    check_mesh = check_mesh or any(_needs_mesh_references(edit) for edit in edits)
    references_before = deck.references(check_mesh)
    applied, summaries = [], []
    boundary_units = None
    for number, edit in enumerate(edits):
        try:
            if edit.get("op") == "add_boundary":
                declared = _require_units(edit)
                if boundary_units is not None and declared != boundary_units:
                    raise FieldError("All boundary edits in a batch must declare the same units")
                boundary_units = declared
            if edit.get("op") in SUMMARY_OPS:
                before = len(deck.changes)
                run = _mesh_op if edit["op"] in MESH_OPS else _setup_op
                summaries.append({"edit": number, "op": edit["op"], **run(deck, edit)})
                changes = deck.changes[before:]
            else:
                changes = _apply(deck, edit, require_property_units=require_property_units)
        except (FieldError, Unsupported, KeyError, IndexError, ValueError) as error:
            return {"status": "failed", "failed_edit": number, "error": f"{type(error).__name__}: {error}",
                    "applied_before_failure": len(applied), "written": False}
        applied.extend({"edit": number, "file": str(c.path), "line": c.line, "keyword": c.keyword,
                        "description": c.description, "exact": c.exact} for c in changes)
    after = deck.references(check_mesh)
    if after.load_issue_count > references_before.load_issue_count:
        return {"status": "failed", "written": False, "error": "Edits introduce unverified load references",
                "load_issues": after.load_issues}
    if after.invalid_contact_count > references_before.invalid_contact_count:
        return {"status": "failed", "written": False, "error": "Edits introduce invalid contact surfaces",
                "invalid_contact_surfaces": after.invalid_contact_surfaces}
    if after.node_set_cycles:
        return {"status": "failed", "written": False,
                "error": f"Node-set ADD cycles prevent a verified edit: {after.node_set_cycles[:10]}"}
    new_dangling = after.new_dangling(references_before)
    diff, truncated = persist.diff_preview(deck, MAX_DIFF)
    result = {"status": "succeeded", "changes": applied, "summaries": summaries, "diff": diff,
              "diff_truncated": truncated, "new_dangling": new_dangling,
              "modified_files": [str(f.path) for f in deck.modified_files()], "warnings": deck.warnings,
              "written": False}
    if new_dangling and not allow_new_dangling:
        result.update(status="failed", error="Edits create dangling references; nothing written")
        return result
    if output_dir:
        result["save"] = deck.save_as(output_dir)
        result["written"] = True
    elif in_place:
        result["save"] = deck.save_in_place()
        result["written"] = True
    return result


def check_deck(path: str, include_paths: tuple[str, ...] = (), thresholds: dict | None = None,
               coincident_tol: float | None = None, include_mesh: bool = True,
               contact_geometry: dict | None = None) -> dict:
    """Model check without LS-PrePost (P09): includes, parameters, references and element quality.

    Errors are objective defects (missing includes, include cycles, parameter errors, dangling
    or duplicate IDs, inverted/degenerate elements). Quality metrics are judged only against
    the given ``thresholds``.
    Explicit ``contact_geometry={}`` adds bounded geometry candidates, never objective defects
    or native Contact Check evidence. None leaves the existing checks unchanged.
    ``complete`` covers every explicitly requested check; ``unchecked`` only lists unread
    keyword/reference/mesh blocks. A zero-contact geometry request is vacuously complete.
    """
    limits = quality.validate_thresholds(thresholds)
    if limits and not include_mesh:
        raise ValueError("Quality thresholds require include_mesh=True")
    geometry_options = contact_report.options(contact_geometry, include_mesh)
    validated_tol = quality.validate_coincident_tolerance(coincident_tol)
    deck = KeywordDeck.load(path, include_paths)
    _require_assembly_mesh(deck, "check_model")
    errors = [{"kind": "include", "message": w} for w in deck.warnings
              if w.startswith(("Missing include", "Include cycle"))]
    errors += [{"kind": "parameter", "name": r.definition.name, "message": r.definition.error,
                **_site(r.block)} for r in deck.parameters if r.definition.error]
    count, samples, unread_parameters = parameter_audit.audit(deck, include_mesh)
    if count:
        errors.append({"kind": "parameter_field", "count": count, "sample": samples})
    parameters_complete = not count and not any(record.definition.error for record in deck.parameters)
    report = deck.references(include_mesh)
    loads.audit_curve_points(deck, report)
    if report.invalid_contact_count:
        errors.append({"kind": "invalid_contact_surface", "count": report.invalid_contact_count,
                       "sample": report.invalid_contact_surfaces})
    if report.node_set_cycles:
        errors.append({"kind": "node_set_cycle", "count": len(report.node_set_cycles),
                       "sample": report.node_set_cycles[:20], "message": "Node-set ADD graph contains cycles"})
    if report.dangling_count:
        errors.append({"kind": "dangling_references", "count": report.dangling_count, "sample": report.dangling()[:50]})
    duplicates = report.duplicates()
    duplicate_error = {"kind": "duplicate_ids", "count": len(duplicates), "sample": duplicates[:50]}
    if duplicates:
        errors.append(duplicate_error)
    too_long, sample = solver_rules.long_free_items(deck)
    if too_long:
        errors.append({"kind": "free_format_item_too_long", "count": too_long, "sample": sample,
                       "message": "comma-separated values must fit the field width (R11 Error 10459)"})
    warnings = list(deck.warnings)
    joint_report = joint_checks.check_joints(deck)
    for kind in sorted({e["kind"] for e in joint_report["errors"]}):
        found = [e for e in joint_report["errors"] if e["kind"] == kind]
        errors.append({"kind": kind, "count": len(found), "sample": found[:20], "message": found[0]["message"]})
    warnings.extend(joint_checks.warning_text(w) for w in joint_report["warnings"][:50])
    for short in solver_rules.short_motion_curves(deck):
        warnings.append(f"{short['keyword']} ({short['file']}:{short['line']}) uses curve {short['lcid']}, which ends "
                        f"at {short['curve_end']:g} but the motion is active until {short['active_until']:g}; past "
                        "the last point R11 takes the prescribed value as 0 (extend the curve)")
    if report.unverified_count:
        warnings.append(f"{report.unverified_count} references to {', '.join(sorted(report.unverified_kinds))} IDs "
                        "could not be verified because a defining block was not read")
    result = {"references": {**report.summary(), "unused": report.unused(), "unverified": report.unverified()[:50]},
              "warnings": warnings, "read_only": True, "mesh_checked": include_mesh,
              "joints": {"checked": len(joint_report["joints"]), "summary": joint_report["joints"][:50],
                         "not_checked": joint_report["not_checked"][:20]}}
    unchecked = [f"References not read: {name} x{count}" for name, count in report.unchecked.items()]
    conflicts = result["references"].get("pid_conflicts")
    counts = conflicts["counts"] if conflicts else {}
    ambiguous = counts.get("cross_kind", 0) + counts.get("mixed", 0)
    if ambiguous:
        # Keep the full safety finding, including every site in the existing sample.
        # A mixed PID has a real same-kind duplicate even when its binding also needs review.
        duplicate_error.update(ambiguous_only_count=counts["cross_kind"],
                               confirmed_count=len(duplicates) - counts["cross_kind"])
        warnings.append(f"{ambiguous} PIDs shared by PART and CNRB require review. "
                        "Cross-kind reuse alone does not establish a solver error. See references.pid_conflicts.")
    unchecked += unread_parameters
    unchecked += [f"Joint check not verified: {u.get('keyword', '')} {u['reason']}" for u in joint_report["unverified"][:20]]
    quality_complete = True
    coincident_complete = True
    duplicate_nodes = any(item["kind"] == "node" for item in duplicates)
    if include_mesh:
        if duplicate_nodes:
            reason = "Duplicate node IDs prevent unique coordinate lookup"
            checked = {
                "definitions": quality.DEFINITIONS, "ok": False, "errors": [],
                "nodes": len(report.defined.get("node", ())), "unchecked_mesh_blocks": [],
                "not_graded": [{"kind": "duplicate_ids", "reason": reason}],
                "coincident_nodes": {"mode": "unchecked", "tolerance": validated_tol, "count": None,
                                     "pairs": [], "truncated": False, "reason": reason},
            }
            result["mesh_checked"] = False
        else:
            checked = quality.check_quality(deck, limits, validated_tol)
        violations, absent, graded = quality.limit_coverage(checked, limits)
        coverage = checked.setdefault("quality_coverage", {})
        quality_complete = coverage["complete"] = graded and coverage.get("complete", True)
        result.update(threshold_violations=violations, thresholds_not_applied=absent)
        coincident = checked.get("coincident_nodes") or {}
        coincident_complete = coincident.get("count") is not None and not coincident.get("truncated", False)
        errors += checked["errors"]
        unchecked += [f"Mesh block not read: {item}" for item in checked["unchecked_mesh_blocks"]]
        result["quality"] = {k: v for k, v in checked.items() if k != "errors"}
        if not duplicate_nodes and not checked["unchecked_mesh_blocks"]:
            noise = coordinates.coordinate_noise(deck)
            result["coordinate_noise"] = noise
            if noise["nodes_affected"]:
                warnings.append(f"{noise['nodes_affected']} nodes have coordinate round-off below "
                                f"{noise['tolerance']:.3g} on axes {''.join(noise['noisy_axes'])}; "
                                "clean_coordinates snaps them to one value per cluster")
    geometry_complete = True
    if geometry_options is not None:
        result["contact_geometry"] = geometry_report = contact_report.estimate(deck, geometry_options)
        geometry_complete = geometry_report["coverage"]["complete"]
        if geometry_report["coverage"]["candidate_nodes_found"]:
            warnings.append("Contact geometry estimate found candidate penetrations; native Contact Check is unverified")
        if geometry_report["not_checked"]:
            warnings.append("Contact geometry estimate has unevaluated contacts; see contact_geometry.not_checked")
    not_executed = [
        {"check": "native_keyword_check",
         "reason": "Native LS-PrePost Keyword Check was not requested (pass native_keyword_check=True on check_model)"},
        {"check": "native_contact_check",
         "reason": "Native LS-PrePost Contact Check was not requested (pass native_contact=True on check_model)"},
        {"check": "solver_validation", "reason": "LS-DYNA solver validation is not executed by check_model"},
    ]
    if geometry_options is None:
        not_executed.append({"check": "contact_geometry",
                             "reason": "Optional keyword contact geometry estimate was not requested (pass contact_geometry={})"})
    if not include_mesh:
        not_executed.append({"check": "mesh_quality", "reason": "Mesh quality checks were skipped (include_mesh=False)"})
        not_executed.append({"check": "coincident_nodes", "reason": "Coincident node check was skipped (include_mesh=False)"})
    elif duplicate_nodes:
        for check in ("mesh_quality", "coincident_nodes", "coordinate_noise"):
            not_executed.append({"check": check, "reason": reason})
    elif validated_tol is None:
        not_executed.append({"check": "proximity_coincident_nodes",
                             "reason": "Only exact coincident nodes (distance == 0) were checked; pass coincident_tolerance > 0 for proximity search"})
    result["not_executed"] = not_executed
    result["errors"] = errors
    result["unchecked"] = unchecked
    result["complete"] = (not unchecked and not ambiguous and parameters_complete and geometry_complete
                          and quality_complete and coincident_complete)
    # ok=True only means no objective defect was found in what was evaluated.
    result["ok"] = not errors
    result["ok_scope"] = "No objective defects in evaluated host checks. Review checks and complete for coverage, limits and findings."
    if ambiguous:
        result["ok_scope"] = ("PID allocation safety check failed. Resolve PART/CNRB ambiguity before reuse. "
                              "Review confirmed_count for actual duplicates and check other findings separately.")
    return result


def check_contacts(path: str, include_paths: tuple[str, ...] = (), tolerance: float = 0.0,
                   max_report: int = 50) -> dict:
    """Initial penetration of every *CONTACT definition at keyword level (P06, read-only)."""
    deck = KeywordDeck.load(path, include_paths)
    results = contact.contact_checks(deck, tolerance, max_report)
    return {"contacts": results, "penetrating_contacts": sum(1 for r in results if r.get("penetrating")),
            "not_checked": sum(1 for r in results if not r["checked"]), "assumptions": contact.ASSUMPTIONS,
            "read_only": True}
