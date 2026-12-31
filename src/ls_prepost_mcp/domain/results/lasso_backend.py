"""Result reading with LASSO (lasso-python, the optional ``results`` extra): Q01 overview, Q05
histories, Q06 binout curves and element fields for Q03/Q04.

Decision D2 lets numbers come from LASSO; the cross-check against LS-PrePost belongs to the
native track. Values are returned in the model's own units (nothing is converted). d3plot stores
current nodal coordinates, so displacements are current minus initial coordinates. Element
Solid integration points use a reported point mean by default. Multiple shell/tshell
stored points require an explicit index; they are never silently treated as a thickness average.
"""
from __future__ import annotations

from importlib import metadata
from pathlib import Path

import numpy as np

from . import invariants as inv
from .physical import active_materials, reject_adaptive_family
from .time_validation import validate_d3plot_times

ASCII = ("glstat", "matsum", "rcforc", "secforc", "nodout", "elout", "sleout", "nodfor", "spcforc", "rbdout",
         "ncforc", "deforc", "jntforc", "bndout", "rwforc", "abstat", "swforc", "gceout")
FAMILIES = {  # family -> (ids, alive, part indexes, history variables, stress, plastic strain)
    "solid": ("element_solid_ids", "element_solid_is_alive", "element_solid_part_indexes",
              "element_solid_history_variables", "element_solid_stress", "element_solid_effective_plastic_strain"),
    "shell": ("element_shell_ids", "element_shell_is_alive", "element_shell_part_indexes",
              "element_shell_history_vars", "element_shell_stress", "element_shell_effective_plastic_strain"),
    "tshell": ("element_tshell_ids", "element_tshell_is_alive", "element_tshell_part_indexes",
               "element_tshell_history_variables", "element_tshell_stress",
               "element_tshell_effective_plastic_strain"),
    "beam": ("element_beam_ids", "element_beam_is_alive", "element_beam_part_indexes",
             "element_beam_history_vars", None, None),
}
STRESS = ("sxx", "syy", "szz", "sxy", "syz", "szx")
BEAM_AXIAL_FORCE = "element_beam_axial_force"


class ResultsError(ValueError):
    """A result request that cannot be answered from the files."""


class MissingComponentError(ResultsError):
    """A known database does not store a requested component, rather than a read failure."""


def _lasso():
    try:
        from lasso.dyna import ArrayType, Binout, D3plot
    except ImportError as error:
        raise ResultsError("Reading results needs lasso-python (install the 'results' extra)") from error
    return ArrayType, Binout, D3plot


def backend() -> str:
    try:
        return "lasso-python " + metadata.version("lasso-python")
    except metadata.PackageNotFoundError:
        return "lasso-python (not installed)"


def _arrays(path: str | Path, state_arrays: list | None = None) -> dict:
    _, _, D3plot = _lasso()
    from .family import open_d3plot

    plot = open_d3plot(path, constructor=D3plot, **({} if state_arrays is None else dict(state_array_filter=state_arrays)))
    return _reader_arrays(plot)


def _reader_arrays(plot) -> dict:
    """One decoder shared by admitted metadata and strong result reads."""
    arrays = {str(getattr(key, "value", key)): value for key, value in plot.arrays.items()}
    try:
        validate_d3plot_times(arrays.get("timesteps", arrays.get("global_timesteps", [])))
    except ValueError as error:
        raise ResultsError(str(error)) from error
    return arrays


def _texts(values: object) -> list[str]:
    out = []
    for value in np.asarray(values).reshape(-1):
        text = value.decode("latin-1") if isinstance(value, bytes) else str(value)
        out.append(text.strip())
    return out


def _part_identity(arrays: dict) -> tuple[np.ndarray, str, list[str]]:
    """Only part_ids certifies user PIDs; title ordinals are display-only unknown IDs."""
    if "part_ids" in arrays and np.asarray(arrays["part_ids"]).size:
        values = np.asarray(arrays["part_ids"])
        _index(values, [], "Part")
        return values, "stored_user_ids", []
    if "part_titles_ids" in arrays and np.asarray(arrays["part_titles_ids"]).size:
        values = np.asarray(arrays["part_titles_ids"])
        warning = "Part user IDs are unconfirmed: part_ids is absent; part_titles_ids may be internal ordinals"
        try:
            _index(values, [], "Title")
        except ResultsError:
            return np.empty(0, dtype=int), "unconfirmed_title_ids", [warning, "Malformed title IDs were not exposed as user PIDs"]
        return values, "unconfirmed_title_ids", [warning]
    return np.empty(0, dtype=int), "unavailable", []


def _part_title_association(arrays: dict) -> tuple[dict[int, str], list[str], str]:
    titles = _texts(arrays["part_titles"]) if "part_titles" in arrays else []
    if not titles:
        return {}, [], "absent"
    if "part_titles_ids" not in arrays:
        return {}, ["Part titles have no title IDs; association is unconfirmed"], "unconfirmed"
    ids = np.asarray(arrays["part_titles_ids"])
    try:
        _index(ids, [], "Title")
    except ResultsError as error:
        return {}, ["Part titles left null: " + str(error)], "unconfirmed"
    parts, scope, _ = _part_identity(arrays)
    if scope != "stored_user_ids":
        return {}, ["Part titles left null because user Part IDs are unconfirmed"], "unconfirmed"
    if ids.size != len(titles) or ids.size != parts.size:
        return {}, ["Part title ID/count mismatch; titles left null"], "unconfirmed"
    ordinal_ids = set(range(1, parts.size + 1))
    part_ids, title_ids = set(map(int, parts)), set(map(int, ids))
    nonidentity_ordinal_parts = part_ids == ordinal_ids and parts.tolist() != list(range(1, parts.size + 1))
    if title_ids == part_ids and not nonidentity_ordinal_parts:
        return dict(zip(map(int, ids), titles)), [], "stored_user_ids"
    # A permuted user registry and a permuted title table can share the same set
    # of numbers. Only the sequential ordinal table has a confirmed interpretation here.
    if title_ids == ordinal_ids and (not nonidentity_ordinal_parts or ids.tolist() == list(range(1, parts.size + 1))):
        return {int(parts[int(k) - 1]): title for k, title in zip(ids, titles)}, [], "internal_ordinal"
    return {}, ["Part title ID space is ambiguous; titles left null"], "unconfirmed"


def _part_titles(arrays: dict) -> tuple[dict[int, str], list[str]]:
    mapping, warnings, _ = _part_title_association(arrays)
    return mapping, warnings


def _alive(codes, states, elements, *, state=slice(None), columns=slice(None)):
    """Check both stored axes before slicing, then validate only the requested codes."""
    try:
        flags = np.asarray(codes)
    except (TypeError, ValueError) as error:
        raise ResultsError("Deletion/alive array has invalid axes") from error
    if flags.shape != (states, elements):
        raise ResultsError("Deletion/alive array does not match its state and element axes")
    try:
        return active_materials(flags[state, columns])
    except ValueError as error:
        raise ResultsError(str(error)) from error


def overview(path: str | Path) -> dict:
    """Q01: states, times, variables, parts, element counts with deletions, sibling files
    (binout shards with the shards holding each database / branch)."""
    from . import mpp_shards

    arrays = _arrays(path)
    times = np.asarray(arrays.get("timesteps", arrays.get("global_timesteps", [])), dtype=float)
    elements = {}
    for family, (ids, alive, _, history, _, _) in FAMILIES.items():
        if ids not in arrays:
            continue
        count = int(np.asarray(arrays[ids]).size)
        if not count:
            continue
        entry = {"count": count, "history_variables": int(np.asarray(arrays[history]).shape[-1])
                 if history in arrays else 0}
        if alive in arrays and times.size:
            final = _alive(arrays[alive], times.size, count, state=-1)
            entry["deleted_at_last_state"] = int(count - np.count_nonzero(final))
        elements[family] = entry
    raw_parts, part_scope, identity_warnings = _part_identity(arrays)
    parts = [int(p) for p in raw_parts]
    titles, title_warnings, title_source = _part_title_association(arrays)
    warnings = list(dict.fromkeys([*identity_warnings, *title_warnings]))
    folder = Path(path).parent
    binout = {"shards": [], "entries": {}, "split": {}}
    if any(mpp_shards.SHARD.match(p.name) and p.is_file() for p in folder.iterdir()):
        binout = mpp_shards.catalog(folder)
    return {"backend": backend(), "states": int(times.size),
            "time_range": [float(times[0]), float(times[-1])] if times.size else None,
            "times": times.tolist(), "variables": sorted(arrays),
            "elements": elements, "parts": [{"id": p, "title": titles.get(p)} for p in parts],
            "warnings": warnings, "part_id_scope": part_scope, "part_title_mapping": title_source,
            "binout_files": binout["shards"], "binout_databases": sorted({k.split("/")[0] for k in binout["entries"]}),
            "binout_entries": binout["entries"], "binout_split": binout["split"],
            "ascii_files": sorted(p.name for p in folder.iterdir() if p.name in ASCII and p.is_file())}


def header(path: str | Path) -> dict:
    """d3plot control words beside the readable arrays (Q01): extra values per integration point
    (NEIPH solids, NEIPS shells/thick shells, NEIPB beams) and which tensors / deletion data are
    stored. LASSO moves stored strain tensors out of the history arrays, so a family can declare
    extra values while exposing no history-variable array."""
    try:
        from lasso.dyna.d3plot_header import D3plotHeader
    except ImportError as error:
        raise ResultsError("Reading results needs lasso-python (install the 'results' extra)") from error
    path = Path(path)
    if not path.exists():
        raise ResultsError(f"{path} does not exist")
    h = D3plotHeader().load_file(str(path))
    return {"neiph_solid": int(h.n_solid_history_vars), "neips_shell_tshell": int(h.n_shell_tshell_history_vars),
            "neipb_beam": int(h.n_beam_history_vars), "strain_tensor_stored": bool(h.has_element_strain),
            "plastic_strain_tensor_stored": bool(h.has_solid_shell_plastic_strain_tensor),
            "thermal_strain_tensor_stored": bool(h.has_solid_shell_thermal_strain_tensor),
            "deletion_data_stored": bool(h.has_element_deletion_data)}


def _part_ids(arrays: dict) -> np.ndarray:
    """Certified user Part IDs. Title-only IDs cannot drive filters or histories."""
    values, scope, _ = _part_identity(arrays)
    if scope == "unconfirmed_title_ids":
        raise ResultsError("Part user IDs are unconfirmed; title IDs cannot drive Part filtering/history")
    return values


def _times(arrays: dict) -> np.ndarray:
    return np.asarray(arrays.get("timesteps", arrays.get("global_timesteps")), dtype=float)


def _index(ids: np.ndarray, wanted: list[int], kind: str) -> np.ndarray:
    stored=np.asarray(ids)
    if stored.ndim!=1 or stored.dtype.kind not in "iu" or np.any(stored<=0) or len(set(map(int,stored)))!=stored.size:
        raise ResultsError(f"{kind} result IDs must be unique positive stored integers")
    position = {int(v): i for i, v in enumerate(stored)}
    missing = [w for w in wanted if int(w) not in position]
    if missing:
        raise ResultsError(f"{kind} IDs not in the result: {missing[:10]}")
    return np.asarray([position[int(w)] for w in wanted])


def _stored_point_values(values: np.ndarray, family: str, point: int | None, point_dimensions: int):
    if values.ndim not in (point_dimensions, point_dimensions - 1):
        raise ResultsError(f"Unsupported {family} stored-point array shape")
    count = values.shape[2] if values.ndim == point_dimensions else 1
    if count < 1:
        raise ResultsError("Stored-point array has no points")
    if point is not None and (type(point) is not int or not 1 <= point <= count):
        raise ResultsError(f"stored_point must be a 1-based index within 1..{count}")
    if point is None and count > 1 and family in {"shell", "tshell"}:
        raise ResultsError(f"{family} has {count} stored points; specify stored_point explicitly; "
                           "an arithmetic point mean is not a shell layer or thickness integral")
    if values.ndim == point_dimensions:
        if point is not None:
            return values[:, :, point - 1], f"stored point {point} (1-based); no averaging"
        return values.mean(axis=2), f"mean of {count} stored points"
    return values, "stored point 1 (1-based); no averaging" if point is not None else "stored value"


def _element_values(arrays: dict, family: str, quantity: str, stored_point: int | None = None) -> tuple[np.ndarray, str]:
    """(states, elements) scalar/tensor values; shell points are always explicit when multiple."""
    _, _, _, _, stress_key, eps_key = FAMILIES[family]
    if quantity == "effective_plastic_strain":
        if eps_key not in arrays:
            raise ResultsError(f"No effective plastic strain for {family} elements in this d3plot")
        values = np.asarray(arrays[eps_key], dtype=float)
        return _stored_point_values(values, family, stored_point, 3)
    if stress_key not in arrays:
        raise ResultsError(f"No stresses for {family} elements in this d3plot")
    stress = np.asarray(arrays[stress_key], dtype=float)
    stress, note = _stored_point_values(stress, family, stored_point, 4)
    if quantity == "stress":
        return stress, note
    if quantity in STRESS:
        return stress[..., STRESS.index(quantity)], note
    if quantity in inv.QUANTITIES:
        flat = inv.invariants(stress.reshape(-1, 6))[quantity]
        return flat.reshape(stress.shape[:2]), note + "; " + inv.CONVENTIONS.get(quantity, quantity)
    raise ResultsError(f"Unknown element quantity {quantity!r}; use {list(STRESS)}, {list(inv.QUANTITIES)} "
                       "or effective_plastic_strain")


def history(path: str | Path, kind: str, quantity: str, ids: list[int] | None = None,
            stored_point: int | None = None) -> list[dict]:
    """Q05 stored histories; beam supports scalar axial_force, without layer or frame inference."""
    if stored_point is not None and (type(stored_point) is not int or stored_point < 1 or kind not in FAMILIES):
        raise ResultsError("stored_point must be a positive 1-based index for element histories")
    if kind == "beam" and quantity == "axial_force" and stored_point is not None:
        raise ResultsError("stored_point is not applicable to scalar beam axial_force")
    needed = ["timesteps"]
    if kind in {"part", "global"}:
        needed.append(f"{kind}_{quantity}")
    elif kind == "node":
        base, _, axis = quantity.partition("_")
        if base not in {"displacement", "velocity"} or axis not in {"x", "y", "z", "magnitude"}:
            raise ResultsError("Node quantities: displacement_/velocity_ + x, y, z or magnitude")
        needed.append("node_displacement" if base == "displacement" else "node_velocity")
    elif kind in FAMILIES:
        key = (BEAM_AXIAL_FORCE if kind == "beam" and quantity == "axial_force" else
               FAMILIES[kind][5 if quantity == "effective_plastic_strain" else 4])
        if key is None:
            raise ResultsError(f"No {quantity} history support for {kind} elements")
        needed += [key, FAMILIES[kind][1]]
    else:
        raise ResultsError("kind must be node, solid, shell, tshell, beam, part or global")
    arrays = _arrays(path, state_arrays=needed)
    return _history_from_arrays(arrays, kind, quantity, ids, stored_point)


def _history_from_arrays(arrays: dict, kind: str, quantity: str, ids: list[int] | None = None,
                         stored_point: int | None = None) -> list[dict]:
    """Shared quantity/ID math for an existing reader snapshot, including filtered states."""
    if stored_point is not None and (type(stored_point) is not int or stored_point < 1 or kind not in FAMILIES):
        raise ResultsError("stored_point must be a positive 1-based index for element histories")
    if kind == "beam" and quantity == "axial_force" and stored_point is not None:
        raise ResultsError("stored_point is not applicable to scalar beam axial_force")
    times = validate_d3plot_times(_times(arrays))
    beam_force = kind == "beam" and quantity == "axial_force"
    if beam_force and (not isinstance(ids, list) or not ids or any(type(v) is not int or v <= 0 for v in ids)
                       or len(set(ids)) != len(ids)):
        raise ResultsError("Beam histories need unique positive user IDs")
    if kind == "global":
        key = f"global_{quantity}"
        if key not in arrays:
            raise ResultsError(f"No global {quantity!r}; available: {sorted(k[7:] for k in arrays if k.startswith('global_'))}")
        values=np.asarray(arrays[key],dtype=float)
        if values.shape==(times.size,1):
            values=values[:,0]
        if values.shape!=times.shape:
            raise ResultsError("Global history needs one scalar value per state; no implicit vector-component selection")
        return [{"entity": None, "quantity": quantity, "time": times.tolist(), "values": values.tolist()}]
    if not ids:
        raise ResultsError(f"{kind} histories need entity IDs")
    if kind == "node":
        axis = {"x": 0, "y": 1, "z": 2}
        name, _, component = quantity.partition("_")
        if name not in ("displacement", "velocity") or component not in (*axis, "magnitude"):
            raise ResultsError("Node quantities: displacement_/velocity_ + x, y, z or magnitude")
        where = _index(arrays["node_ids"], ids, "Node")
        data = np.asarray(arrays["node_displacement" if name == "displacement" else "node_velocity"], dtype=float)
        if name == "displacement":  # d3plot holds current coordinates
            data = data - np.asarray(arrays["node_coordinates"], dtype=float)[None]
        picked = data[:, where, :]
        values = np.linalg.norm(picked, axis=2) if component == "magnitude" else picked[:, :, axis[component]]
        return [{"entity": int(i), "quantity": quantity, "time": times.tolist(), "values": values[:, n].tolist()}
                for n, i in enumerate(ids)]
    if kind == "part":
        key = f"part_{quantity}"
        if key not in arrays:
            raise ResultsError(f"No part {quantity!r}; available: {sorted(k[5:] for k in arrays if k.startswith('part_'))}")
        registry = _part_ids(arrays)
        where = _index(registry, ids, "Part")
        try:
            values = np.asarray(arrays[key])
        except (TypeError, ValueError) as error:
            raise ResultsError("Part history requires a numeric state-by-Part table") from error
        if values.shape != (times.size, registry.size) or values.dtype.kind not in "iuf":
            raise ResultsError("Part history requires one scalar per stored state and Part")
        selected = np.asarray(values[:, where], dtype=float)
        if not np.all(np.isfinite(selected)):
            raise ResultsError("Part history contains non-finite samples for the requested IDs")
        return [{"entity": int(i), "quantity": quantity, "time": times.tolist(), "values": selected[:, n].tolist()}
                for n, i in enumerate(ids)]
    if kind not in FAMILIES:
        raise ResultsError("kind must be node, solid, shell, tshell, beam, part or global")
    if beam_force:
        if BEAM_AXIAL_FORCE not in arrays:
            raise ResultsError("No stored axial_force for beam elements in this d3plot")
        if FAMILIES[kind][0] not in arrays:
            raise ResultsError("No stored beam user-ID registry in this d3plot")
        if np.asarray(arrays[FAMILIES[kind][0]]).ndim != 1:
            raise ResultsError("Beam history IDs must be a one-dimensional user-ID registry")
        try:
            values = np.asarray(arrays[BEAM_AXIAL_FORCE])
        except (TypeError, ValueError) as error:
            raise ResultsError("Stored beam axial_force must be numeric") from error
        note = "stored beam axial force; no averaging or coordinate transformation"
        sampling = dict(kind="stored_scalar", count=1, index=None, source_array=BEAM_AXIAL_FORCE,
                        coordinate_frame="as stored", native_layer_equivalence="not applicable")
    else:
        values, note = _element_values(arrays, kind, quantity, stored_point)
        sampling = _sampling(arrays, kind, quantity, stored_point)
    stored_ids = np.asarray(arrays[FAMILIES[kind][0]]).reshape(-1)
    if values.shape != (times.size, stored_ids.size):
        raise ResultsError("Scalar history state/element axes do not match the stored user-ID registry")
    where = _index(stored_ids, ids, kind.capitalize())
    if beam_force:
        try:
            selected_values = np.asarray(values[:, where], dtype=float)
        except (TypeError, ValueError) as error:
            raise ResultsError("Stored beam axial_force must be numeric") from error
        if not np.all(np.isfinite(selected_values)):
            raise ResultsError("Selected beam axial_force contains non-finite samples")
    alive_key = FAMILIES[kind][1]
    selected_alive = None
    if alive_key in arrays:
        selected_alive = _alive(arrays[alive_key], times.size, stored_ids.size, columns=where)
    records = []
    for n, (i, w) in enumerate(zip(ids, where)):
        alive = selected_alive[:, n] if selected_alive is not None else None
        deleted = np.flatnonzero(~alive) if alive is not None else []
        record = {"entity": int(i), "quantity": quantity, "time": times.tolist(),
                        "values": (selected_values[:, n] if beam_force else values[:, w]).tolist(), "note": note,
                        "sampling": dict(sampling),
                        "alive": alive.tolist() if alive is not None else None,
                        "deletion_status": "stored" if alive is not None else "unknown",
                        "deleted_from_state": int(deleted[0]) + 1 if len(deleted) else None,
                        "validity": "Raw values retained; per-sample alive flags are authoritative; "
                                    "deleted_from_state is the first observed deleted state, 1-based"}
        if beam_force:
            record.update(source_array=BEAM_AXIAL_FORCE, coordinate_frame="as stored", quantity_dimension="force",
                          stored_entity_count=int(stored_ids.size))
        records.append(record)
    return records


def state_times(path: str | Path) -> np.ndarray:
    """Times of all states, reading no other state arrays (to validate a requested state first)."""
    ArrayType, _, _ = _lasso()
    return _times(_arrays(path, state_arrays=[ArrayType.global_timesteps]))


def _admission_state_times(path: str | Path) -> np.ndarray:
    """Only native budget admission; the later result operation must capture strong SHA identity."""
    from .family import _state_admission

    ArrayType, _, D3plot = _lasso()
    with _state_admission(path) as reader:
        plot = reader.open(constructor=D3plot, state_array_filter=[ArrayType.global_timesteps])
        return _times(_reader_arrays(plot))


def _part_elements(arrays: dict, family: str, part_ids: list[int]) -> np.ndarray:
    """Boolean selection of the ``family`` elements belonging to the user part IDs ``part_ids``."""
    if not part_ids:
        raise ResultsError("part_ids must name at least one part")
    where = _index(_part_ids(arrays), part_ids, "Part")
    key = FAMILIES[family][2]
    if key not in arrays:
        raise ResultsError(f"No {family} part assignment in this d3plot")
    owner = np.asarray(arrays[key]).reshape(-1)
    empty = [int(p) for p, w in zip(part_ids, where) if not np.any(owner == w)]
    if empty:
        raise ResultsError(f"Parts {empty} have no {family} elements")
    return np.isin(owner, where)


def _sampling(arrays, family, quantity, stored_point):
    stored = np.asarray(arrays[FAMILIES[family][5 if quantity == "effective_plastic_strain" else 4]])
    dimensions = 3 if quantity == "effective_plastic_strain" else 4
    return {"kind": "stored_point" if stored_point else "mean_stored_points",
            "count": int(stored.shape[2]) if stored.ndim == dimensions else 1,
            "index": stored_point, "native_layer_equivalence": "not inferred"}


def field_mask(ids, alive, mask):
    """Select all rows without assigning a physical status if MDLOPT2 is unavailable."""
    if alive is None:
        if mask != "all":
            raise ResultsError(f"mask={mask} requires stored element deletion data")
        return np.ones(len(ids), dtype=bool)
    return inv.masked(alive, mask)


def field(path: str | Path, family: str, quantity: str, state: int = -1, mask: str = "alive",
          part_ids: list[int] | None = None, stored_point: int | None = None) -> dict:
    """Element values of one state with IDs, the alive mask and extrema (Q03/Q04).

    ``state`` is a 0-based index (negative counts from the end); an index outside the stored
    states is refused, never wrapped. ``part_ids`` requires a confirmed user Part-ID table;
    title ordinals never drive the element/Part association. If no deletion data is stored,
    only mask=all is valid and the result contains alive=None."""
    if stored_point is not None and (type(stored_point) is not int or stored_point < 1):
        raise ResultsError("stored_point must be a positive 1-based integer")
    reject_adaptive_family(path)
    arrays = _arrays(path)
    times = _times(arrays)
    if isinstance(state, bool) or not isinstance(state, (int, np.integer)) or not -times.size <= state < times.size:
        raise ResultsError(f"State index {state!r} is out of range for {times.size} states "
                           f"(0-based, negative from the end)")
    state_index = int(state) % times.size
    values, note = _element_values(arrays, family, quantity, stored_point)
    ids = np.asarray(arrays[FAMILIES[family][0]])
    if ids.ndim != 1 or values.shape[:2] != (times.size, ids.size):
        raise ResultsError("Field state/element axes do not match the stored user-ID registry")
    if ids.dtype.kind not in "iu" or np.any(ids <= 0) or np.unique(ids).size != ids.size:
        raise ResultsError(f"{family} field requires unique positive integer user IDs")
    row = np.asarray(values[state_index])
    alive_key = FAMILIES[family][1]
    deletion_data = alive_key in arrays
    if not deletion_data and mask != "all":
        raise ResultsError(f"This d3plot stores no element deletion data for {family} elements, so mask={mask} "
                           "cannot be applied (deletion status unknown); use mask=all")
    alive = _alive(arrays[alive_key], times.size, ids.size, state=state_index) if deletion_data else None
    parts = None
    if part_ids is not None:
        parts = [int(p) for p in part_ids]
        keep = _part_elements(arrays, family, parts)
        ids, row = ids[keep], row[keep]
        if alive is not None:
            alive = alive[keep]
    selection = field_mask(ids, alive, mask)
    extrema = ({component: inv.extrema(row[:, i], ids, selection) for i, component in enumerate(STRESS)}
               if quantity == "stress" else inv.extrema(row, ids, selection))
    result = {"backend": backend(), "family": family, "quantity": quantity, "state": state_index,
            "time": float(times[state_index]), "ids": ids, "values": row, "alive": alive,
            "mask": mask, "part_ids": parts, "extrema": extrema, "note": note,
            "deletion_data": deletion_data}
    result["sampling"] = _sampling(arrays, family, quantity, stored_point)
    if quantity == "stress":
        result["components"] = list(STRESS)
    return result


def binout_curves(path: str | Path, database: str, component: str, branch: str | None = None,
                  shard: str | None = None) -> dict:
    """Q06: one component of a binout database (or branch) by name, over all MPP shards beside
    ``path``; see :mod:`mpp_shards` for the merge rules (time plus one column per stored ID)."""
    from . import mpp_shards

    return mpp_shards.read(path, database, component, branch, shard)


__all__ = ["ASCII", "FAMILIES", "ResultsError", "backend", "binout_curves", "field", "header", "history",
           "overview", "state_times"]
