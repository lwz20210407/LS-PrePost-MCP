"""The XY verifier accepts only the recorded SPCFORC axis and literal node IDs."""

import numpy as np
import pytest

from ls_prepost_mcp.native_spcforc_xy import Request, read_xy

TITLE = "Bolted Connection Type b".ljust(60)
NODES = (100062, 100093)
FORCE = Request("binout0000", "x_force", NODES)
MOMENT = Request("binout", "x_moment", NODES)


def table(request, component=None):
    return (
        f"{TITLE},{component or request.component}\n{request.header}\n"
        "   0.0,  0.0e-999,  0.0,\n"
        "   0.1,  1.0,  -5e-324,\n"
        "   0.2,  0.3,  -2.0,\n"
    )


@pytest.mark.parametrize(("request_xy", "marker"), [(FORCE, "T"), (MOMENT, "R")])
def test_labeled_spcforc_rows_preserve_native_precision(tmp_path, request_xy, marker):
    path = tmp_path / "database-native.csv"
    request_xy.write(tmp_path)
    command = (tmp_path / "commands.cfile").read_text()
    assert f'binaski plot "{request_xy.owner}" spcforc 2 1 100062 100093 {request_xy.component} ;' in command
    assert f"{request_xy.component} @ {marker}-100062," in request_xy.header
    path.write_text(table(request_xy), encoding="ascii", newline="\r\n")
    time, data = read_xy(path, request_xy, TITLE, 3)
    np.testing.assert_array_equal(time, [[0, 0.1, 0.2]] * 2)
    np.testing.assert_array_equal(data, [[0, 1, 0.3], [0, -5e-324, -2]])


@pytest.mark.parametrize(("a", "b"), [
    ("Bolted", "BOLTED"),
    (",x_force\n", ",x_moment\n"),
    ("Time,", "time,"),
    ("Time,", "Time,Time,"),
    ("T-100062", "R-100062"),
    ("T-100062", "T-100093"),
    ("T-100093", "T-0100093"),
    ("T-100093", "100093"),
    ("T-100093,", "T-100093"),
    ("T-100093,", "T-100093, "),
    ("T-100062,x_force @ T-100093", "T-100093,x_force @ T-100062"),
    ("x_force @", "y_force @"),
    ("0.1,", "0,"),
    ("0.1,", "NaN,"),
    ("-5e-324", "-1e-999"),
    ("-5e-324", "1_0"),
    ("-5e-324", "inf"),
    ("-5e-324", "1e+999"),
    ("-5e-324", "-5e-324,0"),
    ("-5e-324,", "-5e-324"),
    ("-5e-324,", "-5e-324,\n"),
    ("-2.0,\n", "-2.0,\n0.3,1,2,\n"),
    ("-2.0,\n", "-2.0,\n\n"),
])
def test_refuse_unverified_spcforc_identity_time_and_values(tmp_path, a, b):
    path = tmp_path / "database-native.csv"
    before = table(FORCE)
    assert a in before
    path.write_text(before.replace(a, b, 1), encoding="ascii")
    with pytest.raises(ValueError):
        read_xy(path, FORCE, TITLE, 3)


@pytest.mark.parametrize(("name", "field", "ids"), [
    ("input_data", "x_force", NODES),
    ('binout"\nexit', "x_force", NODES),
    ("binout", "x_force ;", NODES),
    ("binout", "x_force", ()),
    ("binout", "x_force", (1, 1)),
    ("binout", "x_force", (0,)),
    ("binout", "x_force", (True,)),
    ("binout", "x_force", ("7",)),
    ("binout", "x_moment", (2_000_000_001,)),
])
def test_request_payload_is_typed_and_closed(name, field, ids):
    with pytest.raises(ValueError):
        Request(name, field, ids)


@pytest.mark.parametrize(("component", "prefix", "axis"), [
    ("x_force", "T", "force_ids"), ("x_moment", "R", "moment_ids"),
])
@pytest.mark.parametrize("fault", [
    None, "axis", "swapped", "clock", "value", "repeated", "columns", "changed", "extra_input", "commands",
])
def test_native_spcforc_dispatch_verifies_the_entire_child_before_release(tmp_path, monkeypatch,
                                                                       component, prefix, axis, fault):
    from ls_prepost_mcp import native_binout_database as binary
    from ls_prepost_mcp import native_results, native_spcforc_xy
    from ls_prepost_mcp.config import Settings
    from ls_prepost_mcp.core.contracts import JobResult
    from ls_prepost_mcp.domain.results import lasso_backend
    from ls_prepost_mcp.service import Service

    directory = tmp_path / "inputs"
    directory.mkdir()
    owner = directory / "binout0000"
    owner.write_bytes(b"only staged database owner")
    source = directory / "binout0007"
    source.write_bytes(b"entry shard")
    exe = tmp_path / "fake"
    exe.touch()
    service = Service(Settings(tmp_path / "workspace", exe, (directory,)))
    monkeypatch.setattr(Settings, "native_executable", lambda _: exe)
    monkeypatch.setattr(binary, "require_capability", lambda *_: {
        "file_version": "4.13.0.1", "version_source": "file_version_resource",
    })
    monkeypatch.setattr(binary.mpp_shards, "catalog", lambda _: {"entries": {"spcforc": [owner.name]}})
    monkeypatch.setattr(native_spcforc_xy, "title", lambda _: TITLE)
    registry = {"force_ids": [11, 22], "moment_ids": [33, 44]}
    first, second = registry[axis]
    curve = dict(database="spcforc", branch=None, component=component, backend="lasso-python",
                 shards=[owner.name], repeated_times_dropped=0, ids=None, entity_metadata=registry,
                 time=[0.0, 0.5, 1.0], values=[[0.0, 0.0], [2.0, -2.0], [3.0, -3.0]])
    monkeypatch.setattr(lasso_backend, "binout_curves", lambda *_: curve)
    jobs = []

    def captured(executable, cfile, folder, *, timeout, graphics, operation):
        assert executable == exe and not graphics and operation == "verify_binout_database"
        assert (folder / owner.name).read_bytes() == owner.read_bytes() == (folder / "input_data").read_bytes()
        assert not (folder / source.name).exists() and not (folder / "database.scl").exists()
        assert f'binaski plot "binout0000" spcforc 2 1 {second} {first} {component} ;' in cfile.read_text()
        jobs.append(folder.name)
        if fault == "changed":
            (folder / owner.name).write_bytes(b"changed input")
        if fault == "extra_input":
            (folder / source.name).touch()
        if fault == "commands":
            cfile.write_text("exit\n")
        marker = "?" if fault == "axis" else prefix
        selected = (first, second) if fault == "swapped" else (second, first)
        header = "".join(f"{component} @ {marker}-{uid}," for uid in selected)
        rows = f"{TITLE},{component}\nTime,{header}\n0,0,0,\n0.5,-2,2,\n1,-3,3,\n"
        if fault == "clock":
            rows = rows.replace("0.5,", "0.6,")
        if fault == "value":
            rows = rows.replace("-3,3,", "-3,2,")
        if fault == "repeated":
            rows = rows.replace("-2,2,", "-2,-2,")
        if fault == "columns":
            rows = rows.replace("0,0,0,", "0,0,0,0,")
        (folder / "database-native.csv").write_text(rows, encoding="ascii")
        return JobResult(operation=operation, job_id=folder.name, status="unverified", backend="mock")

    monkeypatch.setattr(native_results, "run_batch", captured)
    result = service.extract_database(
        str(source), "spcforc", component, "as_stored", entity_ids=[second, first], native_check=True,
    )
    assert len(jobs) == 1
    child = service.jobs.get(jobs[0])
    assert child["native_channel"] == "command_file"
    if fault:
        assert result["status"] == child["status"] == "failed"
        assert not result["artifacts"] and not child["artifacts"]
        assert "native_comparison" not in (result.get("data") or {})
    else:
        assert result["status"] == child["status"] == "succeeded"
        proof = result["data"]["native_comparison"]
        assert proof["symbol"] == f"spcforc/{component}" and proof["node_registry"] == axis
        assert proof["native_method"] == "binaski plot" and proof["job_id"] == jobs[0]
        assert proof["series"] == 2 and proof["samples"] == 6 and proof["max_abs_error"] == 0
        assert result["data"]["ids"] == [second, first]


@pytest.mark.parametrize("version", ["4.10.0.1", "4.11.0.1", "4.12.0.1", "4.13.0.1"])
def test_choose_xy_only_for_the_qualified_spcforc_axes(tmp_path, version):
    from types import SimpleNamespace

    from ls_prepost_mcp.native_spcforc_xy import select

    plan = SimpleNamespace(file_version=version, owner=tmp_path / "binout0000")
    data = dict(database="spcforc", branch=None, component="x_force", ids=list(NODES), stored_columns=[1, 0],
                entity_metadata=dict(force_ids=list(reversed(NODES)), entity_id_source="force_ids"))
    assert select(plan, data) == FORCE
    for changed in (
        {"database": "rcforc"}, {"database": "elout", "branch": "beam"},
        {"component": "y_force"}, {"component": "z_moment"}, {"branch": "other"},
    ):
        assert select(plan, data | changed) is None
    for changed in ({"stored_columns": [0, 1]}, {"stored_columns": [-1, 0]}, {"component": "x_moment"}):
        with pytest.raises(ValueError, match="registry"):
            select(plan, data | changed)
    for other in ("4.14.0.1", "4.13", "4.12.0.2", None):
        assert select(SimpleNamespace(file_version=other, owner=plan.owner), data) is None
