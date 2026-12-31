"""Check single-file GLSTAT/MATSUM using physical LSDA inputs and a non-executable native stand-in."""

import csv

import pytest

from ls_prepost_mcp import native_binout_database, native_results
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service


@pytest.fixture
def one_owner(tmp_path, monkeypatch):
    pytest.importorskip("lasso.dyna")
    from tests.test_results_target_tools import _shard

    exe = tmp_path / "stand-in"
    exe.write_bytes(b"non-executable test fixture")
    source = tmp_path / "binout"
    client = Service(Settings(tmp_path / "work", exe, (tmp_path,)))
    monkeypatch.setattr(Settings, "native_executable", lambda self: exe)
    monkeypatch.setattr(native_binout_database, "require_capability", lambda *_: {
        "version_source": "file_version_resource", "file_version": "4.13.0.1",
    })
    checked = []

    def invoke(domain, quantity, *, alter=None):
        times = [0., 1.e-8, 1.]
        ids = [8, 31] if domain == "part" else None
        database = "matsum" if ids else "glstat"
        _shard(source, database, times, ids=ids, component=quantity)

        def capture(binary, command, directory, *, timeout, graphics, operation):
            assert binary == exe and operation == "verify_binout_database" and not graphics
            assert (directory / "input_data").read_bytes() == source.read_bytes()
            checked.append((directory / "database.scl").read_text(encoding="utf8"))
            rows = [["entity_id", "side", "state", "time", "value"]]
            for j, uid in enumerate(ids or [0], 1):
                rows.extend([uid, -1, n, t, t * j] for n, t in enumerate(times, 1))
            if alter is not None:
                alter(rows)
            with (directory / "database-native.csv").open("w", newline="", encoding="utf8") as stream:
                csv.writer(stream).writerows(rows)
            return JobResult(operation=operation, backend="mock", status="unverified", job_id=directory.name)

        monkeypatch.setattr(native_results, "run_batch", capture)
        result = client.extract_history(
            str(source), domain, quantity, [31, 8] if ids else None, units="model_units", time_units="ms",
            source_kind="binout", native_check=True,
        )
        assert client.jobs.get(result["job_id"])["result"] == result
        return result

    return invoke, checked, client


@pytest.mark.parametrize("domain, quantity, symbol", [
    ("part", "x_momentum", "BINOUT_MATSUM_MOMENTUM_X"),
    ("part", "kinetic_energy", "BINOUT_MATSUM_KINETIC_ENERGY"),
    ("global", "sliding_interface_energy", "BINOUT_GLSTAT_SLIDING_INTERFACE_ENERGY"),
    ("global", "total_energy", "BINOUT_GLSTAT_TOTAL_ENERGY"),
])
def test_single_owner_history_compares_all_requested_ids_in_one_guarded_job(one_owner, domain, quantity, symbol):
    invoke, checked, service = one_owner
    result = invoke(domain, quantity)
    assert result["status"] == "succeeded", result["error"]
    comparison = result["data"]["native_comparison"]
    script, = checked
    assert script.count("unwritten_or_unstable_array") >= 2
    assert script.count("SCLBinoutReadFloatArray(") == 2 * script.count("unwritten_or_unstable_array")
    assert comparison["owner"] == "binout" and comparison["symbol"] == symbol
    assert set(comparison["family_sha256"]) == {"binout"} and symbol in script
    assert comparison["native_sampling"] is None
    assert comparison["curves"] == (2 if domain == "part" else 1)
    assert comparison["samples"] == comparison["curves"] * 3
    assert comparison["max_absolute_error"] == comparison["max_time_absolute_error"] == 0
    assert [a["metadata"]["entity_id"] for a in result["artifacts"]] == ([31, 8] if domain == "part" else [None])
    database = service.jobs.get(comparison["database_job_id"])
    assert comparison["job_ids"] == [database["native_job"]]
    assert service.jobs.get(database["native_job"])["action"] == "verify_binout_database"


@pytest.mark.parametrize("column, bad, reason", [
    (3, 5.e-7, "strictly ordered"), (3, 5.e-9, "time axis differs"), (4, 0.1, "value differs"),
])
def test_single_owner_native_mismatch_is_not_published(one_owner, column, bad, reason):
    invoke, checked, _ = one_owner
    result = invoke("global", "kinetic_energy", alter=lambda rows: rows[1].__setitem__(column, bad))
    assert len(checked) == 1 and result["status"] == "failed" and not result["artifacts"]
    assert reason in result["error"]["message"]


def test_single_owner_rejects_a_column_without_a_native_mapping_before_process(one_owner):
    invoke, checked, _ = one_owner
    result = invoke("part", "non_native_variable")
    assert result["status"] == "failed" and not result["artifacts"] and not checked
    assert "no supported native comparison" in result["error"]["message"]
