"""Compare ASCII GLSTAT energies with the sum over all MATSUM rows on the same output grid."""

import argparse
import asyncio
import csv
import json
import re
import shutil
from decimal import Context, Decimal, localcontext
from pathlib import Path
from uuid import UUID

from examples.workflows.engineering_request import call, connect, require
from examples.workflows.macro_pick import digest
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.access import root_guard

FIELDS = {"kinetic_energy": "kinen", "internal_energy": "inten", "hourglass_energy": "hgeng"}
DATABASES = ("glstat", "matsum")


def tokens(lines, label, db):
    # Precision is a property of the original token, not of its float or a reprinted CSV.
    prefix = (r"^\s*" + re.escape(label) + r"\s*\.{2,}" if db == "glstat"
              else r"(?<!\S)" + re.escape(label) + r"\s*=")
    matches = re.findall(prefix + r"[ \t]*(\S+)", lines, re.MULTILINE)
    require(matches and all(re.fullmatch(r"[+-]?\d\.\d{1,12}[Ee][+-]\d{2}", x) for x in matches),
            "Only explicit scientific ASCII output is supported")
    return [Decimal(x) for x in matches]


def rounding(value):
    """Half a last printed digit for a non-zero value. Keep printed zero exact."""
    return Decimal(0) if not value else Decimal(5).scaleb(value.as_tuple().exponent - 1)


def pair_times(left, right):
    require(len(left) == len(right) and len(left) > 0, "Different output step counts")
    for axis in (left, right):
        require(all(x.is_finite() for x in axis) and all(a < b for a, b in zip(axis, axis[1:])),
                "Non-increasing time grid")
    for index, (g, m) in enumerate(zip(left, right, strict=True)):
        require(abs(g - m) <= rounding(g) + rounding(m), "Unpaired output times")
        if index:
            g0, m0 = left[index - 1], right[index - 1]
            require(max(g0 + rounding(g0), m0 + rounding(m0)) < min(g - rounding(g), m - rounding(m)),
                    "Ambiguous time intervals")


def read_export(response, work, source, sha, db, field):
    job = JobResult.model_validate(response)
    require(job.execution_accepted and job.operation == "extract_database" and job.backend == "ls-dyna-ascii"
            and UUID(job.job_id).hex == job.job_id and len(job.artifacts) == 1, "Unverified energy export")
    folder = work / "jobs" / job.job_id
    item, = job.artifacts
    path = Path(item.path)
    require(path.resolve(strict=True) == path and path.parent == folder and item.kind == "csv"
            and item.verification == "verified" and path.stat().st_size == item.size_bytes
            and digest(path) == item.sha256, "Unexpected CSV identity")
    receipt = json.loads((folder / "job.json").read_bytes())
    request = dict(source=str(source), database=db, component=field, branch=None, shard=None,
                   entity_ids=None, units="as_stored", time_units="as_stored", native_check=False)
    require(receipt["result"] == response and receipt["action"] == "extract_database"
            and receipt["status"] == "succeeded" and receipt["job_id"] == job.job_id
            and receipt["parameters"] == request and receipt["parameters"]["native_check"] is False
            and receipt["inputs"] == [dict(path=str(source), sha256=sha)], "Job receipt differs")
    data = job.data
    require(data["database"] == data["source_format"] == db and data["component"] == field
            and data["source_kind"] == "ascii" and data["units"] == data["time_units"] == "as_stored"
            and data["source_sha256"] == digest(source) == sha, "Unexpected database, component or units")
    global_field = db == "glstat"
    ids = data["ids"]
    if global_field:
        require(ids is None and data["entity_count"] == 0, "Expected one global series")
    else:
        require(ids and len(ids) == len(set(ids)) == data["entity_count"]
                and all(type(uid) is int and uid > 0 for uid in ids), "Missing or duplicate mat.#")
    lines = source.read_text(encoding="ascii")
    label = field.replace("_", " ") if global_field else FIELDS[field]
    times = tokens(lines, "time", db)
    values = tokens(lines, label, db)
    width = 1 if global_field else len(ids)
    require(len(times) == data["state_count"] and len(values) == width * len(times) == data["row_count"],
            "Incomplete history")
    if not global_field:
        written = [int(x) for x in re.findall(r"^\s*mat\.#=\s*(\d+)\s", lines, re.MULTILINE)]
        require(written == ids * len(times), "Incorrect material ID or order")
    with path.open(encoding="utf8", newline="") as stream:
        rows = csv.reader(stream)
        expected = ["time", field] if global_field else ["time", "entity_id", field]
        require(next(rows) == expected, "Unexpected columns")
        for index, (row, v) in enumerate(zip(rows, values, strict=True)):
            require(len(row) == len(expected) and Decimal(row[0]) == times[index // width]
                    and Decimal(row[-1]) == v and (global_field or row[1] == str(ids[index % width])),
                    "Source and exported time, mat.# or energy differ")
    require(digest(path) == item.sha256, "CSV changed during validation")
    return times, values, ids, dict(job_id=job.job_id, sha256=item.sha256, rows=len(values))


def compare(times, values, ids, field):
    """Flag differences outside the possible rounding of the displayed operands."""
    # The accepted E notation has exponents -99..99 and at most 12 decimal
    # places. The 16 MiB source cap leaves room for fewer than 10^7 terms.
    with localcontext(Context(prec=240)):
        return _compare(times, values, ids, field)


def _compare(times, values, ids, field):
    require(field in FIELDS and ids and len(set(ids)) == len(ids), "Missing mat.# IDs or field")
    global_times, material_times = times
    pair_times(global_times, material_times)
    totals, material = values
    width = len(ids)
    require(len(totals) == len(global_times) and len(material) == len(totals) * width,
            "Incomplete energy series")
    output = []
    for i, total in enumerate(totals):
        components = material[width * i:width * (i + 1)]
        subtotal = sum(components)
        difference = total - subtotal
        bound = rounding(total) + sum(rounding(x) for x in components)
        output.append((field, i + 1, global_times[i], material_times[i], total, subtotal, difference, bound,
                       abs(difference) <= bound))
    peak = max(output, key=lambda row: abs(row[6]))
    outside = [row for row in output if not row[-1]]
    worst = max(outside, key=lambda row: abs(row[6]) - row[7], default=None)
    return output, dict(samples=len(output), outside=len(outside),
                        first_outside=outside[0][1] if outside else None,
                        largest_excess=str(abs(worst[6]) - worst[7]) if worst else None,
                        largest_excess_row=worst[1] if worst else None,
                        max_abs_difference=str(abs(peak[6])), peak_row=peak[1])


def check_headers(paths):
    headers = []
    for db in DATABASES:
        with paths[db].open("rb") as stream:
            head = [stream.readline(1025).strip() for _ in range(2)]
        require(all(0 < len(line) <= 1024 for line in head) and b"ls-dyna" in head[1].lower(),
                "Expected a title and LS-DYNA version")
        headers.append(head)
    require(headers[0] == headers[1], "Different source titles or solver headers")


async def run(source, output, profile="compact"):
    require(profile in ("full", "compact"), "Select full or compact")
    source, output = source.absolute(), output.absolute()
    root_guard((source.parent,))(source)
    root_guard((output.parent,))(output)
    require(source.resolve(strict=True) == source and not output.resolve().is_relative_to(source),
            "Use a local directory and separate new output folder")
    paths = {name: source / name for name in DATABASES}
    for p in paths.values():
        root_guard((source,))(p)
        require(p.resolve(strict=True) == p and p.is_file() and 0 < p.stat().st_size <= 16 * 1024**2,
                "Expected two ordinary ASCII files up to 16 MiB each")
    hashes = {db: digest(p) for db, p in paths.items()}
    output.mkdir(exist_ok=False)
    work = output / "work"
    staged = work / "input"
    staged.mkdir(parents=True)
    for db, p in paths.items():
        shutil.copyfile(p, staged / db)
        require(digest(staged / db) == hashes[db], "Source changed during staging")
    check_headers({db: staged / db for db in DATABASES})
    jobs, results, all_rows = {}, {}, []
    axes = known_ids = None
    async with connect(work, profile) as session:
        for field in FIELDS:
            series, grid = [], []
            for db in DATABASES:
                p = staged / db
                reply = await call(session, profile, "extract_database", path=str(p), database=db,
                                   component=field, units="as_stored", time_units="as_stored")
                clock, energy, ids, stamp = read_export(reply, work, p, hashes[db], db, field)
                grid.append(clock)
                series.append(energy)
                jobs[db + "/" + field] = stamp
                if db == "matsum":
                    require(known_ids is None or ids == known_ids, "Changing mat.# set")
                    known_ids = ids
            require(axes is None or axes == grid, "Changing output times")
            axes = grid
            points, results[field] = compare(grid, series, known_ids, field)
            all_rows.extend(points)
    require(len({item["job_id"] for item in jobs.values()}) == 6
            and not list(work.rglob("engine-result.json")), "Unexpected job reuse or native launch")
    for db, p in paths.items():
        require(digest(p) == digest(staged / db) == hashes[db], "Input changed")
    csv_path = output / "energy.csv"
    with csv_path.open("x", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["component", "row", "glstat_time", "matsum_time", "glstat", "matsum_sum",
                         "global_minus_sum", "rounding_bound", "within_printed_precision"])
        writer.writerows(all_rows)
    summary = dict(profile=profile, units="as_stored", mat_numbers=known_ids, sources=hashes,
                   all_within_printed_precision=all(not v["outside"] for v in results.values()),
                   fields=results, jobs=jobs, csv_sha256=digest(csv_path), native_executed=False)
    with (output / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(summary, stream, indent=2, allow_nan=False)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profile", choices=["full", "compact"], default="compact")
    report = asyncio.run(run(**vars(parser.parse_args())))
    print(json.dumps(report, indent=2, allow_nan=False))
    raise SystemExit(0 if report["all_within_printed_precision"] else 2)
