"""Explicit export routing, independent hand-written values and fail-closed boundaries."""
import asyncio
import builtins
import csv
import hashlib
import inspect
import json
import os
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service

HEADER = (
    "time,90 X-coord,90 Y-coord,90 Z-coord,90 X-displ,90 Y-displ,90 Z-displ,"
    "90 Xrot-displ,90 Yrot-displ,90 Zrot-displ,90 Res. Displ,90 Res. Rot-displ,"
    "90 X-vel,90 Y-vel,90 Z-vel,90 Xrot-vel,90 Yrot-vel,90 Zrot-vel,90 Res. Vel,"
    "90 Res. Rot-vel,90 X-accel,90 Y-accel,90 Z-accel,90 X-rot-accel,90 Y-rot-accel,"
    "90 Z-rot-accel,90 Res. Accel,90 Res. Rot-Accel"
)
FIRST = "0,1,-2,0,4,-5,6,-7,8,-9,110,-111,12,-13,14,-15,16,-17,118,-119,20,-21,22,-23,24,-25,126,-127"
SECOND = ("0,101,-102,103,-104,0,-106,107,-108,109,-210,211,-112,113,-114,115,-116,117,"
          "-218,219,-120,121,-122,123,-124,125,-226,227")
TEXT = HEADER + "\n" + FIRST + "\n" + SECOND + "\n"
# Literal oracle, deliberately independent of production COMPONENTS and parser.
EXPECTED = [
    ("x_coordinate", [1., 101.]), ("y_coordinate", [-2., -102.]), ("z_coordinate", [0., 103.]),
    ("x_displacement", [4., -104.]), ("y_displacement", [-5., 0.]), ("z_displacement", [6., -106.]),
    ("x_rotation_displacement", [-7., 107.]), ("y_rotation_displacement", [8., -108.]),
    ("z_rotation_displacement", [-9., 109.]), ("resultant_displacement", [110., -210.]),
    ("resultant_rotation_displacement", [-111., 211.]), ("x_velocity", [12., -112.]),
    ("y_velocity", [-13., 113.]), ("z_velocity", [14., -114.]), ("x_rotation_velocity", [-15., 115.]),
    ("y_rotation_velocity", [16., -116.]), ("z_rotation_velocity", [-17., 117.]),
    ("resultant_velocity", [118., -218.]), ("resultant_rotation_velocity", [-119., 219.]),
    ("x_acceleration", [20., -120.]), ("y_acceleration", [-21., 121.]), ("z_acceleration", [22., -122.]),
    ("x_rotation_acceleration", [-23., 123.]), ("y_rotation_acceleration", [24., -124.]),
    ("z_rotation_acceleration", [-25., 125.]), ("resultant_acceleration", [126., -226.]),
    ("resultant_rotation_acceleration", [-127., 227.]),
]


def write_source(tmp_path, name="arbitrary.export", *, titled=False):
    source = tmp_path / name
    text = "unmapped export title\n" + "".join(line + ",\n" for line in TEXT.splitlines()) if titled else TEXT
    source.write_bytes(text.encode("utf-8"))
    return source


def extract(service, source, component="x_displacement", **options):
    return service.extract_database(str(source), "rbdout", component, "caller_length_or_angle_units",
                                    time_units="caller_time", source_kind="lspp_csv_export", **options)


@pytest.mark.parametrize("component,expected", EXPECTED)
@pytest.mark.parametrize("titled", [False, True])
def test_explicit_export_all_columns_keep_literal_values_and_unknown_identity(tmp_path, component, expected, titled):
    source = write_source(tmp_path, titled=titled)
    original = source.read_bytes()
    result = extract(Service(Settings(tmp_path)), source, component)
    JobResult.model_validate(json.loads(json.dumps(result)), strict=False)
    assert result["status"] == "succeeded", result["error"]
    assert result["backend"] == result["data"]["backend"] == "ls-prepost-csv-export"
    data = result["data"]
    assert data["source_kind"] == "lspp_csv_export" and data["source_format"] == "rbdout"
    assert data["ids"] is None and data["stored_columns"] is None and data["entity_count"] == 0
    assert data["repeated_times_dropped"] == 0 and data["duplicate_time_count"] == 1
    assert data["row_count"] == data["state_count"] == 2 and not data["shards"]
    assert data["units"] == "caller_length_or_angle_units" and data["time_units"] == "caller_time"
    meta = data["entity_metadata"]
    assert meta["printed_export_entity_token"] == "90" and meta["id_mapping"] == "mapping_unknown"
    assert meta["entity_kind"] == "unknown" and meta["deletion_validity"] == "unknown"
    assert meta["validity"] == "raw_unmasked" and meta["alive_mask_available"] is False
    assert "unknown" in meta["angular_units"] and "unknown" in meta["frame"]
    assert meta["sample_indices_1based"] == [1, 2]
    assert meta["source_data_line_numbers"] == ([3, 4] if titled else [2, 3])
    assert meta["resultants"] == "independent stored columns; no norm calculation"
    assert all(key not in meta for key in ("node_ids", "part_ids", "coordinate_system_ids"))
    assert len(data["source_column_names"]["all_values"]) == 27
    assert all(isinstance(value, str) for value in data["source_column_names"]["all_values"])
    artifact = result["artifacts"][0]
    assert artifact["verification"] == "verified"
    output = Path(artifact["path"])
    assert hashlib.sha256(output.read_bytes()).hexdigest() == artifact["sha256"]
    with output.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.reader(stream))
    assert rows[0] == ["time", component]
    assert [[float(value) for value in row] for row in rows[1:]] == [[0., value] for value in expected]
    digest = hashlib.sha256(original).hexdigest()
    assert data["source_sha256"] == digest and source.read_bytes() == original
    manifest = json.loads((output.parent / "job.json").read_text(encoding="utf-8"))
    assert manifest["inputs"] == [{"path": str(source), "sha256": digest}]
    assert manifest["parameters"]["source_kind"] == "lspp_csv_export"
    assert len(result["warnings"]) == 3


@pytest.mark.parametrize("name", ["binout", "spcforc", "glstat", "unrelated.dat"])
def test_explicit_export_never_routes_by_filename_or_reads_siblings(tmp_path, monkeypatch, name):
    from ls_prepost_mcp.domain.results import ascii_glstat, ascii_spcforc, lasso_backend

    def forbidden(*args, **kwargs):
        pytest.fail("Explicit CSV export must not invoke another backend or native execution")

    monkeypatch.setattr(lasso_backend, "binout_curves", forbidden)
    monkeypatch.setattr(ascii_glstat, "read", forbidden)
    monkeypatch.setattr(ascii_spcforc, "read", forbidden)
    monkeypatch.setattr(Service, "_native", forbidden)
    source = write_source(tmp_path, name)
    result = extract(Service(Settings(tmp_path)), source)
    assert result["status"] == "succeeded", result["error"]
    assert result["backend"] == "ls-prepost-csv-export"


@pytest.mark.parametrize("options,word", [({"entity_ids": [90]}, "mapping"), ({"entity_ids": []}, "mapping"),
    ({"native_check": True}, "native_check"), ({"native_check": "false"}, "true or false"),
    ({"branch": "translation"}, "branch"), ({"shard": "binout0000"}, "shard")])
def test_export_invalid_modes_reject_before_job_or_input_access(tmp_path, monkeypatch, options, word):
    service = Service(Settings(tmp_path))

    def forbidden(*args, **kwargs):
        pytest.fail("Unsupported modes must fail before jobs, input or native execution")

    monkeypatch.setattr(service.jobs, "create", forbidden)
    monkeypatch.setattr(Settings, "input_path", forbidden)
    monkeypatch.setattr(Service, "_native", forbidden)
    result = extract(service, tmp_path / "missing", **options)
    assert result["status"] == "failed" and result["job_id"] is None and not result["artifacts"]
    assert word in result["error"]["message"] and result["backend"] == "ls-prepost-csv-export"


@pytest.mark.parametrize("database,component", [("glstat", "x_displacement"), ("rbdout", "x_force")])
def test_export_requires_explicit_family_and_component_before_job(tmp_path, monkeypatch, database, component):
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service.jobs, "create", lambda *a, **kw: pytest.fail("must reject before job"))
    result = service.extract_database("not-read", database, component, "units", source_kind="lspp_csv_export")
    assert result["status"] == "failed" and result["job_id"] is None and not result["artifacts"]


@pytest.mark.parametrize("kind", ["csv", "rbdout", "ascii", "", True])
def test_unknown_source_kind_fails_before_job(tmp_path, monkeypatch, kind):
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service.jobs, "create", lambda *a, **kw: pytest.fail("must reject before job"))
    result = service.extract_database("not-read", "rbdout", "x_displacement", "units", source_kind=kind)
    assert result["status"] == "failed" and "source_kind" in result["error"]["message"]
    assert result["job_id"] is None and not result["artifacts"]


def test_csv_extension_without_explicit_source_kind_is_not_admitted(tmp_path):
    source = write_source(tmp_path, "rbdout.csv")
    result = Service(Settings(tmp_path)).extract_database(str(source), "rbdout", "x_displacement", "units")
    assert result["status"] == "failed" and result["job_id"] is None and not result["artifacts"]


def test_export_outside_allowed_root_is_refused_before_job(tmp_path, monkeypatch):
    source = write_source(tmp_path)
    workspace = tmp_path / "allowed"
    service = Service(Settings(workspace))
    monkeypatch.setattr(service.jobs, "create", lambda *a, **kw: pytest.fail("must reject before job"))
    result = extract(service, source)
    assert result["status"] == "failed" and "allowed roots" in result["error"]["message"]
    assert result["job_id"] is None and not result["artifacts"]


def test_malformed_export_is_recorded_as_failure_without_verified_artifact(tmp_path):
    source = write_source(tmp_path)
    source.write_text(TEXT.replace("90 X-coord", "90 unsupported"), encoding="utf-8")
    result = extract(Service(Settings(tmp_path)), source)
    assert result["status"] == "failed" and result["job_id"] and not result["artifacts"]
    assert result["backend"] == "ls-prepost-csv-export"
    manifest = json.loads((tmp_path / "jobs" / result["job_id"] / "job.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "failed" and not manifest["result"]["artifacts"]


def test_export_changed_during_read_is_not_verified(tmp_path, monkeypatch):
    from ls_prepost_mcp.domain.results import lspp_rbdout_csv

    source = write_source(tmp_path)
    original = lspp_rbdout_csv.read

    def changed(path, component):
        result = original(path, component)
        path.write_bytes(path.read_bytes() + b"changed")
        return result

    monkeypatch.setattr(lspp_rbdout_csv, "read", changed)
    result = extract(Service(Settings(tmp_path)), source)
    assert result["status"] == "failed" and "source changed" in result["error"]["message"]
    assert not result["artifacts"] and result["backend"] == "ls-prepost-csv-export"


def test_export_bound_applies_to_pre_read_hash_and_parser(tmp_path, monkeypatch):
    from ls_prepost_mcp.domain.results import lspp_rbdout_csv

    source = write_source(tmp_path)
    monkeypatch.setattr(lspp_rbdout_csv, "MAX_BYTES", 8)
    monkeypatch.setattr(lspp_rbdout_csv, "read", lambda *a: pytest.fail("reject oversized input before parsing"))
    result = extract(Service(Settings(tmp_path)), source)
    assert result["status"] == "failed" and "256 MiB" in result["error"]["message"]
    assert not result["artifacts"]


@pytest.mark.parametrize("grow_on_hash", [1, 2])
def test_export_growth_is_bounded_during_both_hash_passes(tmp_path, monkeypatch, grow_on_hash):
    import ls_prepost_mcp.results_target_tools as module
    from ls_prepost_mcp.domain.results import lspp_rbdout_csv

    source = write_source(tmp_path)
    limit = source.stat().st_size + 3
    monkeypatch.setattr(lspp_rbdout_csv, "MAX_BYTES", limit)
    original_hash = module._sha256
    counts = []

    def grow(path, *, max_bytes=None):
        counts.append(max_bytes)
        if len(counts) == grow_on_hash:
            path.write_bytes(path.read_bytes() + b"123456789")
        return original_hash(path, max_bytes=max_bytes)

    monkeypatch.setattr(module, "_sha256", grow)
    result = extract(Service(Settings(tmp_path)), source)
    assert result["status"] == "failed" and "bound while hashing" in result["error"]["message"]
    assert result["backend"] == "ls-prepost-csv-export" and not result["artifacts"]
    assert counts == [limit] * grow_on_hash


def test_export_parameter_is_optional_and_appended_to_existing_signature():
    signature = inspect.signature(Service.extract_database)
    assert list(signature.parameters) == ["self", "path", "database", "component", "units", "branch", "shard",
                                          "entity_ids", "time_units", "native_check", "source_kind"]
    assert signature.parameters["source_kind"].default is None
    assert signature.parameters["native_check"].default is False
    assert signature.parameters["time_units"].default == "time"


def test_explicit_none_keeps_original_default_route_and_manifest(tmp_path):
    # Existing ASCII behavior is tested comprehensively in its own suite; here
    # use its unchanged path rejection to compare optional-None admission only.
    source = write_source(tmp_path, "rbdout.csv")
    service = Service(Settings(tmp_path))
    omitted = service.extract_database(str(source), "rbdout", "x_displacement", "units")
    explicit = service.extract_database(str(source), "rbdout", "x_displacement", "units", source_kind=None)
    assert explicit == omitted and explicit["status"] == "failed" and explicit["job_id"] is None


def test_export_needs_no_optional_reader_or_native_sdk(tmp_path, monkeypatch):
    original_import = builtins.__import__

    def no_sdk(name, *args, **kwargs):
        if name.split(".")[0] in {"lasso", "ansys"}:
            pytest.fail("Export reader must not load an optional SDK")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_sdk)
    result = extract(Service(Settings(tmp_path)), write_source(tmp_path))
    assert result["status"] == "succeeded", result["error"]


def test_generic_scalar_does_not_accept_unidentified_matrix():
    with pytest.raises(ValueError, match="not a scalar time series"):
        Service._columns(None, [[1.], [2.]], None, "stored_component", {})


HOST_ONLY_SERVER = '''\
import builtins
import os
import subprocess
from pathlib import Path

original_import = builtins.__import__
def no_sdk(name, *args, **kwargs):
    if name.split(".")[0] in {"lasso", "ansys"}:
        raise ImportError("optional SDK unavailable in export-only protocol test")
    return original_import(name, *args, **kwargs)
builtins.__import__ = no_sdk

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.server import main

def forbidden(*args, **kwargs):
    Path(os.environ["Q06_NATIVE_ATTEMPT"]).write_text("native/process launch attempted", encoding="utf-8")
    raise AssertionError("RBDOUT CSV export must not invoke native execution")

Settings.native_executable = forbidden
subprocess.Popen = forbidden
main()
'''


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_explicit_export_schema_and_csv_cross_real_mcp_stdio(tmp_path, profile):
    root = Path(__file__).resolve().parents[1]
    source = write_source(tmp_path, titled=True)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    launcher = tmp_path / "host_only_server.py"
    launcher.write_text(HOST_ONLY_SERVER, encoding="utf-8")
    native_attempt = tmp_path / "native-attempt.txt"
    workspace = tmp_path / "workspace"

    def decoded(result):
        assert not result.isError, result.model_dump(mode="json")
        if result.structuredContent is not None:
            return result.structuredContent
        return json.loads(next(block.text for block in result.content if block.type == "text"))

    async def scenario():
        environment = dict(os.environ, PYTHONPATH=os.pathsep.join((str(root / "src"), str(root))),
                           PYTHONDONTWRITEBYTECODE="1", LSPP_WORKSPACE=str(workspace),
                           LSPP_ALLOWED_ROOTS=str(tmp_path), LSPP_TOOL_PROFILE=profile,
                           Q06_NATIVE_ATTEMPT=str(native_attempt))
        for key in ("LSPP_EXECUTABLE", "LSPP_EXECUTABLES", "LSPP_ENGINE_EXECUTABLE"):
            environment.pop(key, None)
        config = StdioServerParameters(command=sys.executable, args=["-B", str(launcher)],
                                       cwd=str(tmp_path), env=environment)
        async with stdio_client(config) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                catalog = {tool.name: tool for tool in (await session.list_tools()).tools}
                if profile == "full":
                    schema = catalog["extract_database"].inputSchema
                else:
                    schema = decoded(await session.call_tool("lspp_describe_operation", {
                        "operation": "extract_database"}))["input_schema"]
                field = schema["properties"]["source_kind"]
                assert field["default"] is None
                assert {item["type"] for item in field["anyOf"]} == {"string", "null"}
                assert "source_kind" not in schema.get("required", [])

                async def call(arguments):
                    if profile == "full":
                        return decoded(await session.call_tool("extract_database", arguments))
                    return decoded(await session.call_tool("lspp_run_operation", {
                        "operation": "extract_database", "execution": "direct", "arguments": arguments}))

                arguments = dict(path=str(source), database="rbdout", component="resultant_rotation_displacement",
                                 units="caller_angle_units", time_units="caller_time", source_kind="lspp_csv_export")
                result = await call(arguments)
                assert result["status"] == "succeeded" and result["backend"] == "ls-prepost-csv-export"
                data = result["data"]
                assert data["source_sha256"] == digest and data["source_kind"] == "lspp_csv_export"
                assert data["source_format"] == "rbdout" and data["ids"] is None
                assert data["entity_metadata"]["printed_export_entity_token"] == "90"
                assert data["entity_metadata"]["id_mapping"] == "mapping_unknown"
                assert data["entity_metadata"]["sample_indices_1based"] == [1, 2]
                assert data["duplicate_time_count"] == 1
                output = Path(result["artifacts"][0]["path"])
                with output.open(encoding="utf-8", newline="") as stream:
                    assert list(csv.reader(stream)) == [["time", "resultant_rotation_displacement"],
                                                       ["0.0", "-111.0"], ["0.0", "211.0"]]
                assert hashlib.sha256(output.read_bytes()).hexdigest() == result["artifacts"][0]["sha256"]
                assert output.is_relative_to(workspace / "jobs" / result["job_id"])
                invalid = await call({**arguments, "native_check": True})
                assert invalid["status"] == "failed" and invalid["job_id"] is None and not invalid["artifacts"]
                invalid_id = await call({**arguments, "entity_ids": [90]})
                assert invalid_id["status"] == "failed" and invalid_id["job_id"] is None
                assert "mapping" in invalid_id["error"]["message"]
                assert len(list((workspace / "jobs").iterdir())) == 1
                assert not native_attempt.exists()
                assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
                (tmp_path / "protocol-observations.json").write_text(json.dumps({
                    "profile": profile, "source_root": str(root), "schema": schema, "result": result,
                    "native_rejected": invalid, "id_rejected": invalid_id, "native_attempted": False,
                    "source_before_sha256": digest, "source_after_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                }, allow_nan=False), encoding="utf-8")

    asyncio.run(asyncio.wait_for(scenario(), timeout=90))
