"""Q12 opt-in binary replay. LSPP_Q12_HEART_BINOUT and LSPP_Q12_BOLT_BINOUT select the pinned source files."""

import asyncio
import csv
import hashlib
import json
import os
from pathlib import Path

import pytest

from examples.workflows.engineering_request import ROOT, call, connect
from ls_prepost_mcp.core.contracts import JobResult


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inputs(source, evidence):
    assert source.name == evidence["requested_file"]
    members = sorted(source.parent.glob("binout*"))
    assert all(p.is_file() and not p.is_symlink() for p in members)
    assert {p.name: digest(p) for p in members} == evidence["sha256"]
    return members


def verify(reply, work, prior, executable):
    result = JobResult.model_validate(reply)
    assert result.status == "succeeded", result.error
    assert result.data["passed"] is None and result.data["verdict"] == "metrics_only_no_thresholds"
    folder = work / "jobs" / result.job_id
    manifest = json.loads((folder / "job.json").read_bytes())
    assert manifest["result"] == reply
    assert json.loads((folder / "summary.json").read_bytes()) == result.data
    assert {Path(a.path).name for a in result.artifacts} == {"energy_balance.csv", "part_energy.csv", "summary.json"}
    for name in ("energy_balance.csv", "part_energy.csv"):
        assert digest(folder / name) == prior["artifacts"][name]
    proof, baseline = result.data["native_comparison"], prior["native"]
    assert proof["status"] == "verified_subset" and proof["sample_count"] == baseline["sample_count"]
    assert proof["branches"] == baseline["branches"] and proof["shard_owners"] == baseline["shard_owners"]
    job, = proof["jobs"]
    assert proof["executable_sha256"] == job["executable_sha256"] == digest(executable)
    assert manifest["native_jobs"] == [job["job_id"]]
    child = work / "jobs" / job["job_id"]
    process = json.loads((child / "job.json").read_bytes())["process"]
    assert process["returncode"] == 0 and not process["timed_out"] and not process["graphics"]
    assert not process["diagnostics"] and process["configuration"]["source_modified"] is False
    assert process["capabilities"]["file_version"] == proof["file_version"]
    native = child / "energy-native.csv"
    before, = baseline["jobs"]
    assert digest(native) == job["csv_sha256"] == before["csv_sha256"]
    assert digest(child / "input_data") == job["input_sha256"] == before["input_sha256"]
    with native.open(encoding="ascii", newline="") as stream:
        rows = csv.DictReader(stream)
        observed = set()
        for row in rows:
            key = (row["branch"], row["entity_id"], row["component"], int(row["state"]))
            assert key not in observed
            observed.add(key)
    assert len(observed) == job["samples"] == proof["sample_count"]
    return result.job_id, job["job_id"]


@pytest.mark.native
@pytest.mark.parametrize("case", ["heart", "bolt"])
def test_native_energy_for_stored_glstat_and_matsum_channels(pytestconfig, case):
    """One MCP request per pinned model. Each invokes exactly one headless child process."""
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Q12 native checks require explicit --run-native")
    key = f"LSPP_Q12_{case.upper()}_BINOUT"
    exe = pytestconfig.getoption("--native-executable")
    if not exe or not os.environ.get(key):
        unavailable = pytest.fail if pytestconfig.getoption("--native-strict") else pytest.skip
        unavailable(f"Supply --native-executable and {key}")
    executable = Path(exe).resolve(strict=True)
    profile = os.environ.get("LSPP_Q12_PROFILE", "compact")
    assert profile in {"compact", "full"}
    raw = (ROOT / "docs/decisions/evidence/q12-sliding-ratio/binary.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "d8da5bd8da289b59f40e3919adbd9da33c421383adaf7aae646e607672c7074a"
    previous = json.loads(raw)
    prior, = [row for row in previous["runs"] if row["case"] == case and row["profile"] == profile]
    source = Path(os.environ[key]).resolve(strict=True)
    record = previous["sources"][case]
    paths = inputs(source, record)
    work = pytestconfig._native_root / ("energy-" + case) / "work"
    work.mkdir(parents=True)
    for path in paths:
        with (work / path.name).open("xb") as out:
            out.write(path.read_bytes())
    staged = work / source.name
    inputs(staged, record)

    async def exercise():
        async with connect(work, profile, executable) as session:
            return await call(session, profile, "check_energy", path=str(staged), include_parts=True,
                              input_format="binout", native_check=True, units="as_stored", time_units="as_stored")

    reply = asyncio.run(exercise())
    host, child = verify(reply, work, prior, executable)
    assert host != child and inputs(source, record) == paths
    inputs(staged, record)
    assert {p.name for p in (work / "jobs").iterdir() if p.is_dir()} == {host, child}
