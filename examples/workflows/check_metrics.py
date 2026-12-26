"""Compare exported Q04 fields with an independent spectral calculation on native Q03 stresses."""

import argparse
import json
import math
from pathlib import Path

import numpy as np

from examples.workflows import tensor_sampling
from examples.workflows.solid_fringe import artifact_paths, digest, require
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results.export import read_field
from ls_prepost_mcp.domain.results.family import plan_family
from ls_prepost_mcp.service import Service

QUANTITIES = ("principal_1", "principal_2", "principal_3", "von_mises", "triaxiality",
              "lode_parameter", "lode_angle_rad", "lode_angle_parameter")


def spectrum(row):
    """Solve the symmetric cubic analytically and use principal differences on the deviatoric plane."""
    require(len(row) == 6 and all(math.isfinite(x) for x in row), "Expected six finite stresses")
    scale = max(map(abs, row)) or 1.0
    a, b, c, d, e, f = (float(x / scale) for x in row)
    mean = math.fsum((a, b, c)) / 3
    vm = math.hypot((a - b) / math.sqrt(2), (b - c) / math.sqrt(2), (c - a) / math.sqrt(2),
                    math.sqrt(3) * d, math.sqrt(3) * e, math.sqrt(3) * f)
    if vm == 0:
        p = [mean] * 3
    else:
        x, y, z = a - mean, b - mean, c - mean
        det = math.fsum((x*y*z, 2*d*e*f, -x*e*e, -y*f*f, -z*d*d))
        cos3 = max(-1., min(1., 13.5 * det / vm**3))
        phase = math.acos(cos3) / 3
        p = sorted((mean + 2*vm/3 * math.cos(phase + i * 2*math.pi/3) for i in range(3)), reverse=True)
    s1, s2, s3 = p
    triax = lode = theta = angle = None
    if vm > 1e-12:
        hi, lo = s1 - s2, s2 - s3
        triax = mean / vm
        lode = (lo - hi) / (hi + lo)
        theta = math.atan2(math.sqrt(3) * lo, 2*hi + lo)
        angle = 1 - 6 * theta / math.pi
    return dict(zip(QUANTITIES, [s1*scale, s2*scale, s3*scale, vm*scale, triax, lode, theta, angle], strict=True))


def compare(values, expected, data, quantity, state):
    """Check every active user ID, finite population and both reported extreme locations."""
    require(values.keys() == expected.keys(), "Wrong population")
    errors, finite = [], {}
    for uid, actual in values.items():
        target = expected[uid][quantity]
        if target is None:
            require(math.isnan(actual), "Hydrostatic limit must be undefined")
        else:
            require(math.isfinite(actual) and math.isclose(actual, target, abs_tol=2e-7, rel_tol=2e-5),
                    f"{quantity} disagreement on active ID {uid}")
            errors.append(abs(actual - target))
            finite[uid] = actual
    limits = data["extrema"]
    require(limits["count"] == data["finite_count"] == len(finite), "Incorrect finite count")
    for label, op in (("min", min), ("max", max)):
        item = limits[label]
        if not finite:
            require(item is None, "Unexpected finite extreme")
            continue
        require(item and item["state"] == state and item["id"] in finite
                and item["value"] == finite[item["id"]] == op(finite.values()), "Incorrect extreme or state")
        native_limit = op(expected[uid][quantity] for uid in finite)
        require(math.isclose(expected[item["id"]][quantity], native_limit, rel_tol=2e-5, abs_tol=2e-7),
                "Peak user ID disagrees with native-derived values")
    return {"max_abs_error": max(errors, default=None), "undefined": len(values)-len(finite), "extrema": limits}


def read_scalar(service, source, work, request, point, name, mask):
    parts = [request["part_id"]] if request["part_id"] is not None else None
    state, family = request["state"], request["family"]
    units = {"triaxiality": "1", "lode_parameter": "1", "lode_angle_rad": "rad",
             "lode_angle_parameter": "1"}.get(name, "as_stored")
    result = JobResult.model_validate(service.extract_field(
        str(source), family, name, state=state, part_ids=parts, stored_point=point, units=units,
        mask=mask, output_format="both"))
    stem = f"{family}_{name}_state_{state}"
    files = artifact_paths(result, work, {stem+"."+ext: ext for ext in ("csv", "npz")})
    data, entered = result.data, request["entities"]
    mode = data["mask_policy"]
    expected = {"alive": request["active"], "deleted": request["excluded"], "all": entered}[mask]
    require(result.operation == "extract_field" and data["quantity"] == name and data["family"] == family
            and data["state"] == state and data["time"] == request["time"] and data["units"] == units
            and data["sampling"]["kind"] == "stored_point" and data["sampling"]["index"] == point
            and data["sampling"]["count"] == request["stored_points"] and data["part_ids"] == parts
            and data["formula"] and data["formula"] == data["conventions"][name]
            and mode["mode"] == data["mask"] == mask and mode["deletion_status"] == "stored"
            and mode["elements"] == data["element_count"] == entered
            and mode["rows"] == data["row_count"] == expected and mode["excluded"] == entered - expected,
            "Scalar metadata does not identify the requested field and population")
    rows = None
    for path in files.values():
        record = read_field(path)
        meta = record["meta"]
        keys = ("state", "time", "units", "family", "quantity", "part_ids", "sampling",
                "mask_policy", "mask", "extrema", "formula", "conventions", "backend")
        ids = record["ids"].tolist()
        values = record["values"]
        original = np.asarray(data["values"], dtype=float)
        # Scalar CSV uses nine significant digits. NPZ carries the full binary values.
        exported = np.array([float(format(x, ".9g")) for x in original]) if path.suffix == ".csv" else original
        require(all(meta.get(k) == data[k] for k in keys) and meta["coordinate_system"] == "as stored"
                and ids == data["ids"] and len(set(ids)) == len(ids) == meta["rows"] == expected
                and all(type(k) is int and k > 0 for k in ids) and not np.isinf(values).any()
                and np.array_equal(values, exported, equal_nan=True),
                "Scalar artifact and result disagree")
        current = dict(zip(ids, zip(record["alive"].tolist(), original.tolist(), strict=True), strict=True))
        if rows is not None:
            check_rows(rows, current)
        rows = current
    proof = dict(quantity=name, units=units, formula=data["formula"], mask=mask,
                 hashes={k: digest(v) for k, v in files.items()}, job_id=result.job_id)
    return data, rows, proof


def check_rows(first, other):
    require(first.keys() == other.keys(), "User ID mismatch")
    for uid, (alive, value) in first.items():
        flag, number = other[uid]
        require(flag is alive and (value == number or math.isnan(value) and math.isnan(number)),
                f"Flag or scalar mismatch on ID {uid}")


def check_masks(active, deleted, complete):
    require(not active.keys() & deleted.keys() and all(v[0] is True for v in active.values())
            and all(v[0] is False for v in deleted.values()), "Invalid mask partition")
    check_rows(active | deleted, complete)


def run(source, output, *, family, state, selector, native_executable, part_id=None):
    plan = plan_family(source, guard=root_guard((source.absolute().parent,)))
    snapshot = plan.capture()
    require(isinstance(selector, str) and bool(selector) and native_executable is not None,
            "Specify a native executable and selector")
    job = tensor_sampling.run(source, output, family=family, state=state, part_id=part_id,
                              selectors=[selector], native_executable=native_executable)
    snapshot.verify()
    require(job["status"] == "matched" and set(job["mapping"]) == {selector},
            "Native selector has no unique match")
    point = job["mapping"][selector]
    native, = job["native"]
    ids = job["selected_user_ids"]
    require(len(ids) == job["active"] and len(set(ids)) == len(ids), "Partial tensor population")
    work = output.resolve(strict=True) / "work"
    raw = work / "jobs" / native["job_id"] / "native.csv"
    require(raw.resolve(strict=True) == raw and digest(raw) == native["sha256"]["native.csv"],
            "Changed native stress CSV")
    stresses = tensor_sampling.compare_csv(raw, ids, state, job["time"])
    expected = {uid: spectrum(row) for uid, row in zip(ids, stresses, strict=True)}
    service = Service(Settings(work, None, allowed_roots=(source.resolve().parent, work.parent)))
    proofs = []
    for name in QUANTITIES:
        data, active, evidence = read_scalar(service, source, work, job, point, name, "alive")
        require(all(live is True for live, _ in active.values()), "Deleted ID in active field")
        check = compare({uid: v for uid, (_, v) in active.items()}, expected, data, name, state)
        proofs.append(dict(**evidence, **check))
        if name == "triaxiality":
            _, deleted, removed = read_scalar(service, source, work, job, point, name, "deleted")
            _, complete, unmasked = read_scalar(service, source, work, job, point, name, "all")
            check_masks(active, deleted, complete)
            proofs.extend((removed, unmasked))
    snapshot.verify()
    report = {k: job[k] for k in ("family", "part_id", "state", "time", "sources", "active", "excluded")}
    report.update(status="verified", selector=selector, point=point, native_job=native["job_id"],
                  native_sha256=digest(raw), tensor_report_sha256=digest(work.parent / "comparison.json"),
                  version=native["version"], checks=proofs, rtol=2e-5, atol=2e-7,
                  scope="Only live stress-derived scalars. Triaxiality masks partition the reader output.")
    with (work.parent / "metrics.json").open("x", encoding="utf8", newline="\n") as stream:
        json.dump(report, stream, allow_nan=False, indent=2)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--family", choices=["solid", "shell"], required=True)
    parser.add_argument("--state", type=int, required=True)
    parser.add_argument("--selector", required=True)
    parser.add_argument("--part-id", type=int)
    parser.add_argument("--native-executable", type=Path, required=True)
    result = run(**vars(parser.parse_args()))
    print(result["status"], result["active"], result["selector"], result["point"])
