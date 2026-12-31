"""Bind a staged comparison to a known native build, immutable inputs and verified outputs."""

import json
from dataclasses import dataclass
from pathlib import Path

from .engine.environment import locate_config
from .fringe_validation import artifact_paths, confirm_staging, digest, require
from .jobs import fingerprint
from .native.versions import has_exact_version_resource, require_capability

BUILDS = frozenset(f"4.{minor}.0.1" for minor in range(10, 15))


# Both measured older installations have matching FileVersion/ProductVersion
# strings and a stale 4.9 fixed resource. Limit that exception to the actual bytes.
LEGACY_FIXED = {
    "4.10.0.1": "063e9ea35ae44b04ff08a03f5935fd84e9a18e030fb1145909df9a0c42891c24",
    "4.11.0.1": "5d9876e5cfe48d3f8e4748e5434a9ffdcd40a400e989811f84fb109aeffc97a8",
}


def version_matches(cap, version, checksum):
    if version not in BUILDS:
        return False
    if version not in LEGACY_FIXED:
        return has_exact_version_resource(cap, version)
    return (cap["version_source"] == "file_version_resource" and cap["resource_conflict"] is True
            and cap["resource_string_conflict"] is False and cap["fixed_file_version"] == "4.9.0.1"
            and cap["product_version"] == cap["file_version"] == version and checksum == LEGACY_FIXED[version])


@dataclass(frozen=True)
class Native:
    executable: Path
    config: Path
    version: str
    exe_sha256: str
    config_sha256: str

    def verify(self):
        for path, expected in ((self.executable, self.exe_sha256), (self.config, self.config_sha256)):
            require(path.resolve(strict=True) == path and digest(path) == expected,
                    "Native executable or configuration changed")


def installation(executable, env):
    path = executable.resolve(strict=True)
    cap = require_capability(path, "batch")
    version = cap["file_version"]
    exe_sha256 = digest(path)
    require(version_matches(cap, version, exe_sha256),
            "Expected a known native batch build")
    config = locate_config(path, env)
    require(config is not None, "An existing configuration is required")
    config = config.resolve(strict=True)
    return Native(path, config, version, exe_sha256, digest(config))


def execution(job, work, executable, config, version, req, *, family=None, model=None):
    """Require a successful, single-input execution bound to original and staged bytes."""
    require((family is None) != (model is None), "Use exactly one native model")
    require(job.operation == "run_script" and job.backend == "lsprepost" and job.error is None,
            "Not a native comparison observation")
    files = artifact_paths(job, work, {item["name"]: item["kind"] for item in req["outputs"]})
    folder = work / "jobs" / job.job_id
    require(all(p.parent == folder for p in files.values()), "Unexpected native output directory")

    def read(name, limit=32*1024*1024):
        file = folder / name
        require(file.resolve(strict=True) == file and file.is_file() and file.stat().st_size <= limit,
                f"Unbound or oversized native evidence: {name}")
        return file.read_bytes()

    if family is not None:
        family.verify()
        confirm_staging(folder, family)
        sources = family.plan.paths
    else:
        require(read("input_data") == model.read_bytes(), "Native keyword input changed")
        sources = [model]
    record = json.loads(read("job.json"))
    proc = record["process"]
    cfg = proc["configuration"]
    require(record["status"] == "succeeded" and record["action"] == "execute_native_program"
            and record["job_id"] == job.job_id and len(record["inputs"]) == len(sources)
            and {r["path"]: r for r in record["inputs"]} == {str(p): fingerprint(p) for p in sources}
            and record["executable"] == fingerprint(executable)
            and json.loads(read("engine-result.json")) == record["engine_result"]
            and json.loads(read("script-result.json")) == job.model_dump(mode="json"),
            "Native comparison result or input receipt differs")
    cfile = folder / "commands.cfile"
    require(cfg["source_modified"] is False and cfg["source_sha256"] == digest(config)
            and Path(cfg["source"]).resolve(strict=True) == config
            and Path(cfg["directory"]).resolve(strict=True) == folder / "native-config"
            and version_matches(proc["capabilities"], version, digest(executable))
            and type(proc["pid"]) is int and proc["pid"] > 0 and type(proc["returncode"]) is int
            and proc["engine_status"] == "unverified" and proc["engine_error"] is None
            and proc["returncode"] == 0 and proc["timed_out"] is False and not proc["diagnostics"]
            and Path(proc["cwd"]) == folder and proc["graphics"] is False and proc["launch_mode"] == "c"
            and proc["argv"] == [str(executable), f"c={cfile}", "-nographics"], "Unexpected comparison process")
    return files, folder, read, record, proc, cfile
