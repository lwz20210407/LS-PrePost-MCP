"""Check raw FAIR Train tensile histories through the full or compact MCP interface.

Run: python -m examples.workflows.fair_train TensileTestProject.zip new-directory --specimen 279
The example uses measured extensions up to the first load maximum and assumes uniform deformation.
"""

import argparse
import asyncio
import csv
import json
import math
import statistics
from pathlib import Path

from examples.workflows.engineering_request import call, connect, require
from examples.workflows.fair_train_data import DOI, SHA256, SPECIMENS, read_archive
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.fringe_validation import digest
from ls_prepost_mcp.jobs import atomic_json

OUTPUTS = {
    "extra_travel": ("time", "value", "s", "mm"),
    "load_extension": ("x", "y", "mm", "N"),
    "engineering": ("engineering_strain", "engineering_stress", "1", "N/mm^2"),
    "engineering_percent": ("engineering_strain", "engineering_stress", "%", "MPa"),
    "uniform_true": ("true_strain", "true_stress", "1", "MPa"),
}


def request(record, measurements):
    inputs = [dict(name=name, path=str(measurements), time_unit="s", value_unit=unit, value_column=name)
              for name, unit in (("load", "N"), ("slide", "mm"), ("extension", "mm"))]
    operations = [
        dict(op="difference", a="slide", b="extension", alignment="exact", output="extra_travel"),
        dict(op="cross_plot", x="extension", y="load", output="load_extension"),
        dict(op="engineering_stress_strain", input="load_extension", area=record.area, gauge_length=record.gauge,
             length_unit="mm", output="engineering"),
        dict(op="convert_units", input="engineering", abscissa_unit="%", value_unit="MPa",
             output="engineering_percent"),
        dict(op="true_stress_strain", input="engineering_percent", output="uniform_true"),
    ]
    return dict(inputs=inputs, operations=operations)


def _expected(record):
    for time, force, slide, extension in record.loading:
        strain = extension / record.gauge
        stress = force / record.area
        yield dict(extra_travel=(time, slide - extension), load_extension=(extension, force),
                   engineering=(strain, stress), engineering_percent=(100 * strain, stress),
                   uniform_true=(math.log1p(strain), stress * (1 + strain)))


def _verify_csv(path, name, record):
    maxima = [0., 0.]
    with path.open(encoding="utf8", newline="") as f:
        rows = csv.reader(f)
        require(next(rows, []) == list(OUTPUTS[name][:2]), f"Wrong columns for {name}")
        for number, (row, expected) in enumerate(zip(rows, _expected(record), strict=True)):
            for col, (cell, reference) in enumerate(zip(row, expected[name], strict=True)):
                observed = float(cell)
                require(math.isclose(observed, reference, rel_tol=2e-13, abs_tol=1e-15),
                        f"{name} sample {number} column {col + 1} differs from workbook calculation")
                maxima[col] = max(maxima[col], abs(observed - reference))
    return maxima


def verify(record, work, path, source_hash, job):
    require(job.operation == "curve_ops" and job.status == "succeeded" and job.backend == "python-curves"
            and not job.error and not job.warnings, f"Unexpected curve operation outcome {job.status}")
    require({c.name: c.status for c in job.checks} == {"inputs_unchanged": "passed",
                                                       "artifacts_match_records": "passed"}, "Curve checks missing")
    directory = work / "jobs" / job.job_id
    manifest = directory / "job.json"
    spec = request(record, path)
    require(directory.parent == work / "jobs" and manifest.resolve(strict=True) == manifest, "Redirected manifest")
    stored = json.loads(manifest.read_bytes())
    require(stored["job_id"] == job.job_id and stored["action"] == "curve_ops" and stored["status"] == job.status
            and stored["parameters"] == spec and stored["result"] == job.model_dump(mode="json"),
            "Job and manifest differ")
    require(path.resolve(strict=True) == path and digest(path) == source_hash, "Measurements changed")
    steps = job.data["steps"]
    require([s["output"] for s in steps] == ["load", "slide", "extension", *OUTPUTS], "Incomplete operation order")
    for step, item in zip(steps[:3], spec["inputs"], strict=True):
        require(step["operation"] == "history" and step["input_file"]["sha256"] == source_hash
                and Path(step["input_file"]["path"]) == path
                and step["parameters"] == {"time_column": "time", "value_column": item["name"]}
                and step["units"] == dict(t="s", y=item["value_unit"]), "History column or scale changed")
    hashes, errors, formulas = {}, {}, {}
    for artifact, step, operation in zip(job.artifacts, steps[3:], spec["operations"], strict=True):
        name = operation["output"]
        args = step["parameters"]
        axes = OUTPUTS[name]
        meta = artifact.metadata
        expected_units = dict(t=axes[2], y=axes[3])
        require(step["operation"] == operation["op"] and step["output"] == name and step["formula"].strip()
                and step["inputs"] == {k: operation[k] for k in ("a", "b", "x", "y", "input") if k in operation}
                and step["samples"] == len(record.loading) and args, f"Missing operation metadata for {name}")
        require((step["abscissa"], step["ordinate"]) == axes[:2]
                and meta["curve"] == name and meta["columns"] == list(axes[:2])
                and meta["rows"] == len(record.loading)
                and meta["units"] == step["units"] == expected_units, f"Output metadata mismatch for {name}")
        sources = {"slide", "extension"} if name == "extra_travel" else {"load", "extension"}
        validity = step["input_validity"]
        require(set(validity) == sources and validity == meta["input_validity"]
                and all(v["status"] == "not_declared" and v["samples"] == len(record.loading)
                        and v["samples_removed"] == 0 for v in validity.values()), "Unexpected sample validity")
        file = directory / (name + ".csv")
        require(file.resolve(strict=True) == file == Path(artifact.path) and artifact.verification == "verified"
                and file.stat().st_size == artifact.size_bytes and digest(file) == artifact.sha256,
                f"Unbound artifact {name}")
        errors[name] = _verify_csv(file, name, record)
        hashes[name] = artifact.sha256
        formulas[name] = {k: step[k] for k in ("inputs", "formula", "parameters", "units")}
    require(formulas["extra_travel"]["parameters"]["alignment"] == "exact", "Implicit time interpolation")
    gauge = formulas["engineering"]["parameters"]
    require(gauge["area"] == record.area and gauge["gauge_length"] == record.gauge, "Wrong reference dimensions")
    units = formulas["engineering_percent"]["parameters"]
    require(units["t_factor"] == 100 and units["y_factor"] == 1, "Unexpected strain or stress scale")
    limit = formulas["uniform_true"]["parameters"]["maximum_engineering_stress"]
    require(limit and limit["index"] == len(record.loading) - 1 and limit["samples_after"] == 0,
            "True stress conversion extends past peak")
    times = [r[0] for r in record.loading]
    steps = [b - a for a, b in zip(times, times[1:])]
    end = record.loading[-1]
    return dict(number=record.test_number, workbook=record.workbook, workbook_sha256=record.sha256, job_id=job.job_id,
                full_samples=record.rows, selected_samples=len(times), excluded_after_peak=record.rows - len(times),
                interval_seconds=[times[0], times[-1]], median_step_seconds=statistics.median(steps),
                area_mm2=record.area, marked_length_mm=record.gauge, reported_peak_n=record.stated_peak_n,
                reported_uts_mpa=record.stated_uts_mpa, peak_n=end[1], peak_mpa=end[1] / record.area,
                strain_at_peak=end[3] / record.gauge, input_sha256=source_hash, operation_metadata=formulas,
                files_sha256=hashes, max_abs_errors=errors)


async def run(archive, output, numbers, profile):
    require(profile in ("full", "compact"), "Unknown tool profile")
    archive = Path(archive).resolve(strict=True)
    require(archive.is_file(), "Expected a regular archive")
    output = Path(output).absolute()
    require(output.resolve() == output and not output.exists(), "Use a new, direct output directory")
    records = list(read_archive(archive, numbers))
    output.mkdir()
    work = output / "work"
    work.mkdir()
    reports = []
    async with connect(work, profile) as session:
        for record in records:
            path = work / f"measurements-{record.test_number}.csv"
            with path.open("x", newline="", encoding="utf8") as stream:
                writer = csv.writer(stream, lineterminator="\n")
                writer.writerow(("time", "load", "slide", "extension"))
                writer.writerows(record.loading)
            checksum = digest(path)
            response = await call(session, profile, "curve_ops", **request(record, path))
            reports.append(verify(record, work, path, checksum, JobResult.model_validate(response)))
    require(len({case["job_id"] for case in reports}) == len(records) and digest(archive) == SHA256,
            "Reused job or changed archive")
    summary = dict(source=DOI, archive_sha256=SHA256, profile=profile,
                   assumption="Measured extension divided by marked length. Uniform deformation and constant volume "
                              "assumed through the first maximum force. No smoothing or offset subtraction.",
                   tests=reports)
    atomic_json(output / "summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--profile", choices=("compact", "full"), default="compact")
    parser.add_argument("--specimen", type=int, choices=SPECIMENS, action="append",
                        help="Test number. Repeat to select several. Default includes all 11.")
    args = parser.parse_args()
    result = asyncio.run(run(args.archive, args.output, args.specimen or SPECIMENS, args.profile))
    for test in result["tests"]:
        print(test["number"], test["selected_samples"], test["peak_mpa"], test["job_id"])


if __name__ == "__main__":
    main()
