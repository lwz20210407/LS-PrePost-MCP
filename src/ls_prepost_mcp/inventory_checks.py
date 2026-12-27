"""Last-state native inventory matched to independent LASSO arrays by user ID."""

import math

import numpy as np

from .domain.results import lasso_backend as lb
from .fringe_validation import require
from .native_results import STRESS_KEYS
from .post_backend import selected_database
from .result_validity import reject_adaptive_family

PLASTIC = "effective_plastic_strain"


def _registry(values, count, name):
    require(type(count) is int and count >= 0 and type(values) is list and len(values) == count
            and all(type(v) is int and v > 0 for v in values) and len(set(values)) == count,
            f"Invalid or duplicate {name} user IDs")
    return set(values)


def parts(data, observed):
    rows = observed["parts"]
    require(type(rows) is list and type(observed["num_parts"]) is int
            and observed["num_parts"] == observed["num_validparts"]
            and all(type(r["title"]) is str for r in rows), "Unresolved native Part list")
    registered = _registry([r["id"] for r in rows], observed["num_validparts"], "native Part")
    reader = data["parts"]
    if data["part_id_scope"] != "stored_user_ids":
        require(all(p["title"] is None for p in reader), "Unconfirmed Part IDs cannot certify titles")
        return dict(confirmed=False, native_count=len(rows), reason="Reader user Part IDs unconfirmed")
    require(registered == _registry([r["id"] for r in reader], len(reader), "reader Part"),
            "Part user ID sets differ")
    if not registered or data["part_title_mapping"] not in ("stored_user_ids", "internal_ordinal"):
        require(all(p["title"] is None for p in reader), "Unconfirmed title mapping")
        return dict(confirmed=False, native_count=len(rows), reason="No confirmed Part titles")
    require({p["id"]: p["title"] for p in reader} == {p["id"]: p["title"].strip() for p in rows},
            "Part titles differ by user ID")
    return dict(confirmed=True, native_count=len(rows), mapping=data["part_title_mapping"])


def request(data):
    """Only ask for readable arrays. NEIPH/NEIPS may include stored strain tensors."""
    require(type(data["states"]) is int and 0 < data["states"] <= 100000 and len(data["parts"]) <= 10000,
            "Inventory requires 1..100000 states and at most 10000 Parts")
    families = {}
    elements = samples = 0
    for name, row in data["elements"].items():
        count, n = row["count"], row["history_variables"]
        _, flags, _, hsv, stress, plastic = lb.FAMILIES[name]
        require(type(count) is int and count > 0 and type(n) is int and 0 <= n <= 64,
                "Requires positive element counts and at most 64 readable history channels per family")
        require(flags in data["variables"] and type(row["deleted_at_last_state"]) is int,
                f"Inventory requires stored physical deletion flags for {name}")
        require(bool(n) == (hsv in data["variables"]), f"History declaration differs from {name} array availability")
        require(not n or name in ("solid", "shell"), "History checks support solid and shell only")
        fields = [f"historyvar {i+1}" for i in range(n)]
        if name in ("solid", "shell"):
            if stress in data["variables"]:
                fields.extend(STRESS_KEYS)
            if plastic in data["variables"]:
                fields.append(PLASTIC)
        selectors = (["MIDDLE", "LOWER", "UPPER"] if name == "shell" else ["1"]) if fields else []
        elements += count
        samples += count * len(fields) * len(selectors)
        families[name] = dict(count=count, fields=fields, selectors=selectors)
    require(0 < elements <= 200000 and samples <= 500000,
            "Inventory exceeds 200000 elements or 500000 native scalar values")
    return dict(families=families)


def _source(arrays, name, field):
    _, _, _, hsv, stress, plastic = lb.FAMILIES[name]
    if field in STRESS_KEYS:
        a = arrays[stress]
        require(a.ndim == 4 and a.shape[-1] == 6, "Expected six stored stress components")
        return a[:, :, :, STRESS_KEYS.index(field)]
    if field == PLASTIC:
        return arrays[plastic]
    return arrays[hsv][:, :, :, int(field.split()[1])-1]


def load(source, data, spec):
    reject_adaptive_family(source)
    fields = [f for name in spec["families"] for f in (lb.FAMILIES[name][1], *lb.FAMILIES[name][3:])
              if f and f in data["variables"]]
    db, mapping = selected_database(source, [data["states"]], fields)
    a = db.arrays
    require(mapping == {data["states"]: 0} and float(a["timesteps"][0]) == data["times"][-1]
            and db.header.has_element_deletion_data and not db.header.n_adapted_element_pairs,
            "Expected one final state with stored deletion data on a single mesh")
    require(set(spec["families"]) == {n for n, keys in lb.FAMILIES.items() if len(a.get(keys[0], []))},
            "Reader element families changed")
    seen = set()
    for name, item in spec["families"].items():
        ids, flags, _, hsv, _, _ = lb.FAMILIES[name]
        count = item["count"]
        registered = _registry(a[ids].tolist(), count, f"reader {name}")
        require(not seen.intersection(registered), "Model-wide active registry requires disjoint element IDs")
        seen.update(registered)
        codes = a[flags]
        require(codes.shape == (1, count) and codes.dtype.kind in "iuf" and np.isfinite(codes).all()
                and np.all(codes >= 0) and np.all(codes == np.floor(codes)), f"Invalid {name} deletion codes")
        live = codes[0] != 0
        require(data["elements"][name]["deleted_at_last_state"] == int((~live).sum())
                and (not item["fields"] or live.any()), f"No verifiable {name} live population")
        n = data["elements"][name]["history_variables"]
        require(not n or (a[hsv].ndim == 4 and a[hsv].shape[3] == n), f"Unexpected {name} history count")
        for field in item["fields"]:
            array = _source(a, name, field)
            require(array.ndim == 3 and array.shape[:2] == (1, count) and 1 <= array.shape[2] <= 99
                    and np.isfinite(array[0, live]).all(), f"Invalid stored {name} field: {field}")
    return a


def _fields(name, spec, native, arrays, order, live):
    require(set(native) == set(spec["selectors"]), f"Native {name} selectors differ")
    result = {}
    for selector, table in native.items():
        require(set(table) == set(spec["fields"]), f"Incomplete native {name} fields")
        checks = {}
        for key, raw in table.items():
            require(type(raw) is list and len(raw) == len(live)
                    and all(type(x) in (float, int) and math.isfinite(x) for x in raw),
                    f"Invalid native {name} {key} values")
            values = np.asarray(raw, dtype=float)[order][live]
            stored = _source(arrays, name, key)[0, live].astype(float)
            with np.errstate(over="ignore"):
                delta = np.abs(values[:, None] - stored)
            matches = np.flatnonzero(np.all(delta <= 1e-6*np.max(np.abs(values)) + 2e-5*np.abs(stored), axis=0))
            require(matches.size, f"No matching stored point for {name} {selector} {key}")
            checks[key] = dict(matches=(matches+1).tolist(), max_abs_error=delta[:, matches].max(axis=0).tolist())
        stress = [set(checks[k]["matches"]) for k in STRESS_KEYS if k in checks]
        common = sorted(set.intersection(*stress)) if stress else []
        require(not stress or common, f"No common stress point for {name} {selector}")
        result[selector] = dict(fields=checks, common_stress_points=common)
    return result


def compare(data, arrays, observed, request):
    families = request["families"]
    require(type(observed["num_nodes"]) is int and observed["num_nodes"] == len(arrays["node_ids"])
            and type(observed["num_elements"]) is int
            and observed["num_elements"] == sum(r["count"] for r in families.values())
            and set(observed["elements"]) == set(families), "Native model-wide counts or element families differ")
    active = _registry(observed["active"], observed["num_active"], "active element")
    result = dict(nodes=observed["num_nodes"], parts=parts(data, observed), elements={})
    seen = set()
    for name, item in families.items():
        ids, flags, *_ = lb.FAMILIES[name]
        row = observed["elements"][name]
        native = _registry(row["ids"], item["count"], f"native {name}")
        live = arrays[flags][0] != 0
        require(native == set(arrays[ids].tolist()) and not seen.intersection(native)
                and active.intersection(native) == set(arrays[ids][live].tolist()),
                f"Native {name} user ID registry or last-state active population differs")
        seen.update(native)
        positions = {uid: i for i, uid in enumerate(row["ids"])}
        order = [positions[int(uid)] for uid in arrays[ids]]
        fields = _fields(name, item, row["fields"], arrays, order, live)
        result["elements"][name] = dict(count=len(native), deleted=int((~live).sum()), active=int(live.sum()),
                                         history_variables=data["elements"][name]["history_variables"],
                                         selectors=fields, compared_values=int(live.sum())*len(item["fields"])*len(fields))
    require(active <= seen, "Native active IDs absent from the element registries")
    return result
