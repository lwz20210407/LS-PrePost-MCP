"""Verify one complete ASCII GLSTAT export against named source channels.

Numeric plot selectors are only candidates. Every native CSV label, XY and CSV pair,
source hash, execution record and sample must match before accepting the comparison.
"""

import hashlib
import json
import re
from pathlib import Path

import numpy as np

from .core.native_log import decode_with_info
from .domain.results.energy import MAX_ROWS
from .fringe_validation import artifact_paths, digest, require
from .native import commands as nc
from .program_bundle import identity

# Q12. The printed ratio is independent of the ratio calculated for a screening policy.
CHANNELS = (
    ("kinetic_energy", "Kinetic Energy"),
    ("internal_energy", "Internal Energy"),
    ("total_energy", "Total Energy"),
    ("reported_energy_ratio", "Energy Ratio"),
    ("spring_and_damper_energy", "Spring & Damper Energy"),
    ("hourglass_energy", "Hourglass Energy"),
    ("damping_energy", "Damping Energy"),
    ("sliding_energy", "Sliding Energy"),
    ("external_work", "External Work"),
    ("eroded_kinetic_energy", "Eroded KE"),
    ("eroded_internal_energy", "Eroded IE"),
    ("eroded_hourglass_energy", "Eroded HGE"),
)


def program(source, checksum, codes):
    lines, outputs = [], []
    for i in codes:
        require(type(i) is int and 1 <= i <= len(CHANNELS), "Unknown GLSTAT channel")
        xy, csv = f"gl{i}.xy", f"gl{i}.csv"
        lines.extend(['ascii glstat open "glstat" 0', f"ascii glstat plot {i}", nc.save_xypair(xy),
                      f'xyplot 1 savefile ms_csv "{csv}" 1 all', "deletewin 1"])
        outputs.extend([dict(name=xy, kind="text"), dict(name=csv, kind="text")])
    require(lines and len(set(codes)) == len(codes), "Expected distinct GLSTAT channels")
    return dict(language="cfile", code="\n".join(lines), outputs=outputs,
                dependencies=[dict(name="glstat", path=str(source), sha256=checksum)])


def printed(values, key):
    """Reject overflow, underflow to zero and times collapsing at LS-PrePost export precision."""
    with np.errstate(over="ignore", under="ignore"):
        projected = values.astype(np.float32)
    require(np.isfinite(values).all() and np.isfinite(projected).all()
            and np.array_equal(values == 0, projected == 0), f"Unsupported single precision value in {key}")
    # The native C writer uses one leading digit and ten digits after the decimal point.
    return [f"{float(v):.10e}" for v in projected]


def expected(records):
    """Validate every requested column before a process can be started."""
    time = np.asarray(records.get("time"), dtype=float)
    require(time.ndim == 1 and len(time) >= 2 and np.isfinite(time).all()
            and np.all(np.diff(time) > 0), "Expected increasing GLSTAT times")
    codes = {i: key for i, (key, _) in enumerate(CHANNELS, 1) if records.get(key) is not None}
    require(codes and len(time) * len(codes) <= MAX_ROWS, "Expected 1..1000000 GLSTAT scalar samples")
    stamps = printed(time, "time")
    require(len(set(stamps)) == len(stamps), "GLSTAT times collide in native export precision")
    fields = {}
    for i, key in codes.items():
        values = np.asarray(records[key], dtype=float)
        require(values.shape == time.shape, f"Expected a complete GLSTAT channel for {key}")
        fields[i] = (values, printed(values, key))
    return time, stamps, fields


def compare_curve(xy, csv, label, stamps, values):
    """Read both independent text encodings, retaining labels even for all-zero channels."""
    pairs = xy.decode("ascii").splitlines()
    lines, info = decode_with_info(csv)
    lines = lines.splitlines()
    n = len(stamps)
    require(not info["lossy"] and n == len(values) == len(pairs) - 1 == len(lines) - 2
            and pairs[0].strip() == str(n), f"Unexpected native sample count for {label}")
    title, _, component = lines[0].rpartition(",")
    require(title.strip() and component == label and lines[1] == f"Time,{label},",
            f"Unexpected native column identity for {label}")
    for row, (plain, comma, t, y) in enumerate(zip(pairs[1:], lines[2:], stamps, values, strict=True), 1):
        require(plain.split() == [t, y] and [v.strip() for v in comma.split(",")] == [t, y, ""],
                f"Native GLSTAT {label} differs at sample {row}")
    return title


def verify_execution(job, folder, read, request, source, checksum, exe, config=None):
    """Check the native echo, input, program, dependency and output contract in one job."""
    code = request["code"]
    require(job.operation == "run_script" and job.backend == "lsprepost" and job.status == "succeeded"
            and job.data["context"] == "batch" and job.data["language"] == "cfile"
            and job.data["rendered_source"] == job.data["requested_source"] == code
            and job.data["dependency_count"] == 1 and job.data["declared_contract_verified"] is True
            and not job.data["diagnostics"] and not job.data["native_echo"]["errors"]
            and not job.data["native_echo"]["decoding_lossy"]
            and json.loads(read("script-result.json")) == job.model_dump(mode="json"), "Unbound GLSTAT job")
    manifest = json.loads(read("job.json"))
    proc = manifest["process"]
    cfg = proc["configuration"]
    require(cfg["source_modified"] is False and Path(cfg["directory"]) == folder / "native-config",
            "Missing private GLSTAT configuration")
    if config is not None:
        require(Path(cfg["source"]) == config and digest(config) == cfg["source_sha256"],
                "Unexpected GLSTAT configuration source")
    cfile = folder / "commands.cfile"
    require(manifest["job_id"] == job.job_id and manifest["status"] == "succeeded"
            and manifest["action"] == "execute_native_program" and Path(proc["cwd"]) == folder
            and Path(manifest["executable"]["path"]) == exe and type(proc["pid"]) is int and proc["pid"] > 0
            and type(proc["returncode"]) is int and proc["returncode"] == 0 and proc["timed_out"] is False
            and proc["graphics"] is False and proc["launch_mode"] == "c" and not proc["diagnostics"]
            and proc["argv"] == [str(exe), f"c={cfile}", "-nographics"], "Unexpected GLSTAT process")
    contract, content = json.loads(read("contract.json")), read("program.cfile")
    dependency = dict(name="glstat", source=str(source), size=source.stat().st_size, sha256=checksum)
    require(contract["dependencies"] == [dependency] and contract["outputs"] == request["outputs"]
            and contract["language"] == "cfile" and not contract["expected_counts"]
            and contract["source_sha256"] == hashlib.sha256(content).hexdigest() and content.decode() == code
            and identity(content, contract) == contract["sha256"] == job.data["bundle_sha256"]
            == manifest["parameters"]["sha256"]
            and hashlib.sha256(read("glstat")).hexdigest() == checksum == digest(source), "Changed GLSTAT bundle")
    commands = ["new", *code.splitlines(), nc.run_script("complete.scl", "scl"), "exit"]
    raw = read("lspost.msg")
    text, info = decode_with_info(raw)
    lines = text.splitlines()
    echoed = [v for v in lines[1:] if v in ("new", "exit") or
              v.startswith(("ascii ", "xyplot ", "deletewin ", "runscript ", "openc ", "open "))]
    written = [v.removeprefix("Writing XY data to file: ") for v in lines if v.startswith("Writing XY data to file: ")]
    require(not info["lossy"] and raw == read("native-echo.log") and lines
            and lines[0] == nc.run_script(cfile, "cfile", style="native")
            and read("commands.cfile").decode().splitlines() == commands == echoed
            and written == [item["name"] for item in request["outputs"]]
            and not any(re.match(r"\s*error\s*:", line, re.I) for line in lines), "Unexpected GLSTAT command echo")
    return dict(job_id=job.job_id, version=proc["capabilities"]["file_version"], pid=proc["pid"],
                returncode=proc["returncode"], graphics=proc["graphics"], config=cfg["source_sha256"],
                bundle=contract["sha256"], source_sha256=checksum, echo_sha256=hashlib.sha256(raw).hexdigest())


def readback(job, work, source, checksum, reference, exe, config=None):
    time, stamps, fields = reference
    request = program(source, checksum, list(fields))
    files = artifact_paths(job, work, {x["name"]: x["kind"] for x in request["outputs"]})
    folder = work / "jobs" / job.job_id
    hashes = {Path(x.path).name: x.sha256 for x in job.artifacts}

    def read(name):
        path = folder / name
        require(path.resolve(strict=True) == path, "Redirected GLSTAT evidence")
        value = path.read_bytes()
        if name in files:
            require(hashlib.sha256(value).hexdigest() == hashes[name], "Changed GLSTAT output")
        return value

    proof = verify_execution(job, folder, read, request, source, checksum, exe, config)
    titles, curves = set(), {}
    for i, (values, printed_values) in fields.items():
        key, label = CHANNELS[i - 1]
        xy, csv = f"gl{i}.xy", f"gl{i}.csv"
        titles.add(compare_curve(read(xy), read(csv), label, stamps, printed_values))
        errors = np.abs(values - np.asarray(printed_values, dtype=float))
        curves[key] = dict(code=i, label=label, nonzero=int(np.count_nonzero(values)),
                           max_abs_error=float(errors.max()), xy_sha256=hashes[xy], csv_sha256=hashes[csv])
    require(len(titles) == 1, "GLSTAT model titles changed across channels")
    return dict(**proof, curves=curves, states=len(time), sample_count=len(time) * len(curves),
                max_time_error=max(abs(t - float(raw)) for t, raw in zip(time.tolist(), stamps, strict=True)),
                precision="exact binary32 formatted as %.10e", time_range=[float(time[0]), float(time[-1])])
