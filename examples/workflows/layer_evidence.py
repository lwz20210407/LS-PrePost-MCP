"""Constrain known Q02 layer/point pairs to independently measured Q03 tensor exports.

Unknown states and builds return None. A known disagreement raises before native work.
No lookup replaces the separate readback of the requested scalar field or image.
"""
import csv
import hashlib
import json
from pathlib import Path

from examples.workflows.solid_fringe import digest, require

PROOF = Path(__file__).resolve().parents[2] / "docs/decisions/evidence/q03-tensor-sampling/observations.json"
SHA256_LF = "bff6c3951bbee21b3d30a225e58309a0e0092900c49dd737f846a81719b915f3"
STRESS_FIELDS = {"stress_x", "stress_y", "stress_z", "stress_xy", "stress_yz", "stress_zx",
                 "pressure", "mean_stress", "von_mises"}


def family_sha256(records):
    names = sorted((Path(row["path"]).name, row["sha256"]) for row in records)
    require(names and len(set(name for name, _ in names)) == len(names), "Ambiguous result family")
    return hashlib.sha256("".join(f"{name}\t{sha}\n" for name, sha in names).encode()).hexdigest()


def index():
    raw = PROOF.read_bytes().replace(b"\r\n", b"\n")
    require(hashlib.sha256(raw).hexdigest() == SHA256_LF, "Q03 tensor evidence changed")
    data = json.loads(raw)
    result = {}
    for probe in data["probes"]:
        # A subset of the requested population cannot certify the full part.
        ids = probe["selected_user_ids"]
        if probe["family"] != "shell" or len(ids) != probe["active"]:
            continue
        family = family_sha256(data["datasets"][probe["results"]])
        version = data["profiles"][probe["profile"]]["file_version"]
        for job in probe["native"]:
            label = job["selector"]
            if label not in ("mid", "inner", "outer"):
                continue
            key = (family, version, probe["state"], probe["part_id"], label)
            require(key not in result, "Duplicate Q03 measurement scope")
            point = (probe["mapping"] or {}).get(label)
            if point is not None:
                require(probe["status"] == "matched" and job["matches"] == [point]
                        and job["mismatched_entities"][point - 1] == 0, "Unconfirmed layer match")
            result[key] = dict(family_sha256=family, file_version=version, state=probe["state"], time=probe["time"],
                               part_id=probe["part_id"], layer=label, stored_point=point, stored_points=probe["stored_points"],
                               selected_user_ids=ids, job_id=job["job_id"], tensor_probe=probe["probe"],
                               candidates=job["matches"])
    return result


def check_pair(records, file_version, state, time, part_id, quantity, layer, stored_point):
    if quantity not in STRESS_FIELDS:
        return None
    require(type(stored_point) is int and stored_point > 0 and type(state) is int and state > 0
            and layer in ("mid", "inner", "outer") and (part_id is None or type(part_id) is int and part_id > 0),
            "Invalid shell sampling request")
    known = index().get((family_sha256(records), file_version, state, part_id, layer))
    if known is None:
        return None
    require(known["time"] == time, "Wrong state time for archived Q03 measurement")
    require(known["stored_point"] is not None, f"Q03 tensor selection is ambiguous: {known['candidates']}")
    require(known["stored_point"] == stored_point,
            f"Q03 measured {layer} at stored point {known['stored_point']} for this selection")
    return known


def check_render(known, report, output):
    if known is None:
        return None
    keys = ("family_sha256", "file_version", "state", "time", "part_id", "layer", "stored_point", "stored_points")
    require(report["family"] == "shell" and report["quantity"] in STRESS_FIELDS
            and all(report[k] == known[k] for k in keys)
            and report["native_selector"] == known["layer"].upper() and report["mask"] == "stored_alive",
            "Rendered field differs from Q03 measurement scope")
    folder = output.resolve() / "work/jobs" / report["jobs"]["render"]
    path = folder / "native.csv"
    require(folder.parent == output.resolve() / "work/jobs" and path.resolve(strict=True) == path
            and digest(path) == report["sha256"]["native.csv"], "Rendered CSV changed")
    with path.open(encoding="utf8", newline="") as f:
        rows = list(csv.DictReader(f))
    require(len(rows) == report["native_rows"] == report["alive"]
            and sorted(int(r["entity_id"]) for r in rows) == sorted(known["selected_user_ids"])
            and all(int(r["state"]) == known["state"] and float(r["time"]) == known["time"]
                    and (known["part_id"] is None or int(r["part_id"]) == known["part_id"]) for r in rows),
            "Rendered CSV does not cover the same Q03 user IDs, state and part")
    return dict(tensor_probe=known["tensor_probe"], tensor_job_id=known["job_id"],
                evidence_sha256_lf=SHA256_LF, matched_point=known["stored_point"], active=len(rows))
