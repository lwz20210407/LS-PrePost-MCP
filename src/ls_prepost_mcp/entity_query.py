"""G04 identification over the shared keyword and result readers; no sibling guessing."""

from __future__ import annotations

import hashlib
import re
import sys
from contextlib import ExitStack

import numpy as np

from .core.contracts import CheckResult, IdSelection, JobResult, NoSelection, Selector
from .core.validation import unit_label
from .domain.model import KeywordDeck, geometry
from .domain.model.layouts import Unsupported
from .domain.model.operations import inspect_loaded_deck
from .domain.model.selectors import resolve
from .domain.results import lasso_backend as lb
from .domain.results.family import reading_family
from .jobs import atomic_json
from .paired_sets import bind_sets, has_sets
from .post_backend import selected_database
from .result_entities import binary_tables, missing_links, result_geometry, select_result
from .units import Unit

FAMILIES = {"solid": ("*ELEMENT_SOLID", 8), "shell": ("*ELEMENT_SHELL", 4)}
BEAM_SCOPE = "Plain *ELEMENT_BEAM N1/N2 endpoints only; no orientation nodes or section geometry"
DISCRETE_SCOPE = "Plain *ELEMENT_DISCRETE N1/N2 endpoints only; no vector ID, offset or ground inference"


def _sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _uid(value):
    return (
        int(value)
        if isinstance(value, (int, np.integer)) and not isinstance(value, (bool, np.bool_)) and value > 0
        else None
    )


def keyword_part_rows(deck, info):
    """Complete the Part inventory from the same loaded snapshot, including explicit PART_CONTACT."""
    parts = [dict(row, source="model_info") for row in info["parts"]]
    contacts = {}
    for block in deck.blocks("*PART_CONTACT"):
        if block.name != "*PART_CONTACT":
            raise ValueError("Unsupported *PART_CONTACT variant")
        ids = {key: _uid(deck.get(block, key).value) for key in ("pid", "mid", "secid")}
        if None in ids.values() or ids["pid"] in contacts:
            raise ValueError("Invalid or duplicate *PART_CONTACT identity")
        contacts[ids["pid"]] = dict(
            **ids,
            keyword=block.name,
            heading=deck.get(block, "title").value,
            file=str(block.file.path),
            line=block.line_number,
            source="KeywordDeck.get",
        )
    # If the upstream overview also supplies this card, bind it to the
    # actual declaration and keep just one copy. Never overwrite a collision.
    for row in parts:
        if row["keyword"] != "*PART_CONTACT":
            continue
        match = contacts.pop(row["pid"], None)
        if not match or any(row.get(k) != match[k] for k in ("mid", "secid", "file", "line")):
            raise ValueError("Inconsistent *PART_CONTACT declaration")
    parts.extend(contacts.values())
    if len({row["pid"] for row in parts}) != len(parts):
        raise ValueError("Duplicate Part IDs cannot be identified unambiguously")
    return parts


def _endpoint_table(deck, info, definitions, node_ids, family):
    """Read only ordinary two-endpoint connectivity through the shared keyword layouts."""
    keyword = "*ELEMENT_" + family.upper()
    section_kind = "*SECTION_" + family.upper()
    rows, seen = [], set()
    for block in deck.blocks(keyword):
        if block.name != keyword:
            raise ValueError(f"Only plain {keyword} endpoint connectivity is supported")
        for row in deck.layout(block).rows:
            values = tuple(_uid(deck.get(block, k, row=row).value) for k in ("eid", "pid", "n1", "n2"))
            eid, pid, _, _ = values
            if None in values or eid in seen or pid not in definitions:
                raise ValueError(f"Invalid {family} ID, Part or endpoint")
            rows.append(values)
            seen.add(eid)
    if not rows or len(rows) != info["elements"].get(keyword):
        raise ValueError(f"Incomplete {family} endpoint inventory")
    sections = {}
    for section in info["sections"]:
        sections.setdefault(section.get("secid"), []).append(section["keyword"].removesuffix("_TITLE"))
    for pid in {row[1] for row in rows}:
        secid = _uid(definitions[pid].get("secid"))
        if secid is None or sections.get(secid) != [section_kind]:
            raise ValueError(f"{family.title()} Part requires a unique {family} section")
    table = np.asarray(rows, dtype=np.int64)
    if not np.isin(table[:, 2:], node_ids).all():
        raise ValueError(f"{family.title()} references missing endpoint node")
    return table[:, 0], table[:, 1], table[:, 2:]


def _check_part_scope(predicate, definitions):
    """Check every Part operand before projection to nodes can discard unknown IDs."""
    pending = [predicate]
    while pending:
        current = pending.pop()
        if current.kind == "boolean":
            pending.extend(current.operands)
        elif current.kind in ("parts", "surface"):
            ids = current.part_ids if current.kind == "surface" else current.ids
            missing = sorted(set(ids).difference(definitions))
            if missing:
                raise ValueError(f"Part IDs not defined in the keyword model: {missing[:10]}")


def _part_node_filter(deck, predicate, tables):
    """Keep read-only Part filters and ownership rows on the same verified connectivity.

    Apply before resolving Boolean operations so a difference can also remove endpoints.
    Mesh edits retain the selector adapter's original solid/shell scope.
    """
    if predicate.kind == "boolean":
        operands = tuple(_part_node_filter(deck, sub, tables) for sub in predicate.operands)
        return predicate.model_copy(update={"operands": operands})
    if predicate.kind == "parts":
        parts = predicate.ids
    elif predicate.kind == "sets" and predicate.set_type == "part":
        parts = resolve(deck, Selector(entity_type="part", predicate=predicate))
    else:
        return predicate
    used = np.concatenate([conn[np.isin(pids, parts)].ravel() for _, pids, conn in tables.values()])
    ids = np.unique(used[used > 0]).tolist()
    return IdSelection(ids=tuple(ids)) if ids else NoSelection()


def _binary_tables(arrays, node_ids, parts):
    """Preserve the G03 paired keyword workflow's two shared connectivity families."""
    certified, _, tables = binary_tables(arrays, node_ids, parts.size)
    if certified is None or not np.array_equal(certified, parts):
        raise ValueError("Paired Part registry differs from stored user IDs")
    return {family: tables[family] for family in FAMILIES}


def _element_key(kind, quantity, units, warnings):
    if kind == "beam":
        if quantity != "axial_force":
            raise ValueError("Beam identification supports the stored axial_force scalar only")
        try:
            parsed = Unit.parse(units)
        except ValueError:
            warnings.add("Beam force unit declared by caller; dimension unverified, no conversion")
        else:
            if parsed.dimensions != (1, 1, -2):
                raise ValueError("Beam axial_force requires a force unit")
        return lb.BEAM_AXIAL_FORCE
    return lb.FAMILIES[kind][5 if quantity == "effective_plastic_strain" else 4]


def _material(pid, definitions, warnings):
    row = definitions.get(pid, {})
    mid = _uid(row.get("mid"))
    if mid is None:
        warnings.add(
            "Material user IDs are unavailable for one or more identified Parts; no numeric fallback was used"
        )
    return mid, _uid(row.get("secid"))


def _describe(kind, selected, node_ids, xyz, tables, parts, definitions, warnings):
    lookup = geometry._index(node_ids)
    entities = []
    if kind in tables:
        indexes = lb._index(tables[kind][0], selected.tolist(), kind)
    for offset, uid in enumerate(selected):
        uid = int(uid)
        row = {"entity_id": uid, "entity_type": kind}
        if kind == "node":
            row["coordinates"] = xyz[lookup[np.asarray(uid)]].tolist()
            if parts is None:
                row.update(part_ids=None, material_ids=None)
            else:
                owners = set()
                for _, pids, conn in tables.values():
                    owners.update(int(p) for p in pids[(conn == uid).any(axis=1)])
                row["part_ids"] = sorted(owners)
                mids = [_material(p, definitions, warnings)[0] for p in sorted(owners)]
                row["material_ids"] = (
                    sorted({mid for mid in mids if mid is not None})
                    if all(m is not None for m in mids)
                    else None
                )
        elif kind in tables:
            _, pids, conn = tables[kind]
            index = indexes[offset]
            nodes = conn[index]
            if np.any(nodes <= 0) or np.any(nodes >= lookup.size) or np.any(lookup[nodes] < 0):
                raise ValueError("Element references a missing user node ID")
            pid = int(pids[index]) if pids is not None else None
            mid, sid = _material(pid, definitions, warnings)
            row.update(
                part_id=pid,
                material_id=mid,
                section_id=sid,
                node_ids=nodes.tolist(),
                node_coordinates=xyz[lookup[nodes]].tolist(),
            )
        else:
            mid, sid = _material(uid, definitions, warnings)
            used = []
            counts = {}
            for family, (_, pids, conn) in tables.items():
                chosen = conn[pids == uid]
                counts[family] = int(chosen.shape[0])
                used.extend(chosen.reshape(-1).tolist())
            used = np.unique(used).astype(np.int64)
            if used.size and (np.any(used <= 0) or np.any(used >= lookup.size) or np.any(lookup[used] < 0)):
                raise ValueError("Part references missing geometry nodes")
            bbox = (
                [xyz[lookup[used]].min(axis=0).tolist(), xyz[lookup[used]].max(axis=0).tolist()]
                if used.size
                else None
            )
            row.update(
                material_id=mid, section_id=sid, node_count=int(used.size), element_counts=counts, bounds=bbox
            )
        entities.append(row)
    return entities


def query_entities(service, path, selector, source_kind, state, quantity, units, stored_point=None,
                   keyword_model=None):
    chosen = selector if isinstance(selector, Selector) else Selector.model_validate(selector)
    kind = chosen.entity_type
    if stored_point is not None and (
        type(stored_point) is not int
        or not 1 <= stored_point <= 2_000_000_000
        or source_kind != "d3plot"
        or kind not in ("solid", "shell", "tshell")
        or quantity is None
    ):
        raise ValueError(
            "stored_point requires a positive 1-based integer and a solid, shell or tshell d3plot quantity"
        )
    families = lb.FAMILIES if source_kind == "d3plot" else FAMILIES
    if kind not in ("node", "part") and kind not in families:
        raise ValueError("Identify requires a node, supported element family or Part")
    if state is not None and (type(state) is not int or state < 1):
        raise ValueError("state must be a positive 1-based state number")
    if chosen.state is not None:
        if state is not None and state != chosen.state:
            raise ValueError("Selector deformed state and result state must agree")
        state = chosen.state
    if quantity is not None:
        if (
            not isinstance(quantity, str)
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", quantity)
            or state is None
        ):
            raise ValueError("A named result quantity requires an explicit state")
        units = unit_label(units)
    if source_kind not in ("keyword", "d3plot"):
        raise ValueError("Unknown entity-query source_kind")
    if source_kind == "keyword" and (state is not None or quantity is not None):
        raise ValueError("Keyword identity has reference geometry only; state results require d3plot")
    companion = None
    if keyword_model is not None:
        if source_kind != "d3plot" or not has_sets(chosen.predicate):
            raise ValueError("keyword_model applies only to d3plot selectors containing sets")
        companion = service.settings.input_path(keyword_model)
    source = service._result_source(path) if source_kind == "d3plot" else service.settings.input_path(path)
    directory, manifest = service.jobs.create(
        "query_entities",
        dict(
            path=str(source),
            selector=chosen.model_dump(mode="json"),
            source_kind=source_kind,
            state=state,
            quantity=quantity,
            units=units,
            stored_point=stored_point,
            **({"keyword_model": str(companion)} if companion is not None else {}),
        ),
    )
    data = {}
    paired, paired_files = None, []
    reader_scope = ExitStack()
    try:
        warnings = set()
        with service._guard():
            if source_kind == "keyword":
                service.settings.native_keyword_report(source)
                deck = KeywordDeck.load(source)
                if any(
                    r.block.name not in ("*INCLUDE", "*INCLUDE_PATH", "*INCLUDE_PATH_RELATIVE")
                    for r in deck.includes
                ):
                    raise ValueError(
                        "Transformed/opaque Include coordinates are not certified for entity identity"
                    )
                if not deck.summary()["keyword_blocks"]:
                    raise ValueError("Input has no readable keyword blocks")
                files = [f.path for f in deck.files.values()]
                before = {str(f.path): hashlib.sha256(f.original).hexdigest() for f in deck.files.values()}
                info = inspect_loaded_deck(deck)
                node_ids, xyz = geometry.nodes(deck)
                tables = {f: geometry.elements(deck, key, width) for f, (key, width) in FAMILIES.items()}
                shell_ids, shell_parts, shell_conn = tables["shell"]
                shell_conn, triangular_shells = geometry._shell_corners(shell_conn)
                tables["shell"] = shell_ids, shell_parts, shell_conn
                definitions = {int(row["pid"]): row for row in keyword_part_rows(deck, info)}
                _check_part_scope(chosen.predicate, definitions)
                omitted = {
                    name for name in info["summary"]["keywords"]
                    if name.startswith("*ELEMENT_") and not name.startswith(("*ELEMENT_SOLID", "*ELEMENT_SHELL"))
                }
                if kind in ("node", "part"):
                    for family in ("beam", "discrete"):
                        keyword = "*ELEMENT_" + family.upper()
                        if keyword not in omitted:
                            continue
                        try:
                            tables[family] = _endpoint_table(deck, info, definitions, node_ids, family)
                        except (ValueError, KeyError, Unsupported, OverflowError) as error:
                            if kind == "part" and family == "beam":
                                raise
                            warnings.add(f"{keyword} endpoints unverified: {error}")
                        else:
                            omitted.remove(keyword)
                parts = np.asarray(sorted(definitions), dtype=np.int64)
                selection = chosen
                if kind == "node" and ("beam" in tables or "discrete" in tables):
                    predicate = _part_node_filter(deck, chosen.predicate, tables)
                    selection = chosen.model_copy(update={"predicate": predicate})
                selected = resolve(deck, selection)
                warnings.update(deck.warnings)
                if omitted:
                    warnings.add("Ownership/bounds omit unsupported element connectivity")
                arrays = None
            else:
                files = service._result_family(str(source))
                identity = service._result_plan(str(source)).capture()
                before = {row["path"]: row["sha256"] for row in identity.records}
                reader = reader_scope.enter_context(reading_family(source, snapshot=identity))
                if chosen.validity != "all" and (kind not in lb.FAMILIES or state is None):
                    raise ValueError("Physical validity needs an element family and explicit state")
                if state is not None:
                    keys = ["node_displacement"] if chosen.configuration == "deformed" else []
                    if kind == "node" and quantity is not None:
                        field_key = (
                            "node_velocity" if quantity.startswith("velocity_") else "node_displacement"
                        )
                        if field_key not in keys:
                            keys.append(field_key)
                    if kind == "part" and quantity is not None:
                        field_key = f"part_{quantity}"
                        keys.append(field_key)
                    if kind in lb.FAMILIES:
                        keys.append(lb.FAMILIES[kind][1])
                        if quantity is not None:
                            field_key = _element_key(kind, quantity, units, warnings)
                            keys.append(field_key)
                    db, _ = selected_database(source, [state], keys)
                else:
                    db = reader.open(state_array_filter=["timesteps"], buffered_reading=True)
                arrays, node_ids, xyz, parts, part_scope, tables = result_geometry(db, chosen.configuration)
                effective = chosen
                if companion is not None:
                    service.settings.native_keyword_report(companion)
                    deck = KeywordDeck.load(companion)
                    for file in deck.files.values():
                        if file.path in files:
                            raise ValueError("Paired keyword files overlap the d3plot family")
                        paired_files.append(file.path)
                        before[str(file.path)] = hashlib.sha256(file.original).hexdigest()
                    effective, paired = bind_sets(chosen, deck, arrays, node_ids, parts, tables)
                    paired.update(path=str(companion), files=len(paired_files), sha256=before[str(companion)])
                    warnings.add("Paired keyword supplies sets only; material/section links remain unconfirmed")
                else:
                    warnings.update(missing_links(parts))
                selected = select_result(effective, node_ids, xyz, tables, parts)
                if chosen.validity != "all":
                    key = lb.FAMILIES[kind][1]
                    if key not in arrays:
                        raise ValueError("No stored deletion flags; validity cannot be inferred")
                    universe = tables[kind][0]
                    positions = lb._index(universe, selected.tolist(), kind).astype(np.intp)
                    flags = np.asarray(arrays[key])
                    if (
                        flags.shape != (1, universe.size)
                        or flags.dtype.kind not in "biuf"
                        or not np.isfinite(flags).all()
                    ):
                        raise ValueError(
                            "Stored deletion flags are invalid or cannot be aligned with geometry IDs"
                        )
                    alive = flags[0, positions] != 0
                    selected = selected[alive if chosen.validity == "alive" else ~alive]
                definitions = {}
            if selected.size > 1000:
                raise ValueError("Identify is limited to 1000 selected entities; narrow the Selector")
            lb._index(node_ids, [], "Node")
            universe = node_ids if kind == "node" else parts if kind == "part" else tables[kind][0]
            lb._index(universe, selected.tolist(), kind)
            if xyz.shape != (node_ids.size, 3) or not np.isfinite(xyz).all():
                raise ValueError("Node coordinates must be finite and aligned with stored user IDs")
            rows = _describe(kind, selected, node_ids, xyz, tables, parts, definitions, warnings)
            if source_kind == "keyword" and kind == "shell":
                triangular_ids = set(shell_ids[triangular_shells].tolist())
                for row in rows:
                    if row["entity_id"] in triangular_ids:
                        row["connectivity_representation"] = {
                            "topology": "tri3",
                            "stored_slots": 4,
                            "padding": "repeat_third_node",
                            "normalized": True,
                            "raw_keyword_connectivity": False,
                        }
            if quantity is not None:
                if not selected.size:
                    raise ValueError("The selection contains no entities for the requested result")
                shape = np.shape(arrays.get(field_key))
                if shape[:2] != (1, universe.size):
                    raise ValueError(
                        "Result field axis cannot be matched to all geometry IDs; rigid/omitted rows need an explicit adapter"
                    )
                if kind == "node" and shape[2:] != (3,):
                    raise ValueError("Result node vectors require three stored components")
                if kind == "part" and len(shape) != 2:
                    raise ValueError("Part identification requires one scalar per Part and state")
                records = lb._history_from_arrays(
                    arrays, kind, quantity, selected.tolist(), stored_point=stored_point
                )
                values = {int(r["entity"]): r for r in records}
                backend = lb.backend()
                for row in rows:
                    result = values[row["entity_id"]]
                    value = float(result["values"][0])
                    if not np.isfinite(value):
                        raise ValueError("Identified result is undefined/nonfinite")
                    row["result"] = {
                        "quantity": quantity,
                        "value": value,
                        "state": state,
                        "time": float(result["time"][0]),
                        "units": units,
                        "backend": backend,
                        "sampling": result.get("note", "as stored"),
                    }
                    if kind in lb.FAMILIES:
                        flags = result["alive"]
                        row["result"].update(
                            alive=None if flags is None else bool(flags[0]),
                            deletion_status=result["deletion_status"],
                            stored_sampling=result["sampling"],
                        )
            if source_kind == "d3plot":
                reader_scope.close()
                after = {**before, **{str(p): _sha(p) for p in paired_files}}
            else:
                after = {str(p): _sha(p) for p in files}
            if before != after:
                raise ValueError("Entity source files changed during identification")
        manifest["inputs"] = [{"path": p, "sha256": sha} for p, sha in before.items()]
        data = {
            "entities": rows,
            "count": len(rows),
            "entity_type": kind,
            "source_kind": source_kind,
            "configuration": chosen.configuration,
            "validity": chosen.validity,
            "state": state,
            "result_units": units,
            "coordinate_units": "as stored; model length unit not inferred",
            "selection_order": "sorted user IDs",
            "read_only": True,
            "material_scope": "keyword Part links"
            if source_kind == "keyword"
            else "unknown keyword user IDs",
        }
        if source_kind == "d3plot":
            data.update(
                part_id_scope=part_scope,
                stored_point=stored_point,
                predicate=chosen.predicate.model_dump(mode="json"),
                state_time=float(lb._times(arrays)[0]) if state is not None else None,
                position_rule={
                    "node": "stored node coordinates",
                    "part": "connectivity bounds",
                    "beam": "N1/N2 midpoint",
                    "shell": "corner mean, repeated N4=N3 counted once",
                }.get(kind, "stored corner slot mean"),
            )
            if "beam" in tables:
                data["beam_scope"] = "D3plot N1/N2 endpoints only; orientation and auxiliary slots excluded"
            if paired is not None:
                data["paired_keyword"] = paired
        if source_kind == "keyword" and "beam" in tables:
            data["beam_scope"] = BEAM_SCOPE
        if source_kind == "keyword" and "discrete" in tables:
            data["discrete_scope"] = DISCRETE_SCOPE
        if source_kind == "keyword" and omitted:
            data["omitted_element_keywords"] = sorted(omitted)
        checks = [
            CheckResult(name="input_bytes_unchanged", status="passed"),
            CheckResult(name="requested_properties", status="missing" if warnings else "passed"),
        ]
        if paired is not None:
            checks.append(CheckResult(name="paired_reference_mesh", status="passed"))
        result = JobResult(
            operation="query_entities",
            status="partial" if warnings else "succeeded",
            job_id=manifest["job_id"],
            backend="keyword-engine" if source_kind == "keyword" else lb.backend(),
            data=data,
            checks=tuple(checks),
            warnings=tuple(sorted(warnings)),
            scope="Disk entities; no GUI visibility or source mutation",
        )
    except Exception as error:
        with service._guard():
            reader_scope.__exit__(*sys.exc_info())
        result = JobResult(
            operation="query_entities",
            status="failed",
            job_id=manifest["job_id"],
            backend="keyword-engine" if source_kind == "keyword" else lb.backend(),
            data={},
            error={"type": type(error).__name__, "message": str(error).strip() or type(error).__name__},
        )
    finally:
        with service._guard():
            reader_scope.__exit__(*sys.exc_info())
    payload = result.model_dump(mode="json")
    atomic_json(directory / "job.json", {**manifest, "status": result.status, "result": payload})
    return payload
