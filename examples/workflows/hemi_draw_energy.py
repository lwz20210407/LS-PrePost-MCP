"""Compare the two independently sampled energy records of VTK's hemi.draw test."""

import csv
import json
import math
import re
from collections import Counter

from examples.workflows.hemi_draw_source import INPUTS, require
from ls_prepost_mcp.fringe_validation import artifact_paths

LABELS = {
    "time": "time",
    "kinetic energy": "kinetic_energy",
    "internal energy": "internal_energy",
    "total energy": "total_energy",
    "hourglass energy": "hourglass_energy",
    "sliding interface energy": "sliding_energy",
    "external work": "external_work",
    "spring and damper energy": "spring_and_damper_energy",
    "system damping energy": "damping_energy",
    "stonewall energy": "stonewall_energy",
    "eroded internal energy": "eroded_internal_energy",
    "eroded kinetic energy": "eroded_kinetic_energy",
    "eroded hourglass energy": "eroded_hourglass_energy",
}
ABSENT = {"joint_internal_energy", "rigid_body_stopper_energy", "drilling_energy"}


def read_glstat(raw):
    """Independent exact-label check for this ASCII layout, retaining the printed precision."""
    rows = []
    for line in raw.decode("ascii").splitlines():
        match = re.fullmatch(r" +([a-z ]+?) *\.{2,} +(-?\d\.\d{5}E[+-]\d{2})(?: +(wall# 1))? *", line)
        if not match or match[1] not in LABELS:
            continue
        key = LABELS[match[1]]
        if key == "time":
            rows.append({})
        require(rows and key not in rows[-1] and bool(match[3]) == (key == "stonewall_energy"),
                "Repeated, misplaced or unsupported GLSTAT measurement")
        rows[-1][key] = match[2]
    require(rows and all(row.keys() == set(LABELS.values()) for row in rows), "Incomplete GLSTAT block")
    require(all(float(r["time"]) < float(s["time"]) for r, s in zip(rows, rows[1:], strict=False)),
            "Time did not increase")
    return rows


def overlap(rows, arrays):
    """Match only unambiguous printed instants. Never extrapolate the final plot state."""
    plot_times = [format(t, ".5E") for t in arrays["timesteps"]]
    counts = Counter(plot_times)
    ascii_times = [r["time"] for r in rows]
    positions = {t: i for i, t in enumerate(ascii_times)}
    require(len(positions) == len(rows), "Ambiguous GLSTAT timestamps")
    matched, unmatched, unequal = [], [], []
    for i, time in enumerate(plot_times):
        if time not in positions or counts[time] != 1:
            unmatched.append(i + 1)
            continue
        j = positions[time]
        matched.append([i + 1, j + 1])
        k, internal, total = (float(arrays["global_" + key + "_energy"][i]) for key in ("kinetic", "internal", "total"))
        require(math.isclose(k + internal, total, rel_tol=2e-7), "Unexpected d3plot total for this example")
        require(format(k, ".5E") == rows[j]["kinetic_energy"] and format(internal, ".5E") == rows[j]["internal_energy"],
                "Stored kinetic or internal energy differs at a printed time")
        if format(total, ".5E") != rows[j]["total_energy"]:
            unequal.append(i + 1)
    return dict(pairs=matched, unpaired_plot_states=unmatched, unequal_total_energy_states=unequal)


def verify_energy(job, work, data, arrays):
    """Compare each exported field, including nulls, with the original GLSTAT records."""
    expected = read_glstat(data["hemi_draw.glstat"])
    files = artifact_paths(job, work, {"energy_balance.csv": "csv", "summary.json": "json"})
    summary = job.data
    require(job.backend == "lsdyna-ascii" and json.loads(files["summary.json"].read_bytes()) == summary
            and summary["verdict"] == "metrics_only_no_thresholds" and summary["passed"] is None
            and summary["part_status"] == "not_requested" and summary["sample_count"] == len(expected) == 121
            and summary["units"] == summary["time_units"] == "as_stored"
            and [r["sha256"] for r in summary["input_identities"]] == [INPUTS["hemi_draw.glstat"][1]],
            "Energy metadata or original input identity differs")
    with files["energy_balance.csv"].open(encoding="utf8", newline="") as stream:
        reader = csv.DictReader(stream)
        names = set(LABELS.values()) | ABSENT | {"eroded_energy", "balance_residual", "relative_residual",
                                                "kinetic_ratio", "hourglass_ratio"}
        require(len(reader.fieldnames) == len(names) and set(reader.fieldnames) == names, "Wrong energy columns")
        rows = list(reader)
    peak = max(abs(float(r["total_energy"])) for r in expected)
    floor = 1e-3 * max(abs(float(r["internal_energy"])) for r in expected)
    start = float(expected[0]["total_energy"])
    work0 = float(expected[0]["external_work"])
    ratios = {"kinetic": [], "hourglass": [], "sliding": []}
    relative, residual = [], []
    for source, row in zip(expected, rows, strict=True):
        require(None not in row and all(row[key] == "" for key in ABSENT), "Missing energies must remain blank")
        vals = {k: float(v) for k, v in source.items()}
        vals["eroded_energy"] = sum(vals[f"eroded_{name}_energy"] for name in ("kinetic", "internal", "hourglass"))
        reference = start + (vals["external_work"] - work0)
        difference = vals["total_energy"] - reference
        vals["balance_residual"] = difference
        vals["relative_residual"] = abs(difference) / max(peak, abs(reference))
        relative.append(vals["relative_residual"])
        residual.append(difference)
        for name, samples in ratios.items():
            if abs(vals["internal_energy"]) < floor:
                if name != "sliding":
                    require(row[name + "_ratio"] == "", "Undefined energy ratio was filled")
                continue
            samples.append(abs(vals[name + "_energy"] / vals["internal_energy"]))
            if name != "sliding":
                vals[name + "_ratio"] = samples[-1]
        require(all(float(row[k]) == v for k, v in vals.items()), "Energy output differs from the source")
    for name, samples in ratios.items():
        expected_counts = dict(defined_samples=len(samples), undefined_samples=len(expected) - len(samples))
        require(summary["ratio_defined"][name + "_energy"] == expected_counts
                and summary["checks"][name + "_energy"]["maximum"] == max(samples), "Energy ratio summary differs")
    balance = summary["balance_residual"]
    require(balance["max_absolute_residual"] == max(map(abs, residual))
            and balance["final_residual"] == residual[-1] and balance["max_relative_residual"] == max(relative),
            "Balance residual summary differs")
    shared = overlap(expected, arrays)
    require(shared["pairs"] == [[i + 1, 4 * i + 1] for i in range(31)]
            and shared["unpaired_plot_states"] == [32] and shared["unequal_total_energy_states"] == list(range(2, 32)),
            "Unexpected relationship between the plot and GLSTAT samples")
    return dict(job=job.job_id, csv=next(a.sha256 for a in job.artifacts if a.kind == "csv"),
                samples=len(rows), overlap=shared, balance=balance, last=expected[-1],
                ratios=summary["screening_ratios"], verdict=summary["verdict"])
