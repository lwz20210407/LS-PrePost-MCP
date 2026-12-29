"""A contact number is insufficient. Preserve the native side at every stage."""

from types import SimpleNamespace

import numpy as np
import pytest

from ls_prepost_mcp import native_binout_database as database
from ls_prepost_mcp import native_binout_xy as xy
from ls_prepost_mcp import native_rcforc_xy as rc
from ls_prepost_mcp import native_results
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.results import lasso_backend
from ls_prepost_mcp.service import Service

COLUMNS = ((2, 0), (2, 1))
TITLE = "Bolted Connection Type b".ljust(60)


@pytest.mark.parametrize("columns", [
    (), ((0, 1),), ((1, 2),), ((-2, 0),), ((2, -1),), ((2, False),), ((True, 0),),
    ((2, 0), (2, 0)), (("2", 0),), ((2, 1.0),), ((2,),), ([2, 0],),
    tuple((i + 1, 0) for i in range(1001)),
])
def test_invalid_contacts_are_rejected_before_writing_a_command(columns):
    with pytest.raises(ValueError):
        rc.Request("binout0000", "y_force", columns)


@pytest.mark.parametrize("owner, field", [
    ("binout0004", "y_force"), ("binout", "y_force"), ("binout0000", "x_force"),
    ("binout0000", "y_force ;"), ("binout0000", "x_moment\nexit"),
])
def test_only_qualified_inputs_generate_commands(owner, field):
    with pytest.raises(ValueError):
        rc.Request(owner, field, COLUMNS)


@pytest.mark.parametrize("version", ["4.10.0.1", "4.11.0.1", "4.12.0.1", "4.13.0.1"])
def test_xy_selection_excludes_other_versions_and_columns(tmp_path, version):
    plan = SimpleNamespace(file_version=version, owner=tmp_path / "binout0000")
    data = dict(database="rcforc", branch=None, component="y_force")
    assert rc.select(plan, data, COLUMNS) == rc.Request(plan.owner.name, "y_force", COLUMNS)
    for change in (dict(database="spcforc"), dict(branch="beam"), dict(component="x_force")):
        assert rc.select(plan, data | change, COLUMNS) is None
    plan.owner = tmp_path / "binout"
    assert rc.select(plan, data, COLUMNS) is None
    plan.owner = tmp_path / "binout0000"
    plan.file_version = "4.14.0.1"
    assert rc.select(plan, data, COLUMNS) is None


def test_nonmonotone_id_and_side_selection_keeps_the_full_order(tmp_path):
    request = rc.Request("binout0000", "y_force", ((9003, 1), (109, 0), (109, 1), (9003, 0)))
    request.write(tmp_path)
    assert 'rcforc 4 1 M-9003 S-109 M-109 S-9003 y_force ;' in (tmp_path / "commands.cfile").read_text()
    assert request.header == "Time,y_force @ Master-9003,y_force @ Slave-109,y_force @ Master-109,y_force @ Slave-9003,"


@pytest.mark.parametrize("component", ["y_force", "x_moment"])
@pytest.mark.parametrize("fault", [
    None, "bare_id", "expanded_label", "swapped_header", "wrong_side", "repeated_values", "reversed_values",
    "staged_id", "staged_side", "staged_width", "staged_fractional", "clock", "malformed", "extra", "edited",
])
def test_registered_rcforc_check_includes_both_sides_and_the_source_registry(tmp_path, monkeypatch, component, fault):
    directory = tmp_path / "inputs"
    directory.mkdir()
    owner = directory / "binout0000"
    owner.write_bytes(b"sole owner")
    source = directory / "binout0007"
    source.write_bytes(b"entry")
    exe = tmp_path / "not-executable"
    exe.touch()
    service = Service(Settings(tmp_path / "workspace", exe, (directory,)))
    monkeypatch.setattr(Settings, "native_executable", lambda _: exe)
    monkeypatch.setattr(database, "require_capability", lambda *_: {
        "file_version": "4.13.0.1", "version_source": "file_version_resource",
    })
    monkeypatch.setattr(database.mpp_shards, "catalog", lambda _: {"entries": {"rcforc": [owner.name]}})
    ids = [2, 33, 2, 33]
    sides = [1, 0, 0, 1]
    curve = dict(database="rcforc", branch=None, component=component, backend="lasso-python", shards=[owner.name],
                 repeated_times_dropped=0, ids=ids, entity_metadata={"side": sides}, time=[0.0, 0.5, 1.0],
                 values=[[0.0] * 4, [2.0, 8.0, -2.1, -8.1], [3.0, 9.0, -3.2, -9.2]])
    monkeypatch.setattr(lasso_backend, "binout_curves", lambda *_: curve)

    def metadata(path, name, keys):
        assert name == "rcforc" and path.name == owner.name and path.read_bytes() == owner.read_bytes()
        assert keys == ["title", "ids", "side"]
        recorded = np.array(ids, dtype=float if fault == "staged_fractional" else int)
        labels = np.array(sides)
        if fault == "staged_id":
            recorded[0] = 1
        if fault == "staged_side":
            labels[0] = 0
        if fault == "staged_width":
            labels = labels[:-1]
        return {"title": TITLE, "ids": recorded, "side": labels}

    monkeypatch.setattr(xy, "metadata", metadata)
    jobs = []

    def captured(executable, cfile, folder, *, timeout, graphics, operation):
        assert executable == exe and not graphics and operation == "verify_binout_database"
        assert (folder / owner.name).read_bytes() == owner.read_bytes() == (folder / "input_data").read_bytes()
        assert not (folder / source.name).exists() and not (folder / "database.scl").exists()
        assert f'binaski plot "binout0000" rcforc 2 1 M-2 S-2 {component} ;' in cfile.read_text()
        jobs.append(folder.name)
        header = f"Time,{component} @ Master-2,{component} @ Slave-2,"
        if fault == "bare_id":
            header = f"Time,{component} @ Slave-0,"
        if fault == "expanded_label":
            header = f"Time,{component} @ Slave-0,{component} @ Master-0,"
        if fault == "swapped_header":
            header = f"Time,{component} @ Slave-2,{component} @ Master-2,"
        if fault == "wrong_side":
            header = header.replace("Master", "Slave")
        rows = f"{TITLE},{component}\n{header}\n0,0,0,\n0.5,2,-2.1,\n1,3,-3.2,\n"
        if fault == "repeated_values":
            rows = rows.replace("-2.1", "2")
        if fault == "reversed_values":
            rows = rows.replace("2,-2.1", "-2.1,2")
        if fault == "clock":
            rows = rows.replace("0.5,", "0.6,")
        if fault == "malformed":
            rows = rows.replace("0,0,0,", "0,1e-999,0,")
        if fault == "extra":
            rows += "2,3,4,\n"
        if fault == "edited":
            cfile.write_text("exit\n")
        (folder / "database-native.csv").write_text(rows, encoding="ascii")
        return JobResult(operation=operation, job_id=folder.name, status="unverified", backend="mock")

    monkeypatch.setattr(native_results, "run_batch", captured)
    result = service.extract_database(
        str(source), "rcforc", component, "as_stored", entity_ids=[2], native_check=True,
    )
    assert len(jobs) == 1
    child = service.jobs.get(jobs[0])
    assert child["native_channel"] == "command_file"
    if fault:
        assert result["status"] == child["status"] == "failed"
        assert not result["artifacts"] and not child["artifacts"]
        assert "native_comparison" not in (result.get("data") or {})
    else:
        assert result["status"] == child["status"] == "succeeded", result.get("error")
        proof = result["data"]["native_comparison"]
        assert proof["symbol"] == f"rcforc/{component}" and proof["contact_columns"] == [[2, 1], [2, 0]]
        assert proof["native_method"] == "binaski plot" and proof["job_id"] == jobs[0]
        assert proof["series"] == 2 and proof["samples"] == 6 and proof["max_abs_error"] == 0
        assert result["data"]["stored_columns"] == [0, 2]
