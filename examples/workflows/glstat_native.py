"""Q12. Cross-check GLSTAT text, check_energy CSV and two LS-PrePost ASCII curve exports.

Prepare offline by default. Only --execute starts a native batch. This example requires
complete time blocks for all twelve labels and does not infer geometry, units or thresholds.
"""

import argparse
import asyncio
import csv
import json
import math
import os
import re
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows.engineering_request import ROOT, call
from ls_prepost_mcp import native_glstat as native
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.results.ascii_records import bounded_lines
from ls_prepost_mcp.domain.results.energy import SERIES_HEADER
from ls_prepost_mcp.fringe_validation import artifact_paths, digest, require
from ls_prepost_mcp.native.versions import require_installation

LABELS = {
    "time": "time", "kinetic energy": "kinetic_energy", "internal energy": "internal_energy",
    "total energy": "total_energy", "total energy / initial energy": "reported_energy_ratio",
    "spring and damper energy": "spring_and_damper_energy", "hourglass energy": "hourglass_energy",
    "system damping energy": "damping_energy", "sliding interface energy": "sliding_energy",
    "external work": "external_work", "eroded kinetic energy": "eroded_kinetic_energy",
    "eroded internal energy": "eroded_internal_energy", "eroded hourglass energy": "eroded_hourglass_energy",
}
HOST_ARGS = dict(input_format="ascii", units="as_stored", time_units="as_stored", include_parts=False, native_check=False)


def printed_records(source):
    """Parse only the full printed labels in these GLSTAT files, independently of check_energy."""
    rows = []
    for line in bounded_lines(source, max_record_chars=16384, encoding="utf-8-sig", errors="strict",
                              max_bytes=64 * 1024**2):
        header, dots, number = line.strip().partition("..")
        label = " ".join(header.lower().split())
        if not dots or label not in LABELS:
            continue
        key = LABELS[label]
        number = number.lstrip(".").strip()
        require(re.fullmatch(r"[+-]?\d+\.\d+[EdDe][+-]?\d+", number), f"Unsupported printed {key}")
        value = float(number.replace("D", "E").replace("d", "e"))
        if key == "time":
            rows.append({})
        require(math.isfinite(value) and rows and key not in rows[-1], f"Unexpected or duplicate {key}")
        rows[-1][key] = value
    require(len(rows) > 1 and all(len(row) == len(LABELS) for row in rows),
            "Expected complete printed GLSTAT time blocks")
    return {key: [r[key] for r in rows] for key in LABELS.values()}


def check_host(job, work, source, checksum, data):
    files = artifact_paths(job, work, {"energy_balance.csv": "csv", "summary.json": "json"})
    path = files["energy_balance.csv"]
    manifest = json.loads(path.with_name("job.json").read_bytes())
    result = job.data
    require(job.operation == "check_energy" and job.backend == "lsdyna-ascii"
            and manifest["result"] == job.model_dump(mode="json")
            and all(manifest["parameters"][k] == v for k, v in HOST_ARGS.items())
            and Path(manifest["parameters"]["path"]) == source and len(manifest["inputs"]) == 1
            and Path(manifest["inputs"][0]["path"]) == source and manifest["inputs"][0]["sha256"] == checksum
            and json.loads(files["summary.json"].read_bytes()) == result
            and result["sample_count"] == len(data["time"]) and result["verdict"] == "metrics_only_no_thresholds"
            and result["passed"] is None and result["part_status"] == "not_requested", "Unbound energy report")
    residual, erosion = [], []
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        table = csv.DictReader(stream)
        require(table.fieldnames == list(SERIES_HEADER), "Changed host energy schema")
        for i, row in zip(range(len(data["time"])), table, strict=True):
            require(None not in row and all(float(row[k]) == v[i] for k, v in data.items()
                                           if k != "reported_energy_ratio"), f"Host field differs at sample {i + 1}")
            erosion.append(sum(data[k][i] for k in ("eroded_kinetic_energy", "eroded_internal_energy",
                                                      "eroded_hourglass_energy")))
            external, total = data["external_work"], data["total_energy"]
            residual.append(total[i] - (total[0] + (external[i] - external[0])))
            require(float(row["eroded_energy"]) == erosion[-1] and float(row["balance_residual"]) == residual[-1],
                    f"Host erosion or residual differs at sample {i + 1}")
    peak = max(map(abs, residual))
    require(result["energy_budget"]["peak_eroded_energy"] == max(erosion)
            and result["energy_budget"]["final_eroded_energy"] == erosion[-1]
            and result["balance_residual"]["max_absolute_residual"] == peak
            and result["balance_residual"]["final_residual"] == residual[-1], "Incorrect host summary")
    active = [i for i, v in enumerate(erosion) if v != 0]
    return dict(job_id=job.job_id, csv_sha256=digest(path), peak_eroded=max(erosion), final_eroded=erosion[-1],
                nonzero_eroded=len(active), first_nonzero_state=active[0] + 1 if active else None,
                first_nonzero_time=data["time"][active[0]] if active else None, max_abs_residual=peak,
                final_residual=residual[-1], verdict=result["verdict"], passed=result["passed"])


def verify(source, checksum, host, host_work, script, native_work, executable, config):
    data = printed_records(source)
    checked = check_host(host, host_work, source, checksum, data)
    proof = native.readback(script, native_work, source, checksum, native.expected(data), executable, config)
    require(proof["version"] == require_installation(executable)["file_version"]
            and digest(source) == checksum and host.job_id != script.job_id, "Input or native version changed")
    return dict(source_sha256=checksum, executable_sha256=digest(executable), host=checked, native=proof)


async def execute(source, root, exe, config, checksum, request, records):
    require_installation(exe)
    root.mkdir(parents=True, exist_ok=False)
    tmp, conf, work = root / "tmp", root / "config/lsppconf", root / "work"
    tmp.mkdir()
    conf.parent.mkdir()
    conf.write_bytes(config.read_bytes())
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LSPP_", "LS_PREPOST_", "LSPREPOST_"))}
    env.update(LSPP_TOOL_PROFILE="compact", LSPP_ALLOWED_ROOTS=str(source.parent),
               LSPP_CONFIG_SOURCE=str(conf), LSPP_EXECUTABLE=str(exe), LSPP_EXECUTABLES="{}",
               LSPP_WORKSPACE=str(work), PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))),
               TMP=str(tmp), TEMP=str(tmp))
    server = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                   cwd=str(root), env=env)
    async with stdio_client(server) as (rx, tx), ClientSession(rx, tx) as session:
        await session.initialize()
        host = JobResult.model_validate(await call(session, "compact", "check_energy", path=str(source), **HOST_ARGS))
        check_host(host, work, source, checksum, records)
        require(digest(source) == checksum and digest(config) == digest(conf), "Source or configuration changed")
        script = JobResult.model_validate(await call(session, "compact", "run_script", **request))
    require(digest(config) == digest(conf), "Native configuration changed")
    result = verify(source, checksum, host, work, script, work, exe, conf)
    with (root / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(result, stream, allow_nan=False, indent=2)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("--execute", type=Path, metavar="NEW_DIR")
    p.add_argument("--executable", type=Path)
    p.add_argument("--config", type=Path)
    a = p.parse_args()
    source = a.source.resolve(strict=True)
    checksum = digest(source)
    records = printed_records(source)
    reference = native.expected(records)
    request = native.program(source, checksum, list(reference[2]))
    require(digest(source) == checksum, "Input changed during preparation")
    if not a.execute:
        return dict(states=len(reference[0]), native_run=False, request=request)
    if not (a.executable and a.config):
        p.error("--executable and --config are required for --execute")
    return asyncio.run(execute(source, a.execute.resolve(), a.executable.resolve(strict=True),
                               a.config.resolve(strict=True), checksum, request, records))


if __name__ == "__main__":
    print(json.dumps(main(), allow_nan=False, indent=2))
