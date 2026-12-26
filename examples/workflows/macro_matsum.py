"""Cross-check a printed MATSUM ID with two fixed energy plots. Default to a host-only preview."""

import argparse
import asyncio
import csv
import hashlib
import json
import math
import re
import shutil
import struct
from pathlib import Path

from examples.workflows.engineering_request import call, connect, require
from examples.workflows.macro_history import local
from examples.workflows.macro_pick import digest
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.results.ascii_matsum import read
from ls_prepost_mcp.native.versions import require_capability
from ls_prepost_mcp.native_macros import compile_macro
from ls_prepost_mcp.program_bundle import identity

MACRO = """*lsprepost macro command file
*macro begin energy_pair
parameter part 10
parameter first "first.csv"
parameter second "second.csv"
ascii matsum open "matsum" 0
ascii matsum plot 1 &part
xyplot 1 savefile ms_csv &first 1 all
deletewin 1
ascii matsum open "matsum" 0
ascii matsum plot 2 &{part}
xyplot 1 savefile ms_csv &second 1 all
deletewin 1
*macro end
"""
FIELDS = ("internal_energy", "kinetic_energy")
FILENAMES = ("plot1.csv", "plot2.csv")
AUDITED = {
    "b30d4d7ec9704d5e28bae5716b11084a8e348a037da1a650cabe3ebe9583a323": "Drop_E2E",
    "55ae13997d08bd0209b0a71018e16f9450d79246da149ec6aabd0fadaae45fe8": "Bolt_B_Explicit",
    "ae2354f2530b17ebf046643a9f91aaf6bb20b7dd95fa9867ab981b6e6f7ea3c0": "Crimping",
}


def save(path, value):
    with path.open("x", encoding="utf8", newline="\n") as f:
        json.dump(value, f, indent=2, allow_nan=False)
        f.write("\n")


def template(uid):
    require(type(uid) is int and 0 < uid <= 2000000000, "Expected one positive mat.# ID")
    params = dict(part=uid, first=FILENAMES[0], second=FILENAMES[1])
    commands, _, _ = compile_macro(MACRO, params, "energy_pair")
    expected = [
        'ascii matsum open "matsum" 0',
        f"ascii matsum plot 1 {uid}",
        'xyplot 1 savefile ms_csv "plot1.csv" 1 all',
        "deletewin 1",
        'ascii matsum open "matsum" 0',
        f"ascii matsum plot 2 {uid}",
        'xyplot 1 savefile ms_csv "plot2.csv" 1 all',
        "deletewin 1",
    ]
    lines = commands.splitlines()
    require(
        lines[3:] == expected
        and len(lines) == 11
        and sorted(lines[:3])
        == sorted([f"parameter part {uid}", 'parameter first "plot1.csv"', 'parameter second "plot2.csv"']),
        "Compiled command allowlist mismatch",
    )
    return params, commands


def read_reference(path, uid):
    tables = {field: read(path, field) for field in FIELDS}
    first = tables[FIELDS[0]]
    ids, times = first["ids"], first["time"]
    require(type(uid) is int and uid in ids and len(times) >= 2, "Unknown written mat.# ID or too few times")
    require(
        all(t["ids"] == ids and t["time"] == times for t in tables.values()),
        "Separate MATSUM component reads disagree on identity",
    )
    histories = {}
    for field, data in tables.items():
        for index, entity in enumerate(ids):
            points = [(t, row[index]) for t, row in zip(times, data["values"], strict=True)]
            histories[entity, field] = points
    for field in FIELDS:
        compare_curve(histories, (uid, field), histories[uid, field], AUDITED[digest(path)])
    return histories


def compare_curve(histories, key, observed, sample):
    """Refuse ambiguity across every mat.# and both requested energy components."""
    require(key in histories, "Unknown written ID or component")
    expected = histories[key]
    require(len(expected) == len(observed) and len(expected) >= 2, "Unexpected sample count")
    max_dt = max_dy = 0.0
    prev_t = prev_native = -math.inf
    for (t, value), (u, native) in zip(expected, observed, strict=True):
        require(
            all(type(v) in (int, float) and math.isfinite(v) for v in (t, value, u, native)),
            "Expected finite curve samples",
        )
        require(t > prev_t and u > prev_native, "Duplicate or decreasing curve time")
        require(abs(t - u) <= 1e-6 * abs(t), "Native time differs from written time")
        require(abs(value - native) <= 2e-5 * abs(value), "Native energy differs from the written value")
        prev_t, prev_native = t, u
        max_dt = max(max_dt, abs(t - u))
        max_dy = max(max_dy, abs(value - native))
    # The registered drop's rigid block writes one exact zero per step; require its kinetic companion.
    rigid_zero = (
        sample == "Drop_E2E"
        and key == (2, "internal_energy")
        and len(expected) == 201
        and all(value == 0 for _, value in expected)
        and len({v for _, v in histories[2, "kinetic_energy"]}) > 1
    )
    require(
        rigid_zero or len({p[1] for p in expected}) >= 2,
        "A constant curve cannot distinguish material or quantity",
    )
    for other, series in histories.items():
        if other != key and all(
            abs(v - w) <= 2e-5 * abs(v) for (_, v), (_, w) in zip(series, observed, strict=True)
        ):
            raise ValueError("Energy also matches another component or written ID")
    return {"samples": len(expected), "max_time_abs_error": max_dt, "max_value_abs_error": max_dy}


def checked_query(result, work, uid, field, expected, sha, column):
    job = JobResult.model_validate(result)
    data = job.data
    require(
        job.status == "succeeded"
        and job.operation == "extract_database"
        and re.fullmatch("[a-f0-9]{32}", job.job_id)
        and job.backend == "ls-dyna-ascii"
        and data["component"] == field
        and data["database"] == "matsum"
        and data["units"] == data["time_units"] == "as_stored"
        and data["source_kind"] == "ascii"
        and data["source_sha256"] == sha
        and data["column_key"] == ["entity_id"]
        and data["ids"] == [uid]
        and data["stored_columns"] == [column]
        and data["entity_count"] == 1
        and data["row_count"] == data["state_count"] == len(expected)
        and data["source_column_names"]
        == {
            "time": ["time"],
            "id": ["mat.#"],
            "value": [{"internal_energy": "inten", "kinetic_energy": "kinen"}[field]],
        }
        and len(job.artifacts) == 1,
        "Unaudited ASCII extraction",
    )
    (item,) = job.artifacts
    path = work / "jobs" / job.job_id / "database.csv"
    require(
        path.resolve(strict=True) == path == Path(item.path)
        and item.verification == "verified"
        and item.kind == "csv"
        and digest(path) == item.sha256
        and path.stat().st_size == item.size_bytes,
        "Unexpected CSV identity",
    )
    with path.open(encoding="utf8", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        require(next(reader, None) == ["time", "entity_id", field], "Unexpected CSV schema")
        for row, (t, v) in zip(reader, expected, strict=True):
            require(
                len(row) == 3 and row[1] == str(uid) and (float(row[0]), float(row[2])) == (t, v),
                "Unexpected material ID, time or value",
            )
    require(digest(path) == item.sha256, "Reader CSV changed")
    return dict(job=job.job_id, sha256=item.sha256, count=len(expected), maximum=max(v for _, v in expected))


def validate_run(reply, work, info, exe, commands):
    require(
        reply["status"] == "succeeded"
        and reply["action"] == "execute_native_program"
        and reply["backend"] == "lsprepost"
        and reply["native_channel"] == "cfile"
        and re.fullmatch("[a-f0-9]{32}", reply["job_id"])
        and reply["parameters"]["prepared_job_id"] == info["prepared_job_id"]
        and reply["parameters"]["sha256"] == reply["data"]["bundle_sha256"] == info["bundle_sha256"]
        and reply["data"]["declared_contract_verified"] is True
        and reply["data"]["dependency_count"] == 1,
        "Native job failed or refers to a different bundle",
    )
    directory = work / "jobs" / reply["job_id"]
    require(
        directory.resolve(strict=True) == directory == Path(reply["job_directory"]), "Unexpected job folder"
    )
    process = reply["process"]
    mode = info["launch_mode"]
    require(mode == "c", "Expected cfile batch")
    args = [f"c={directory / 'commands.cfile'}", "-nographics"]
    require(
        process["argv"] == [str(exe), *args]
        and process["cwd"] == str(directory)
        and process["graphics"] is False
        and process["returncode"] == 0
        and process["launch_mode"] == mode
        and process["pid"] > 0
        and not process["timed_out"]
        and not process["diagnostics"]
        and not process["configuration"]["source_modified"]
        and process["capabilities"]["version"] == info["version"]
        and process["capabilities"]["version_source"] == "file_version_resource"
        and digest(exe) == info["executable_sha256"],
        "Unexpected native process",
    )
    staged = directory / "matsum"
    entry = directory / "commands.cfile"
    program = directory / "program.cfile"
    template = "\n".join(["new", commands, 'runscript "complete.scl"', "exit", ""])
    require(
        all(p.resolve(strict=True) == p for p in (staged, entry, program))
        and digest(staged) == info["source_sha256"]
        and program.read_bytes() == commands.encode()
        and entry.read_bytes() == template.encode(),
        "Unexpected staged input or command stream",
    )
    require(
        len(reply["artifacts"]) == 2 and {p.name for p in directory.glob("*.csv")} == set(FILENAMES),
        "Expected exactly two native exports",
    )

    def record(name):
        path = directory / name
        require(path.resolve(strict=True) == path, "Unexpected job file")
        return json.loads(path.read_bytes())

    engine = reply["engine_result"]
    contract = record("contract.json")
    require(
        contract["sha256"] == info["bundle_sha256"] == identity(program.read_bytes(), contract)
        and contract["source_sha256"] == digest(program) == info["commands_sha256"]
        and contract["native_macro"]["source_text_sha256"] == hashlib.sha256(MACRO.encode()).hexdigest()
        and contract["native_macro"]["name"] == "energy_pair"
        and contract["native_macro"]["parameters"]
        == dict(part=info["mat_id"], first="plot1.csv", second="plot2.csv")
        and contract["dependencies"]
        == [
            dict(
                name="matsum",
                source=str(work / "input" / "matsum"),
                size=staged.stat().st_size,
                sha256=info["source_sha256"],
            )
        ],
        "Native contract differs from the reviewed source",
    )
    complete = directory / "complete.txt"
    require(
        complete.resolve(strict=True) == complete and complete.read_text("ascii").split() == ["0", "0", "0"],
        "Unexpected native model context",
    )
    require(
        record("job.json") == reply
        and record("engine-result.json") == engine
        and engine["status"] == process["engine_status"] == "unverified"
        and engine["job_id"] == reply["job_id"]
        and engine["error"] is None
        and engine["data"] == {k: v for k, v in process.items() if k not in {"engine_status", "engine_error"}}
        and not reply["warnings"]
        and reply["data"]["counts"] == dict(nodes=0, elements=0, states=0),
        "Unexpected batch receipt",
    )
    audit = directory / "lspost.cfile"
    require(audit.resolve(strict=True) == audit, "Unexpected command log")
    replayed = [
        s.strip()
        for s in audit.read_text(encoding="utf8").splitlines()
        if s.strip() and not s.lstrip().startswith("$")
    ]
    require(replayed == [s for s in template.splitlines() if s], "Native command log differs")
    return directory


def read_export(path, title, uid, field, version):
    """Accept one native ms_csv channel, including its model title, component and printed ID."""
    require(version in {"4.10", "4.11", "4.12", "4.13"}, "Unsupported native export version")
    with path.open("r", encoding="ascii", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        # Only the reviewed ASCII titles are supported. Longer titles were observed at 60 characters.
        require(next(rows, None) == [title[:60], field], "Unexpected native model title or energy quantity")
        require(next(rows, None) == ["Time", str(uid), ""], "Unexpected native time or mat.# label")
        points = []
        for row in rows:
            require(
                len(row) == 3
                and not row[-1]
                and all(re.fullmatch(r" *-?[0-9]\.[0-9]{10}e[+-][0-9]{2,3}", v) for v in row[:2]),
                "Malformed native MATSUM CSV",
            )
            points.append((float(row[0]), float(row[1])))
        return points


def verify_exports(reply, work, info, exe, commands, histories):
    directory = validate_run(reply, work, info, exe, commands)
    source = work / "input" / "matsum"
    with source.open("r", encoding="ascii") as stream:
        title = stream.readline().strip()
    uid = info["mat_id"]
    plots = []
    for code, (filename, field) in enumerate(zip(FILENAMES, FIELDS, strict=True), 1):
        path = directory / filename
        (item,) = [a for a in reply["artifacts"] if a["path"] == str(path)]
        require(
            path.resolve(strict=True) == path
            and item["kind"] == "text"
            and item["validated"] is True
            and item["size"] == path.stat().st_size
            and item["sha256"] == digest(path),
            "Native CSV identity mismatch",
        )
        points = read_export(path, title, uid, field, info["version"])
        key = uid, field
        verdict = compare_curve(histories, key, points, info["sample"])
        for reference, observed in zip(histories[key], points, strict=True):
            require(
                tuple(float(format(struct.unpack("f", struct.pack("f", x))[0], ".10e")) for x in reference)
                == observed,
                "Unexpected numeric precision in native export",
            )
        require(digest(path) == item["sha256"], "Native curve changed")
        plots.append(dict(component=field, code=code, sha256=item["sha256"], **verdict))
    return plots


async def run(matsum, output, uid, profile="compact", native_executable=None):
    source = local(matsum)
    dest = local(output, output=True)
    require(not dest.is_relative_to(source.parent), "Use a fresh output directory outside the source folder")
    require(source.name == "matsum" and source.stat().st_size <= 64 * 1024**2, "Use a reviewed MATSUM input")
    sha = digest(source)
    require(sha in AUDITED, "Use one of the three reviewed MATSUM files")
    params, commands = template(uid)
    histories = read_reference(source, uid)
    column = list(dict.fromkeys(i for i, _ in histories)).index(uid)
    require(profile in {"compact", "full"}, "Unknown tool profile")
    exe = None
    info = dict(
        status="prepared",
        sample=AUDITED[sha],
        source_sha256=sha,
        mat_id=uid,
        profile=profile,
        scope="Compiled fixed cfile. Printed mat.# and as-stored units. No native Macro/Exec.",
        commands_sha256=hashlib.sha256(commands.encode("ascii")).hexdigest(),
    )
    if native_executable:
        exe = local(native_executable)
        version = require_capability(exe, "batch")
        require(
            version["version"] in {"4.10", "4.11", "4.12", "4.13"}
            and version["version_source"] == "file_version_resource",
            "Unsupported native version",
        )
        info.update(version=version["version"], executable_sha256=digest(exe), launch_mode="c")
    work = dest / "work"
    dest.mkdir(parents=True, exist_ok=False)
    work.mkdir()
    raw = work / "input" / "matsum"
    raw.parent.mkdir()
    shutil.copyfile(source, raw)
    (dest / "energy_pair.mac").write_bytes(MACRO.encode("ascii"))
    outputs = [dict(name=name, kind="text") for name in FILENAMES]
    deps = [dict(name="matsum", path=str(raw))]
    require(digest(raw) == sha == digest(source), "Input changed while staging")
    async with connect(work, profile, exe) as session:
        jobs = {}
        for field in FIELDS:
            resp = await call(
                session,
                profile,
                "extract_database",
                path=str(raw),
                database="matsum",
                component=field,
                entity_ids=[uid],
                units="as_stored",
                time_units="as_stored",
            )
            jobs[field] = checked_query(resp, work, uid, field, histories[uid, field], sha, column)
        info["queries"] = jobs
        prep = await call(
            session,
            profile,
            "prepare_native_program",
            language="macro",
            macro_name="energy_pair",
            dependencies=deps,
            parameters=params,
            outputs=outputs,
            code=MACRO,
        )
        data = prep["data"]
        expected_deps = [dict(name="matsum", source=str(raw), size=raw.stat().st_size, sha256=sha)]
        require(
            prep["action"] == "prepare_native_program"
            and prep["status"] == "prepared"
            and data["language"] == "cfile"
            and data["rendered_source"] == commands
            and data["native_macro"]["parameters"] == params
            and data["native_macro"]["name"] == "energy_pair"
            and data["native_macro"]["source_text_sha256"] == hashlib.sha256(MACRO.encode()).hexdigest()
            and data["dependencies"] == expected_deps
            and data["outputs"] == outputs
            and data["expected_counts"] == {}
            and data["source_sha256"] == info["commands_sha256"]
            and identity(commands.encode(), data) == data["sha256"],
            "Unexpected preview",
        )
        info.update(prepared_job_id=prep["job_id"], bundle_sha256=data["sha256"])
        require(digest(raw) == sha == digest(source), "Input changed at preview")
        save(dest / "preview.json", info)
        if exe:
            require(digest(exe) == info["executable_sha256"], "Executable changed")
            reply = await call(
                session,
                profile,
                "execute_native_program",
                prepared_job_id=prep["job_id"],
                expected_sha256=data["sha256"],
                launch_mode="c",
            )
            save(dest / "capture.json", reply)
            curves = verify_exports(reply, work, info, exe, commands, histories)
    require(
        digest(raw) == sha == digest(source) and (dest / "energy_pair.mac").read_bytes() == MACRO.encode(),
        "Input changed during operation",
    )
    if exe:
        result = dest / "energy.csv"
        with result.open("x", encoding="ascii", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(("time", "mat_id", *FIELDS))
            for (t, u), (_, v) in zip(histories[uid, FIELDS[0]], histories[uid, FIELDS[1]], strict=True):
                writer.writerow((t, uid, u, v))
        info.update(
            status="curves_verified",
            native_job_id=reply["job_id"],
            process_status=reply["process"]["engine_status"],
            declared_outputs_status=reply["status"],
            aggregate_sha256=digest(result),
            curves=curves,
        )
    save(dest / "summary.json", info)
    return info


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--matsum", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--id", dest="uid", type=int, required=True)
    p.add_argument("--profile", choices=["full", "compact"], default="compact")
    p.add_argument("--native-executable", type=Path)
    print(json.dumps(asyncio.run(run(**vars(p.parse_args()))), indent=2))
