"""Q12 companion selection through the service and both MCP tool profiles."""

import asyncio
import csv
import json
from pathlib import Path

import pytest

from examples.workflows.engineering_request import call, connect
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.results import energy_readers
from ls_prepost_mcp.service import Service
from tests.test_energy_tools import ascii_case


@pytest.mark.parametrize("bad", ["", "  ", "\t", 0, False])
def test_invalid_explicit_matsum_cannot_read_a_sibling_or_create_a_job(tmp_path, bad, monkeypatch):
    source = ascii_case(tmp_path)
    service = Service(Settings(tmp_path / "workspace", allowed_roots=(tmp_path,)))

    def unexpected(*args, **kwargs):
        pytest.fail("An invalid MATSUM path reached a reader")

    monkeypatch.setattr(energy_readers, "read_ascii_glstat", unexpected)
    monkeypatch.setattr(energy_readers, "read_ascii_matsum", unexpected)
    reply = JobResult.model_validate(service.check_energy(str(source), "J", matsum_path=bad))
    assert reply.status == "failed" and "matsum_path" in reply.error["message"]
    assert not reply.artifacts and not reply.job_id and not service.jobs.root.exists()


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_stdio_energy_distinguishes_omitted_blank_and_explicit_part_sources(tmp_path, profile):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    fixtures = Path(__file__).parent / "l3/fixtures"
    source, sibling, explicit = workspace / "glstat", workspace / "matsum", workspace / "chosen part.txt"
    source.write_bytes((fixtures / "glstat").read_bytes())
    sibling.write_bytes((fixtures / "matsum").read_bytes())
    explicit.write_bytes(sibling.read_bytes().replace(b"mat.#= 90", b"mat.#= 72"))
    original = {p: p.read_bytes() for p in (source, sibling, explicit)}
    jobs = workspace / "jobs"

    async def run():
        async with connect(workspace, profile) as session:
            async def check(**options):
                return JobResult.model_validate(await call(
                    session, profile, "check_energy", path=str(source), units="as_stored", **options
                ))

            for invalid in ("", " \t"):
                bad = await check(matsum_path=invalid)
                assert bad.status == "failed" and "matsum_path" in bad.error["message"]
                assert bad.job_id is None and not bad.artifacts and not list(jobs.glob("*/job.json"))
            for options, pid in [({}, "90"), ({"matsum_path": str(explicit)}, "72")]:
                result = await check(**options)
                assert result.status == "succeeded" and result.data["passed"] is None
                assert result.data["verdict"] == "metrics_only_no_thresholds"
                assert set(result.data["parts"]) == {"10", pid}
                folder = jobs / result.job_id
                metadata = json.loads((folder / "job.json").read_bytes())
                assert metadata["result"]["job_id"] == result.job_id and not metadata.get("native_jobs")
                with (folder / "part_energy.csv").open(encoding="utf8", newline="") as stream:
                    rows = list(csv.DictReader(stream))
                assert len(rows) == 6 and {row["part_id"] for row in rows} == {"10", pid}
                assert json.loads((folder / "summary.json").read_bytes()) == result.data
            assert len(list(jobs.glob("*/job.json"))) == 2

    asyncio.run(run())
    assert all(p.read_bytes() == raw for p, raw in original.items())
