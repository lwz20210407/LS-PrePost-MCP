"""Check the initial field table before any filtering or normalization."""
from io import StringIO

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.native_field_table import read_native_fields
from ls_prepost_mcp.native_results import native_fields
from ls_prepost_mcp.service import Service


@pytest.mark.parametrize("header,row", [
    ("state,time,entity_id,stress_x", "1,0,42,1e-999"),
    ("state,time,entity_id,stress_x", "1,0,42,0,9"),
    ("state,time,entity_id,stress_x", "1,0,42"),
    ("state,time,entity_id,stress_x", "1,0,4_2,0"),
    ("state,time,entity_id,stress_x", "1,０,42,0"),
    ("state,time,entity_id,stress_x", "1,0,42,Inf"),
    ("state,time,entity_id,stress_x,stress_x", "1,0,42,99,0"),
    ("time,entity_id,stress_x", "0,42,0"),
])
def test_malformed_native_table_cannot_be_normalized(tmp_path, monkeypatch, header, row):
    source = tmp_path / "d3plot"
    source.write_bytes(b"field fixture")
    exe = tmp_path / "mock.exe"
    exe.touch()
    service = Service(Settings(tmp_path / "work", exe, allowed_roots=(tmp_path,)))

    def execute(executable, command, directory, **kwargs):
        (directory / "native.csv").write_text(f"{header}\n{row}\n", encoding="utf8")
        return JobResult(operation=kwargs["operation"], job_id=directory.name, status="unverified",
                         data=dict(returncode=0, timed_out=False))

    monkeypatch.setattr("ls_prepost_mcp.native_results.run_batch", execute)
    result = native_fields(service.settings, service.jobs, source, "solid", [42], [1], ["stress_x"], "mid", "MPa")
    assert result["status"] == "failed" and result["error"]
    assert not (service.jobs.root / result["job_id"] / "results.csv").exists()
    assert source.read_bytes() == b"field fixture"


def test_allow_permuted_columns_preserving_original_signed_zero_and_subnormal_text():
    table = StringIO("entity_id,time,state,stress_x,stress_y\n17,-0.0E-999,2,-5e-324,0.\n")
    assert read_native_fields(table, ["stress_x", "stress_y"]) == [
        dict(state="2", entity_id="17", time="-0.0E-999", stress_x="-5e-324", stress_y="0.")
    ]
