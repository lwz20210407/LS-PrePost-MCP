"""Offline diagnosis of one HAT mid-layer counterexample. No native process or solver."""

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

import numpy as np

EVIDENCE = Path(__file__).resolve().parents[2] / "docs/decisions/evidence/q03-tensor-sampling"
FIELDS = ["sxx", "syy", "szz", "sxy", "syz", "szx"]
NATIVE = ["stress_x", "stress_y", "stress_z", "stress_xy", "stress_yz", "stress_zx"]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_hash(path, expected):
    require(hashlib.sha256(path.read_bytes()).hexdigest() == expected, f"Changed source {path.name}")


def samples(directory=EVIDENCE):
    report = json.loads((directory / "observations.json").read_bytes())
    probe, = (p for p in report["probes"] if p["probe"] == "h20-413")
    evidence, = probe["native"]
    ids = probe["selected_user_ids"]
    require(probe["status"] == "rejected" and probe["mapping"] is None and evidence["selector"] == "mid"
            and probe["state"] == 3 and probe["part_id"] == 1 and len(set(ids)) == len(ids) == 8
            and probe["stored_points"] == 20, "Unexpected HAT probe")
    # Restore the original Windows CSV line endings before checking the two native hashes.
    raw = (directory / "hat-native-mid.csv").read_bytes().replace(b"\r\n", b"\n")
    digest = hashlib.sha256(raw.replace(b"\n", b"\r\n")).hexdigest()
    require(digest == evidence["sha256"]["results.csv"] == evidence["sha256"]["native.csv"],
            "Native sample differs from the archived export")
    rows = csv.reader(raw.decode("ascii").splitlines())
    require(next(rows) == ["state", "time", "entity_id", *NATIVE], "Wrong native columns")
    native = {}
    for frame, time, key, *values in rows:
        uid = int(key)
        require(int(frame) == probe["state"] and float(time) == probe["time"] and len(values) == 6
                and uid in ids and uid not in native, "Native state, ID or row width mismatch")
        native[uid] = [float(v) for v in values]
    require(len(native) == len(ids), "Incomplete native sample")
    stored = {}
    with (directory / "hat-slots.csv").open(encoding="ascii", newline="") as stream:
        rows = csv.reader(stream)
        require(next(rows) == ["entity_id", "stored_point", *FIELDS], "Wrong stored columns")
        for key, slot, *values in rows:
            uid, point = int(key), int(slot)
            require(uid in ids and 1 <= point <= 20 and (uid, point) not in stored and len(values) == 6,
                    "Invalid or duplicate HAT user ID and point")
            stored[uid, point] = [float(v) for v in values]
    require(len(stored) == 20 * len(ids), "Incomplete stored sample")
    points = np.array([[stored[uid, p] for p in range(1, 21)] for uid in ids])
    return report["datasets"]["hat"], probe, points, np.array([native[uid] for uid in ids])


def original(source, files, probe, points):
    """Verify the public family and read the in-plane flag, state and user-ID registry."""
    from lasso.dyna import D3plot

    require(source.name == "d3plot" and {p.name for p in source.parent.glob("d3plot*")
            if re.fullmatch(r"d3plot[0-9]*", p.name)} == {v["path"] for v in files}, "Wrong HAT family")
    for item in files:
        check_hash(source.with_name(item["path"]), item["sha256"])
    db = D3plot(str(source))
    require(db.header.has_shell_four_inplane_gauss_points and db.header.n_shell_tshell_layers == 20,
            "HAT needs the four in-plane Gauss point flag and 20 stored slots")
    a = db.arrays
    state = probe["state"] - 1
    require(float(a["timesteps"][state]) == probe["time"], "Wrong frame")
    take = a["part_ids"][a["element_shell_part_indexes"]] == probe["part_id"]
    require(take.sum() == probe["active"] == 3800 and np.all(a["element_shell_is_alive"][state, take] == 1),
            "Wrong active population")
    ids = a["element_shell_ids"][take]
    lookup = {uid: n for n, uid in enumerate(ids)}
    tensor = a["element_shell_stress"][state, take]
    require(len(lookup) == len(ids) and tensor.shape == (len(ids), 20, 6) and tensor.dtype == np.float32
            and np.array_equal(tensor[[lookup[uid] for uid in probe["selected_user_ids"]]], points),
            "Stored sample differs from the original HAT tensors")
    return ids, tensor


def archive(jobs, probe, ids, tensor):
    """Optional full comparison against the 20 archived reader jobs and one LS-PrePost job."""
    evidence, = probe["native"]
    folder = jobs / evidence["job_id"]
    check_hash(folder / "job.json", evidence["manifest_sha256"])
    for name, digest in evidence["sha256"].items():
        check_hash(folder / name, digest)
    require([r["point"] for r in probe["reader"]] == list(range(1, 21)), "Missing reader point")
    for job in probe["reader"]:
        folder = jobs / job["job_id"]
        for name, digest in job["sha256"].items():
            check_hash(folder / name, digest)
        expected = tensor[:, job["point"] - 1]
        with np.load(folder / "stress.npz", allow_pickle=False) as raw:
            require(np.array_equal(raw["ids"], ids) and np.array_equal(raw["values"], expected)
                    and np.array_equal(raw["alive"], np.ones(len(ids), bool)), "Archived NPZ row mismatch")
        with (folder / "stress.csv").open(encoding="utf8", newline="") as stream:
            rows = csv.reader(line for line in stream if not line.startswith("#"))
            require(next(rows) == ["id", *FIELDS, "alive"], "Unexpected reader columns")
            for row, uid, values in zip(rows, ids, expected, strict=True):
                require(int(row[0]) == uid and row[-1] == "1" and np.array_equal(list(map(float, row[1:-1])), values),
                        "Archived CSV row mismatch")


def compare(probe, points, native):
    evidence, = probe["native"]
    require(points.shape == (8, 20, 6) and native.shape == (8, 6)
            and np.array_equal(points, points.astype(np.float32)) and np.isfinite(points).all()
            and np.isfinite(native).all(), "Invalid stored or native sample")
    atol = 1e-6 * np.max(np.abs(native), axis=0)
    errors = np.abs(points - native[:, None, :])
    misses = np.any(errors > atol + 2e-5 * np.abs(points), axis=2).sum(axis=0)
    require(evidence["rtol"] == 2e-5 and evidence["atol"] == atol.tolist()
            and errors.max(axis=(0, 2)).tolist() == evidence["max_absolute_error"]
            and misses.tolist() == evidence["mismatched_entities"] == [8] * 20 and not evidence["matches"],
            "Original single-point rejection did not reproduce")
    candidates = []
    for index in range(5):
        group = points[:, index::5]
        average = group.astype(np.float32).mean(axis=1)
        residual = np.abs(group.mean(axis=1) - native)
        candidates.append(dict(slots=list(range(index + 1, 21, 5)),
                               exact_components=int(np.count_nonzero(average == native)),
                               max_error_f64=float(residual.max()),
                               equal_f32_bits=bool(average.astype("<f8").tobytes() == native.astype("<f8").tobytes())))
    return dict(probe=probe["probe"], native_job=evidence["job_id"], native_executed=False,
                user_ids=probe["selected_user_ids"], single_point_matches=[], groups=candidates)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--d3plot", type=Path, help="Original HAT d3plot, with d3plot01 beside it")
    parser.add_argument("--jobs", type=Path, help="Optional directory of archived job folders")
    args = parser.parse_args()
    if args.jobs and not args.d3plot:
        parser.error("--jobs requires --d3plot")
    files, probe, points, native = samples()
    result = compare(probe, points, native)
    if args.d3plot:
        ids, tensor = original(args.d3plot, files, probe, points)
        result["source_verified"] = True
        if args.jobs:
            archive(args.jobs, probe, ids, tensor)
            result["archived_rows_per_format"] = len(ids) * tensor.shape[1]
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
