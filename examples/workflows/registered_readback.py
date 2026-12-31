"""Shared client checks for ID-addressed MCP binout extracts with optional SCL readback."""

import json
import os
import sys
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from examples.workflows.engineering_request import ROOT, call
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.core.native_log import decode_with_info
from ls_prepost_mcp.domain.model.access import root_guard
from ls_prepost_mcp.domain.results import mpp_shards
from ls_prepost_mcp.engine.environment import locate_config
from ls_prepost_mcp.fringe_validation import artifact_paths, digest, require
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.native_binout_database import _reference
from ls_prepost_mcp.native_energy import identity
from ls_prepost_mcp.native_results import stage

OUTPUTS = [{"name": name, "kind": "csv"} for name in ("registry.csv", "samples.csv")]


def open_tables(staged):
    """Open declared outputs before SCLBinoutOpen changes the working directory on older builds."""
    path = nc.scl_string(staged, style="native")
    require(len(path.encode("utf8")) <= 200 and all(ord(c) >= 32 for c in str(staged)), "Unsafe SCL file path")
    return [
        'fp=fopen("samples.csv","w");', "if(fp==NULL)return;",
        'reg=fopen("registry.csv","w");', "if(reg==NULL){fclose(fp);return;}",
        f"h=SCLBinoutOpen({path});", "if(h==NULL){fclose(reg);fclose(fp);return;}",
    ]


def family(source, guard):
    """Hash the complete shard family, including large files and numeric size continuations."""
    guard(source)
    for path in source.parent.iterdir():
        guard(path)
    files = {}
    for shard in mpp_shards.shards(source):
        for item in mpp_shards.lasso_reads(shard):
            guard(item)
            require(item.is_file() and item.resolve(strict=True) == item, "Redirected LSDA input")
            files[item] = identity(item)
    require(source in files and mpp_shards.SHARD.fullmatch(source.name), "Specify an existing binout shard")
    return files


def selection(raw, wanted):
    require(raw.ndim == 1 and raw.dtype.kind in "iu" and 1 <= raw.size <= 500000
            and 1 <= raw.min() <= raw.max() <= 2_000_000_000 and len(np.unique(raw)) == len(raw),
            "Invalid, repeated or state-dependent entity IDs")
    ids = raw.tolist()
    if wanted is None:
        return ids
    require(type(wanted) is list and wanted and all(type(v) is int for v in wanted)
            and len(set(wanted)) == len(wanted) and set(wanted) <= set(ids), "Unknown or duplicate entity ID")
    keep = set(wanted)
    return [uid for uid in ids if uid in keep]


def verify_reader(job, work, owner, database, component, units, time_units, record, *, source=None):
    data = job.data
    path = artifact_paths(job, work, {"database.csv": "csv"})["database.csv"]
    require(job.operation == "extract_database" and job.error is None and data["database"] == database
            and data["branch"] == record["branch"] and data["component"] == data["column_name"] == component
            and data["time_column"] == "time" and data["column_key"] == ["entity_id"]
            and data["units"] == units and data["time_units"] == time_units and data["shards"] == [owner.name]
            and data["ids"] == record["ids"] and data["stored_columns"] == record["stored_columns"]
            and data["repeated_times_dropped"] == 0 and data["state_count"] == len(record["time"])
            and data["entity_count"] == len(record["ids"]), "Unexpected binout reader metadata")
    manifest_path = path.parent / "job.json"
    require(manifest_path.resolve(strict=True) == manifest_path, "Redirected binout reader job")
    manifest = json.loads(manifest_path.read_bytes())
    require(manifest["action"] == job.operation and manifest["job_id"] == job.job_id
            and manifest["status"] == "succeeded" and manifest["result"] == job.model_dump(mode="json"),
            "Unconfirmed binout reader job")
    params = manifest["parameters"]
    require(params["database"] == database and params["branch"] == record["branch"]
            and params["component"] == component and params["entity_ids"] == record["ids"]
            and params["units"] == units and params["time_units"] == time_units
            and params["native_check"] is False and Path(params["source"]) == (source or owner),
            "Unexpected binout request parameters")
    times, values = _reference(path, data, [(uid, -1) for uid in record["ids"]])
    require(np.array_equal(times, record["time"]) and np.array_equal(values, record["values"]),
            "Exported binout samples differ from stored columns")
    return dict(job_id=job.job_id, branch=data["branch"], ids=record["ids"], registered=len(record["registry"]),
                stored_columns=record["stored_columns"], samples=int(values.size),
                nonzero=int(np.count_nonzero(values)), minimum=float(values.min()), maximum=float(values.max()),
                csv_sha256=job.artifacts[0].sha256, csv=path.relative_to(work.parent).as_posix())


def verify_program(job, work, executable, config, code, compare):
    require(job.operation == "run_script" and job.status == "succeeded" and job.backend == "lsprepost",
            f"Native binout read failed: {job.job_id} {job.error}")
    paths = artifact_paths(job, work, {a["name"]: a["kind"] for a in OUTPUTS})
    folder = paths["samples.csv"].parent

    def read(name):
        candidate = folder / name
        require(candidate.resolve(strict=True) == candidate, "Redirected binout evidence")
        return candidate.read_bytes()

    require(read("program.scl") == code.encode("utf8") and job.data["requested_source"] == code
            and job.data["context"] == "batch" and job.data["language"] == "scl"
            and job.data["declared_contract_verified"] is True
            and json.loads(read("script-result.json")) == job.model_dump(mode="json"), "Unexpected SCL reply")
    manifest = json.loads(read("job.json"))
    proc = manifest["process"]
    settings = proc["configuration"]
    require(settings["source_modified"] is False and settings["source_sha256"] == digest(config)
            and Path(settings["source"]).resolve(strict=True) == config
            and Path(settings["directory"]).resolve(strict=True) == folder / "native-config",
            "Unconfirmed private configuration")
    cfile = folder / "commands.cfile"
    require(manifest["status"] == "succeeded" and manifest["job_id"] == job.job_id
            and manifest["action"] == "execute_native_program"
            and Path(manifest["executable"]["path"]).resolve(strict=True) == executable
            and Path(proc["cwd"]) == folder and type(proc["pid"]) is int and proc["pid"] > 0
            and type(proc["returncode"]) is int and proc["returncode"] == 0 and proc["timed_out"] is False
            and proc["capabilities"]["version_source"] == "file_version_resource"
            and proc["graphics"] is False and proc["launch_mode"] == "c" and not proc["diagnostics"]
            and proc["argv"] == [str(executable), f"c={cfile}", "-nographics"], "Unexpected native process")
    commands = ["new", nc.run_script("program.scl", "scl"), nc.run_script("complete.scl", "scl"), "exit"]
    echo, decoded = decode_with_info(read("lspost.msg"))
    lines = echo.splitlines()
    actual = [line for line in lines[1:] if line in ("new", "exit") or line.startswith(("openc ", "runscript "))]
    require(read("commands.cfile").decode().splitlines() == commands and lines and not decoded["lossy"]
            and lines[0] == nc.run_script(cfile, "cfile", style="native")
            and actual == commands and read("native-echo.log") == read("lspost.msg"), "Unexpected SCL command echo")
    result = compare(paths)
    artifact_paths(job, work, {a["name"]: a["kind"] for a in OUTPUTS})
    result.update(job_id=job.job_id, version=proc["capabilities"]["file_version"], pid=proc["pid"],
                  graphics=proc["graphics"], returncode=proc["returncode"], executable_sha256=digest(executable),
                  sha256={n: digest(folder / n) for n in (*paths, "program.scl", "commands.cfile", "lspost.msg")})
    return result


@dataclass(frozen=True)
class Readback:
    source: Path
    work: Path
    files: dict
    profile: str
    session: ClientSession
    executable: Path | None
    config: Path | None

    def owner(self, name):
        path = self.source.with_name(name)
        require(path in self.files and mpp_shards.lasso_reads(path) == [path],
                "Expected one confirmed shard without size continuations")
        return path

    async def extract(self, owner, database, component, units, time_units, record):
        result = await call(self.session, self.profile, "extract_database", path=str(self.source),
                            database=database, component=component, units=units, branch=record["branch"],
                            entity_ids=record["ids"], time_units=time_units, native_check=False)
        job = JobResult.model_validate(result)
        return verify_reader(job, self.work, owner, database, component, units, time_units, record,
                             source=self.source)

    async def observe(self, owner, folder_name, program, verify):
        require(self.executable and self.config, "Missing opt-in native executable")
        folder = self.work / folder_name
        require(folder.parent == self.work and folder.name in ("contact", "deforc", "secforc"),
                "Unexpected staging directory")
        folder.mkdir()
        stage(Settings(self.work, allowed_roots=(self.source.parent,)), owner, folder)
        staged = folder / "input_data"

        def check():
            require(staged.resolve(strict=True) == staged and digest(staged) == self.files[owner]["sha256"],
                    "Staged LSDA copy changed")

        check()
        code = program(staged)
        try:
            result = await call(self.session, self.profile, "run_script", language="scl", code=code, outputs=OUTPUTS)
            job = JobResult.model_validate(result)
            return verify(job, self.work, self.executable, self.config, code)
        finally:
            check()


@asynccontextmanager
async def connect(source, output, units, time_units, profile, native_executable):
    roots = tuple(Path(p) for p in os.getenv("LSPP_ALLOWED_ROOTS", "").split(os.pathsep) if p)
    guard = root_guard(roots or (source.absolute().parent,))
    guard(source.absolute())
    source, output = source.resolve(strict=True), output.resolve()
    require(profile in ("compact", "full") and not output.is_relative_to(source.parent)
            and os.pathsep not in str(source.parent), "Use a fresh workspace outside the input folder")
    require(all(isinstance(x, str) and x.strip() for x in (units, time_units)), "Declare units and time units")
    files = family(source, guard)
    output.mkdir(parents=True, exist_ok=False)
    work = output / "work"
    env = dict(os.environ, LSPP_WORKSPACE=str(work), LSPP_ALLOWED_ROOTS=str(source.parent),
               LSPP_TOOL_PROFILE=profile, PYTHONPATH=os.pathsep.join((str(ROOT / "src"), str(ROOT))))
    for key in ("LSPP_EXECUTABLE", "LSPP_EXECUTABLES"):
        env.pop(key, None)
    native = {}
    executable = config = None
    if native_executable:
        executable = native_executable.resolve(strict=True)
        config = locate_config(executable, env)
        require(config is not None, "Native comparison requires a configuration source")
        env["LSPP_EXECUTABLE"] = str(executable)
        native = {executable: identity(executable), config: identity(config)}
    server = StdioServerParameters(command=sys.executable, args=["-B", "-m", "ls_prepost_mcp.server"],
                                   cwd=str(output), env=env)
    try:
        async with stdio_client(server) as (rx, tx), ClientSession(rx, tx) as session:
            await session.initialize()
            yield Readback(source, work, files, profile, session, executable, config)
    finally:
        require(family(source, guard) == files, "Source LSDA family changed")
        require(all(identity(p) == record for p, record in native.items()), "Executable or configuration changed")


def save(output, summary, readers):
    for item in readers:
        require(digest(output / item["csv"]) == item["csv_sha256"], "Binout reader artifact changed")
    with (output / "summary.json").open("x", encoding="utf8") as stream:
        json.dump(summary, stream, allow_nan=False, indent=2)
    return summary
