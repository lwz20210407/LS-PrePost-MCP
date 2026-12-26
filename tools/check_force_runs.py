"""Audit eight pinned public force-history examples. No MCP, NumPy or vendor runtime required.

Inputs are the original files under <inputs>/<case>/{rcforc,secforc}.
Reports live under <runs>/<case>/report. Add --check-jobs for retained MCP job data.
Omit <runs> to compute only the independent reference summaries.
"""

import argparse
import csv
import hashlib
import io
import json
import math
import re
from fractions import Fraction
from pathlib import Path

BOX = "SourishShetty/Aluminium-crashbox-simulation/blob/fa433c12960ccd1f02b6daac2c9918ab97673022"
HELMET = "pranavduraisamy/helmet-fit-bayes-opt/blob/3dc519cb1d2976313aa48c84b034253353aded2e"
CASES = {
    "crash-d12-p13": (1001, "4df764abcf851a1e39da16f0f59c5e7a0bdcbcc19fdae9937d5672c794623c23"),
    "crash-d12-p15": (1001, "ad47c9f39950feb1ba5f5f09f38388bef72d7fa492191c450cc4fcb516d1e0a3"),
    "crash-d12-p30": (1001, "8406d21581bacd5cf218d712080daac0b0b5346cccdbe53a1e77f2db40f73ca3"),
    "crash-d16-p15": (1001, "b7a3f58ce5e697a7f4ae7d9d09621eba60d02484919c5f90a2a978873be8d25e"),
    "helmet-r2": (250, "34b04d5632b7fa898e095fca61d72387853fb604aae075fbd04f9fd99278606c"),
    "helmet-r3": (250, "f2604a491b6418078e79c66025561f2383fb7ca38a0eb4c945b05ea6798b6d0f"),
    "helmet-r10": (166, "85994d94435a9ce5115faa360626ef3c07d68cfd7d0e77e4daf4b37c36c31fa1"),
    "helmet-r12": (135, "fa2e56a96b3fb172186563079f1f4fdfd9a1243b291c2d502bf43c904ec74fc7"),
}
XYZ = ("x_force", "y_force", "z_force")
IMPULSE = ("impulse_x", "impulse_y", "impulse_z")


def source_page(name):
    if name.startswith("crash"):
        _, diameter, position = name.split("-")
        suffix = f"{BOX}/data/{diameter.upper()}_Position{position[1:]}_3mm/rcforc"
    else:
        suffix = f"{HELMET}/bo-runs/run{name.removeprefix('helmet-r')}/pendulum/secforc"
    return "https://github.com/" + suffix


def require(test, label):
    if not test:
        raise ValueError(label)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def reference(source, name):
    """Fixed columns apply only to the SHA-256 pinned layouts. Integrate the printed rationals."""
    count, digest = CASES[name]
    raw = source.read_bytes()
    require(sha(raw) == digest, "input hash")
    lines = raw.decode("ascii").splitlines()
    box = name.startswith("crash")
    require(len(lines) == count * 4 + (9 if box else 13), "source record count")
    histories = {}
    for side, start in ([(0, 9), (1, 10)] if box else [(None, 13)]):
        values = []
        integral = (Fraction(0),) * 3
        previous = None
        for line in range(start, len(lines), 4):
            text = lines[line]
            if box:
                require(text[:19].split() == [("SURFA", "SURFB")[side], "48"], "written contact")
                time = Fraction(text[24:36])
                ends = [52, 68, 84]
            else:
                require(int(text[:12]) == 1 and int(lines[line + 1][8:15]) == 33377, "section or ac ID")
                time = Fraction(text[12:27])
                ends = [42, 54, 66]
            vector = tuple(Fraction(text[i-12:i]) for i in ends)
            if previous is not None:
                prior_time, prior_vector = previous
                require(time > prior_time, "non-increasing source clock")
                integral = tuple(acc + (a + b) * (time - prior_time) / 2
                                 for acc, a, b in zip(integral, vector, prior_vector, strict=True))
            previous = time, vector
            sample = {"time": float(time), **dict(zip(XYZ, map(float, vector), strict=True))}
            sample["resultant_force"] = math.sqrt(sum(x*x for x in vector))
            if not box:
                sample["force_magnitude"] = float(text[66:78])
            sample.update(zip(IMPULSE, map(float, integral), strict=True))
            values.append(sample)
        histories[side] = values
    if box:
        require([s["time"] for s in histories[0]] == [s["time"] for s in histories[1]], "contact clocks")
    return histories


def number(value, expected, field):
    require(type(value) in (int, float) and math.isfinite(value), f"{field}: invalid number")
    if field in IMPULSE:
        ok = math.isclose(value, expected, rel_tol=1e-11, abs_tol=1e-12)
    elif field in ("resultant_force", "max_printed_difference"):
        ok = math.isclose(value, expected, rel_tol=1e-12,
                          abs_tol=1e-14 if field == "max_printed_difference" else 1e-15)
    else:
        ok = value == expected
    require(ok, f"{field}: {value!r} differs from {expected!r}")


def csv_table(path, digest, fields):
    raw = path.read_bytes()
    require(sha(raw) == digest, "CSV hash " + path.name)
    reader = csv.reader(io.StringIO(raw.decode("utf8"), newline=""), strict=True)
    require(next(reader, None) == list(fields), "CSV header " + path.name)
    for row in reader:
        yield dict(zip(fields, row, strict=True))


def stats(side, history):
    top = max(history, key=lambda r: r["resultant_force"])
    item = dict(side=side, samples=len(history), first_time=history[0]["time"], last_time=history[-1]["time"],
                peak=dict(time=top["time"], value=top["resultant_force"], xyz=[top[k] for k in XYZ]),
                impulse_xyz=[history[-1][k] for k in IMPULSE])
    if side is None:
        item["max_printed_difference"] = max(abs(r["force_magnitude"] - r["resultant_force"]) for r in history)
    return item


def verify_series(folder, report, expected, history, db, uid):
    side = expected["side"]
    tag = "section" if side is None else f"side-{side}"
    filename = f"{db}-{uid}-{tag}.csv"
    require(report["csv"] == filename, "side filename")
    for key in ("samples", "first_time", "last_time", "max_printed_difference"):
        if key in expected:
            number(report[key], expected[key], key)
    for key in ("time", "value"):
        number(report["peak"][key], expected["peak"][key], "time" if key == "time" else "resultant_force")
    for keys, actual, wanted in ((XYZ, report["peak"]["xyz"], expected["peak"]["xyz"]),
                                  (IMPULSE, report["impulse_xyz"], expected["impulse_xyz"])):
        for k, a, b in zip(keys, actual, wanted, strict=True):
            number(a, b, k)
    rows = csv_table(folder / filename, report["sha256"], list(history[0]))
    for index, (row, ref) in enumerate(zip(rows, history, strict=True), 1):
        try:
            for key, wanted in ref.items():
                number(float(row[key]), wanted, key)
        except ValueError as exc:
            raise ValueError(f"{filename}, sample {index}: {exc}") from exc
    return {"csv": filename, "sha256": report["sha256"]}


def check_job(folder, record, component, table, expected):
    job_id = record["job_id"]
    job = json.loads((folder / job_id / "job.json").read_bytes())
    result = job["result"]
    require(job["action"] == result["operation"] == "extract_database", "job operation")
    require(job["job_id"] == result["job_id"] == job_id, "job identity")
    require(job["status"] == result["status"] == "succeeded", "job status")
    uid = expected["entity_id"]
    for k, v in dict(database=expected["database"], component=component, units=expected["force_unit"],
                     time_units=expected["time_unit"]).items():
        require(job["parameters"][k] == result["data"][k] == v, "job " + k)
    require(job["parameters"]["entity_ids"] == [uid], "job ID selection")
    require(result["backend"] == record["backend"], "backend")
    require(result["data"].get("native_comparison") == record["native_comparison"], "native comparison")
    artifact, = result["artifacts"]
    require(artifact["kind"] == "csv" and artifact["verification"] == "verified", "artifact status")
    require(artifact["sha256"] == record["sha256"], "artifact hash")
    order = {side: 0 for side in table}
    keys = ["entity_id"] if None in table else ["entity_id", "side"]
    require(result["data"]["column_key"] == keys, "job columns")
    for row in csv_table(folder / job_id / "database.csv", record["sha256"], ["time", *keys, component]):
        require(row["entity_id"] == str(uid), "CSV entity ID")
        side = None if None in table else int(row["side"])
        require(side in table and order[side] < len(table[side]), "CSV side or length")
        ref = table[side][order[side]]
        number(float(row["time"]), ref["time"], "time")
        number(float(row[component]), ref[component], component)
        order[side] += 1
    require(all(n == len(table[k]) for k, n in order.items()), "incomplete job CSV")


def audit_case(name, inputs, runs, profile, check_jobs, ids):
    box = name.startswith("crash")
    db, uid, force, clock = ("rcforc", 48, "N", "s") if box else ("secforc", 1, "as_stored", "as_stored")
    table = reference(inputs / name / db, name)
    items = [stats(side, rows) for side, rows in table.items()]
    expected = dict(database=db, entity_id=uid, force_unit=force, time_unit=clock, impulse_unit=f"{force}*{clock}",
                    inputs={db: CASES[name][1]})
    out = dict(case=name, source_page=source_page(name), series=items, **expected)
    if runs is None:
        return out
    folder = runs / name
    data = (folder / "report" / "summary.json").read_bytes()
    summary = json.loads(data)
    for k, v in expected.items():
        require(summary[k] == v, "summary " + k)
    require(summary["profile"] in ("compact", "full") and profile in (None, summary["profile"]), "profile")
    require(type(summary["native_check"]) is bool, "native flag")
    if not box:
        require(summary["local_frame_reference"]["id"] == 33377, "ac ID")
    supplied = {}
    for part in summary["series"]:
        side = part["side"]
        require((type(side) is int if box else side is None) and side not in supplied, "side identity")
        supplied[side] = part
    require(supplied.keys() == table.keys(), "side coverage")
    for item in items:
        side = item["side"]
        item.update(verify_series(folder / "report", supplied[side], item, table[side], db, uid))
    components = {*XYZ, "resultant_force"}
    if not box:
        components.add("force_magnitude")
    require(summary["jobs"].keys() == components, "component set")
    for comp, record in summary["jobs"].items():
        job_id = record["job_id"]
        require(re.fullmatch(r"[0-9a-f]{32}", job_id) and job_id not in ids, "duplicate or invalid ID")
        ids.add(job_id)
        require(re.fullmatch(r"[0-9a-f]{64}", record["sha256"]), "bad component hash")
        require(record["backend"] == "ls-dyna-ascii", "unexpected backend")
        native = summary["native_check"] and comp in XYZ
        comparison = record["native_comparison"]
        if native:
            require(comparison["component"] == comp and comparison["backend"] == "lsprepost", "native axis")
            curves = comparison["curves"]
            require(len(curves) == len(table) and {r["side"] for r in curves} == set(table), "native sides")
            require(all(r["entity_id"] == uid and r["samples"] == len(table[r["side"]]) for r in curves),
                    "native dimensions")
        else:
            require(comparison is None, "unexpected native comparison")
        if check_jobs:
            check_job(folder / "work" / "jobs", record, comp, table, expected)
    out.update(profile=summary["profile"], summary_sha256=sha(data), native_requested=summary["native_check"])
    return out


def audit(inputs, runs=None, profile=None, check_jobs=False):
    results = []
    ids = set()
    for name in CASES:
        try:
            results.append(audit_case(name, inputs, runs, profile, check_jobs, ids))
        except (ValueError, KeyError, OSError, TypeError, csv.Error) as exc:
            raise ValueError(f"{name}: {exc}") from exc
    curves = [r for result in results for r in result["series"]]
    total = sum(r["samples"] for r in curves)
    return dict(mode="reference" if runs is None else "audit", cases=len(results), series=len(curves),
                rows=total, xyz_values=3*total, impulse_values=3*total, jobs=len(ids), job_files_checked=check_jobs,
                native_execution_verified=False, results=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="?", type=Path)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--profile", choices=["compact", "full"])
    parser.add_argument("--check-jobs", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.runs is None and (args.check_jobs or args.profile):
        parser.error("Provide a runs directory for job or profile checks")
    result = audit(args.inputs, args.runs, args.profile, args.check_jobs)
    text = json.dumps(result, allow_nan=False, indent=2)
    if args.output is None:
        print(text)
    else:
        with args.output.open("x", encoding="utf8", newline="\n") as stream:
            stream.write(text + "\n")
        print(json.dumps({k: v for k, v in result.items() if k != "results"}))


if __name__ == "__main__":
    main()
