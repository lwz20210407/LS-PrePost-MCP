"""SPCFORC named checks use real Service IO and handwritten independent native curves."""

import csv
import hashlib
import os
import sys
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.native import versions
from ls_prepost_mcp.service import Service

TEXT = """Owned SPC native-check contract
output at time = 0
node= 13 local x,y,z forces = 11 -21 31 setid= 7
node= 29 local x,y,z forces = -101 201 -301 setid= 0
node= 13 local x,y,z moments= -41 51 -61 setid= 7
node= 29 local x,y,z moments= 401 -501 601 setid= 0
force resultants = 999 999 999
output at time = .25
node= 29 local x,y,z moments= -402 502 -602 setid= 0
node= 13 local x,y,z moments= 42 -52 62 setid= 7
node= 29 local x,y,z forces = 102 -202 302 setid= 0
node= 13 local x,y,z forces = -17 22 -32 setid= 7
force resultants = 999 999 999
output at time = .75
node= 13 local x,y,z forces = 19 -23 33 setid= 7
node= 29 local x,y,z forces = -103 203 -303 setid= 0
node= 13 local x,y,z moments= -43 53 -63 setid= 7
node= 29 local x,y,z moments= 403 -503 603 setid= 0
force resultants = 999 999 999
"""
# Deliberately independent of the parser and product selector map.
ORACLE = {
    1: {13: [11, -17, 19], 29: [-101, 102, -103]},
    2: {13: [-21, 22, -23], 29: [201, -202, 203]},
    3: {13: [31, -32, 33], 29: [-301, 302, -303]},
    5: {13: [-41, 42, -43], 29: [401, -402, 403]},
    6: {13: [51, -52, 53], 29: [-501, 502, -503]},
    7: {13: [-61, 62, -63], 29: [601, -602, 603]},
}
COMPONENTS = [("x_force", 1), ("y_force", 2), ("z_force", 3),
              ("x_moment", 5), ("y_moment", 6), ("z_moment", 7)]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def case(tmp_path, monkeypatch):
    source = tmp_path / "spcforc"
    source.write_text(TEXT, encoding="utf8")
    binary = tmp_path / "native.exe"
    binary.write_bytes(b"owned mock native executable; never launched")
    service = Service(Settings(tmp_path / "work", binary, (tmp_path,)))
    profile = dict(version="4.13", version_source="file_version_resource", file_version="4.13.0.1",
                   resource_conflict=False, resource_string_conflict=False,
                   configured_label_conflict=False, batch=True)
    monkeypatch.setattr(Settings, "native_executable", lambda self: self.executable)
    monkeypatch.setattr(versions, "require_capability", lambda *a: dict(profile))
    context = dict(service=service, source=source, binary=binary, profile=profile, calls=[], fault=None, mutate=None)

    def native(path, database, component, units, entity_id=None, side=None):
        context["calls"].append((path, database, component, units, entity_id, side))
        rows = list(zip([0, .25, .75], context.get("oracle", ORACLE)[component][entity_id]))
        output = tmp_path / f"native-{len(context['calls'])}.csv"
        with output.open("w", encoding="utf8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["time", "value"])
            writer.writerows(rows)
        result = dict(status="succeeded", job_id=f"native-{len(context['calls'])}",
                      parameters=dict(database=database, component=component, entity_id=entity_id,
                                      units=units, side=side),
                      inputs=[dict(path=str(source), sha256=sha(source))],
                      executable=dict(path=str(binary), size=binary.stat().st_size,
                                      mtime_ns=binary.stat().st_mtime_ns, sha256=sha(binary)),
                      data=dict(database=database, component_code=component, entity_id=entity_id,
                                side=side, row_count=len(rows)),
                      artifacts=[dict(path=str(output), kind="csv", sha256=sha(output))])
        if context["mutate"] is not None:
            context["mutate"](result, output)
        return result

    monkeypatch.setattr(service, "extract_native_ascii_curve", native)
    return context


def extract(case, component="x_force", **kwargs):
    return case["service"].extract_database(str(case["source"]), "spcforc", component,
        "declared_force_or_moment", time_units="declared_time", native_check=True, **kwargs)


@pytest.mark.parametrize("component,code", COMPONENTS)
def test_named_spc_native_check_real_service_contract(case, component, code):
    baseline = case["service"].extract_database(str(case["source"]), "spcforc", component,
        "declared_force_or_moment", entity_ids=[29, 13], time_units="declared_time")
    assert baseline["status"] == "succeeded", baseline.get("error")
    assert not case["calls"]
    result = extract(case, component, entity_ids=[29, 13])
    assert result["status"] == "succeeded", result.get("error")
    assert case["calls"] == [(str(case["source"]), "spcforc", code, "declared_force_or_moment", uid, None)
                             for uid in [29, 13]]
    assert Path(result["artifacts"][0]["path"]).read_bytes() == Path(baseline["artifacts"][0]["path"]).read_bytes()
    for key, value in baseline["data"].items():
        assert result["data"][key] == value
    assert result["data"]["native_comparison"]["component"] == component
    assert [c["entity_id"] for c in result["data"]["native_comparison"]["curves"]] == [29, 13]
    assert all(c["max_value_absolute_error"] == c["max_time_absolute_error"] == 0
               for c in result["data"]["native_comparison"]["curves"])


@pytest.mark.parametrize("version,conflict", [("4.13", False), ("4.10", True)])
def test_only_supported_resource_profiles_use_central_batch_subset(case, version, conflict):
    case["profile"].update(version=version, file_version=version + ".0.1", resource_conflict=conflict)
    result = extract(case, entity_ids=[13])
    assert result["status"] == "succeeded", result.get("error")
    comparison = result["data"]["native_comparison"]
    assert comparison["profile"] == case["profile"]
    assert comparison["component_code"] == 1 and comparison["units_verified"] is False
    assert comparison["coordinate_frame"] == result["data"]["entity_metadata"]["frame"]
    assert "setid is not a CSID" in comparison["scope"]


@pytest.mark.parametrize("update", [
    dict(version="4.8", file_version="4.8.0.1"), dict(version=None),
    dict(version="4.11", file_version="4.11.0.1"),
    dict(version="9.0", file_version="9.0.0.1"),
    dict(version_source="path_hint"), dict(version_source="configured_label"),
    dict(file_version=None), dict(file_version="4.10.0.1"), dict(file_version="4.13.fake"),
    dict(batch=False), dict(resource_string_conflict=True), dict(configured_label_conflict=True),
])
def test_unverified_profiles_fail_before_job_or_reader(case, monkeypatch, update):
    case["profile"].update(update)
    monkeypatch.setattr(case["service"].jobs, "create", lambda *a: pytest.fail("profile check must precede jobs"))
    monkeypatch.setattr(case["service"], "_read_database", lambda *a: pytest.fail("profile check must precede reader"))
    result = extract(case)
    assert result["status"] == "failed" and not result["artifacts"] and not case["calls"]
    assert "file version resource" in result["error"]["message"]


def test_missing_native_installation_is_rejected_before_job(tmp_path, monkeypatch):
    source = tmp_path / "spcforc"
    source.write_text(TEXT, encoding="utf8")
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service.jobs, "create", lambda *a: pytest.fail("no installation must not create jobs"))
    result = service.extract_database(str(source), "spcforc", "x_force", "units", native_check=True)
    assert result["status"] == "failed" and not result["artifacts"]
    assert "LSPP_EXECUTABLE" in result["error"]["message"]


@pytest.mark.parametrize("component", ["force_magnitude", "moment_magnitude", "set_x_force", "4", "8", "9", "x_force_global"])
def test_resultants_sets_and_numeric_codes_are_not_named_raw_components(case, monkeypatch, component):
    monkeypatch.setattr(case["service"].jobs, "create", lambda *a: pytest.fail("unsupported component created job"))
    result = extract(case, component)
    assert result["status"] == "failed" and not result["artifacts"] and not case["calls"]


@pytest.mark.parametrize("ids", [[0], [-1], [True], [13, 13], [], [999999999]])
def test_invalid_or_missing_printed_nodes_never_start_native(case, ids):
    result = extract(case, entity_ids=ids)
    assert result["status"] == "failed" and not result["artifacts"] and not case["calls"]


@pytest.mark.parametrize("value", ["true", "false", 1, 0, None])
def test_native_check_is_strict_bool_even_for_direct_service_calls(case, value):
    result = case["service"].extract_database(str(case["source"]), "spcforc", "x_force", "units", native_check=value)
    assert result["status"] == "failed" and not result["artifacts"] and not case["calls"]
    assert not case["service"].jobs.list()


def test_missing_moments_fail_in_host_before_native(case):
    case["source"].write_text("\n".join(line for line in TEXT.splitlines() if "moments=" not in line), encoding="utf8")
    result = extract(case, "x_moment")
    assert result["status"] == "failed" and not result["artifacts"] and not case["calls"]
    assert "not stored; missing values are unknown" in result["error"]["message"]


@pytest.mark.parametrize("fault", ["database", "component", "node", "bool_node", "side", "count", "unit",
                                  "parameter_component", "source_path", "source_sha", "no_source",
                                  "native_sha", "no_csv", "duplicate_csv", "native_failed"])
def test_wrong_native_receipts_never_keep_a_verified_reader_artifact(case, fault):
    def mutate(result, output):
        data = result["data"]
        if fault == "database":
            data["database"] = "nodout"
        elif fault == "component":
            data["component_code"] = 2
        elif fault == "node":
            data["entity_id"] = 29
        elif fault == "bool_node":
            data["entity_id"] = True
        elif fault == "side":
            data["side"] = 0
        elif fault == "count":
            data["row_count"] = 4
        elif fault == "unit":
            result["parameters"]["units"] = "a different declaration"
        elif fault == "parameter_component":
            result["parameters"]["component"] = 2
        elif fault == "source_path":
            result["inputs"][0]["path"] = str(case["source"].with_name("other"))
        elif fault == "source_sha":
            result["inputs"][0]["sha256"] = "0" * 64
        elif fault == "no_source":
            result["inputs"] = []
        elif fault == "native_sha":
            result["artifacts"][0]["sha256"] = "0" * 64
        elif fault == "no_csv":
            result["artifacts"] = []
        elif fault == "duplicate_csv":
            result["artifacts"] *= 2
        elif fault == "native_failed":
            result.update(status="failed", error=dict(message="controlled native failure"))
    case["mutate"] = mutate
    result = extract(case, entity_ids=[13])
    assert result["status"] == "failed" and result["error"] and not result["artifacts"]
    assert len(case["calls"]) == 1


@pytest.mark.parametrize("rows,header", [
    ([(0, 11), (.25, 11), (.75, 11)], ["time", "value"]),  # wrong raw component values
    ([(0, -101), (.25, 102), (.75, -103)], ["time", "value"]),  # another node's curve
    ([(0, 11), (.25, -17)], ["time", "value"]),
    ([(0, 11), (.25, -17), (.25, 19)], ["time", "value"]),
    ([(0, 11), (.75, 19), (.25, -17)], ["time", "value"]),
    ([(1e-12, 11), (.25, -17), (.75, 19)], ["time", "value"]),
    ([(0, 11), (.25, "NaN"), (.75, 19)], ["time", "value"]),
    ([(0, 11), (.25, "inf"), (.75, 19)], ["time", "value"]),
    ([], ["time", "value"]),
    ([(0, 11), (.25, -17), (.75, 19)], ["state", "value"]),
    ([(0, 11, 1), (.25, -17), (.75, 19)], ["time", "value"]),
    ([(0, 11), (.25,), (.75, 19)], ["time", "value"]),
])
def test_wrong_native_curve_time_values_shape_and_columns_fail(case, rows, header):
    def mutate(result, output):
        with output.open("w", encoding="utf8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(header)
            writer.writerows(rows)
        result["artifacts"][0]["sha256"] = sha(output)
    case["mutate"] = mutate
    result = extract(case, entity_ids=[13])
    assert result["status"] == "failed" and not result["artifacts"]


@pytest.mark.parametrize("target", ["source", "reader", "profile", "binary"])
def test_input_reader_or_installation_mutation_during_native_fails(case, target):
    def mutate(result, output):
        if target == "source":
            case["source"].write_text(TEXT + "changed\n", encoding="utf8")
        elif target == "reader":
            reader = next(case["service"].jobs.root.glob("*/database.csv"))
            reader.write_text(reader.read_text(encoding="utf8") + "0,13,11\n", encoding="utf8")
        elif target == "profile":
            case["profile"]["file_version"] = "4.13.0.2"
        else:
            case["binary"].write_bytes(b"different executable; same mocked resource profile")
    case["mutate"] = mutate
    result = extract(case, entity_ids=[13])
    assert result["status"] == "failed" and not result["artifacts"]


def test_reader_mutation_is_detected_before_starting_native(case, monkeypatch):
    original = case["service"]._read_database

    def changed(*args):
        result = original(*args)
        output = Path(result["artifacts"][0]["path"])
        output.write_text(output.read_text(encoding="utf8").replace("11.0", "99.0"), encoding="utf8")
        return result
    monkeypatch.setattr(case["service"], "_read_database", changed)
    result = extract(case, entity_ids=[13])
    assert result["status"] == "failed" and not result["artifacts"] and not case["calls"]


def test_native_csv_mutation_while_reading_is_detected(case, monkeypatch):
    from ls_prepost_mcp import database_native

    original = database_native.sha
    reads = {}

    def changed(path):
        if path.name.startswith("native-"):
            reads[path] = reads.get(path, 0) + 1
            if reads[path] == 2:
                path.write_text("time,value\n0,11\n.25,-17\n.75,99\n", encoding="utf8")
        return original(path)
    monkeypatch.setattr(database_native, "sha", changed)
    result = extract(case, entity_ids=[13])
    assert result["status"] == "failed" and not result["artifacts"]
    assert "changed while reading" in result["error"]["message"]


@pytest.mark.parametrize("modify", [False, True])
def test_full_binary_hash_covers_missing_legacy_digest_and_unchanged_stat(case, modify):
    before = case["binary"].stat()

    def mutate(result, output):
        result["executable"]["sha256"] = None  # Legacy native receipt for an executable larger than 64 MiB.
        if modify:
            payload = case["binary"].read_bytes()
            case["binary"].write_bytes(bytes([payload[0] ^ 1]) + payload[1:])
            os.utime(case["binary"], ns=(before.st_atime_ns, before.st_mtime_ns))
    case["mutate"] = mutate
    result = extract(case, entity_ids=[13])
    assert result["status"] == ("failed" if modify else "succeeded"), result.get("error")
    if modify:
        assert not result["artifacts"]
        assert "executable identity changed" in result["error"]["message"]


@pytest.mark.parametrize("fault", ["duplicate_state", "missing_node", "wrong_node", "wrong_column", "nonfinite"])
def test_reader_structure_is_checked_before_native_even_with_updated_csv_digest(case, monkeypatch, fault):
    original = case["service"]._read_database

    def changed(*args):
        result = original(*args)
        output = Path(result["artifacts"][0]["path"])
        with output.open(encoding="utf8", newline="") as stream:
            reader = csv.reader(stream)
            header, *rows = reader
        if fault == "duplicate_state":
            rows[-1][0] = rows[-3][0]
        elif fault == "missing_node":
            rows = [row for row in rows if row[1] != "29"]
            result["data"]["row_count"] = len(rows)
        elif fault == "wrong_node":
            rows[0][1] = "999"
        elif fault == "wrong_column":
            header[-1] = "x_moment"
        else:
            rows[0][-1] = "NaN"
        with output.open("w", encoding="utf8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(header)
            writer.writerows(rows)
        result["artifacts"][0]["sha256"] = sha(output)
        return result
    monkeypatch.setattr(case["service"], "_read_database", changed)
    result = extract(case)
    assert result["status"] == "failed" and not result["artifacts"] and not case["calls"]


def test_source_budget_rejects_before_job_hash_reader_and_native(case, monkeypatch):
    original = Path.stat

    def large(path, *args, **kwargs):
        result = original(path, *args, **kwargs)
        if path == case["source"]:
            fields = list(result)
            fields[6] = 64 * 1024**2 + 1
            return os.stat_result(fields)
        return result
    monkeypatch.setattr(Path, "stat", large)
    baseline = case["service"].extract_database(str(case["source"]), "spcforc", "x_force", "declared_units")
    assert baseline["status"] == "succeeded", baseline.get("error")
    monkeypatch.setattr(case["service"].jobs, "create", lambda *a: pytest.fail("size admission must precede jobs"))
    monkeypatch.setattr("ls_prepost_mcp.results_target_tools._sha256", lambda *a, **kw: pytest.fail("size admission must precede SHA"))
    result = extract(case)
    assert result["status"] == "failed" and not result["artifacts"] and not case["calls"]
    assert "64 MiB" in result["error"]["message"]


def test_curve_budget_rejects_seventeen_nodes_before_native(case):
    text = "Owned 17-node curve budget\n"
    for time in (0, .25, .75):
        text += f"output at time = {time}\n"
        text += "".join(f"node= {uid} local x,y,z forces = 1 2 3 setid= 0\n" for uid in range(1, 18))
        text += "force resultants = 0 0 0\n"
    case["source"].write_text(text, encoding="utf8")
    result = extract(case)
    assert result["status"] == "failed" and not result["artifacts"] and not case["calls"]
    assert "1..16" in result["error"]["message"]


def test_sixteen_requested_node_curves_keep_request_order(case):
    ids = [29, 13, *range(101, 115)]
    case["oracle"] = {1: {uid: [11, -17, 19] for uid in ids}}
    text = "Owned 16-node curve budget\n"
    for time, value in [(0, 11), (.25, -17), (.75, 19)]:
        text += f"output at time = {time}\n"
        text += "".join(f"node= {uid} local x,y,z forces = {value} 2 3 setid= 0\n" for uid in ids)
        text += "force resultants = 0 0 0\n"
    case["source"].write_text(text, encoding="utf8")
    requested = list(reversed(ids))
    result = extract(case, entity_ids=requested)
    assert result["status"] == "succeeded", result.get("error")
    assert [call[4] for call in case["calls"]] == requested
    assert len(result["data"]["native_comparison"]["curves"]) == 16


def test_zero_curve_has_zero_absolute_tolerance_and_no_unit_floor(case):
    case["source"].write_text(TEXT.replace("forces = 11 -21", "forces = 0 -21")
        .replace("forces = -17 22", "forces = 0 22").replace("forces = 19 -23", "forces = 0 -23"), encoding="utf8")

    def native_zero(result, output):
        output.write_text("time,value\n0,0\n.25,0\n.75,0\n", encoding="utf8")
        result["artifacts"][0]["sha256"] = sha(output)
    case["mutate"] = native_zero
    result = extract(case, entity_ids=[13])
    assert result["status"] == "succeeded", result.get("error")
    assert result["data"]["native_comparison"]["curves"][0]["value_atol"] == 0

    def tiny_nonzero(result, output):
        output.write_text("time,value\n0,1e-300\n.25,0\n.75,0\n", encoding="utf8")
        result["artifacts"][0]["sha256"] = sha(output)
    case["mutate"] = tiny_nonzero
    result = extract(case, entity_ids=[13])
    assert result["status"] == "failed" and not result["artifacts"]


@pytest.mark.parametrize("relative_error,expected", [(2e-5, "succeeded"), (1e-3, "failed")])
def test_small_physical_values_use_curve_scale_tolerance(case, relative_error, expected):
    case["source"].write_text(TEXT.replace("forces = 11 -21", "forces = 1.1e-11 -21")
        .replace("forces = -17 22", "forces = -1.7e-11 22").replace("forces = 19 -23", "forces = 1.9e-11 -23"), encoding="utf8")

    def scaled(result, output):
        rows = [(t, v * 1e-12 * (1 + relative_error)) for t, v in zip([0, .25, .75], [11, -17, 19])]
        with output.open("w", encoding="utf8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["time", "value"])
            writer.writerows(rows)
        result["artifacts"][0]["sha256"] = sha(output)
    case["mutate"] = scaled
    result = extract(case, entity_ids=[13])
    assert result["status"] == expected, result.get("error")
    if expected == "failed":
        assert not result["artifacts"]
    else:
        assert result["data"]["native_comparison"]["curves"][0]["value_atol"] == pytest.approx(1.9e-17, rel=1e-14, abs=0)


def test_command_file_adapter_needs_no_embedded_sdk_and_keeps_numeric_node_selection(case, monkeypatch):
    from ls_prepost_mcp import native_results
    from ls_prepost_mcp.core.contracts import JobResult

    monkeypatch.setitem(sys.modules, "DataCenter", None)
    monkeypatch.setitem(sys.modules, "LsPrePost", None)
    monkeypatch.setattr(case["service"], "extract_native_ascii_curve",
                        Service.extract_native_ascii_curve.__get__(case["service"]))
    calls = []

    def execute(executable, cfile, directory, **kwargs):
        calls.append(cfile.read_text(encoding="utf8"))
        assert executable == case["service"].settings.executable and kwargs["graphics"] is False
        assert 'ascii spcforc open "input_data" 0' in calls[-1]
        assert "ascii spcforc plot 6 29" in calls[-1]
        assert (directory / "input_data").read_bytes() == case["source"].read_bytes()
        (directory / "curve.xy").write_text("0 -501\n.25 502\n.75 -503\n", encoding="utf8")
        return JobResult(operation=kwargs["operation"], job_id=directory.name, status="unverified",
                         backend="lsprepost", stage="execution", data=dict(mock_process=True))
    monkeypatch.setattr(native_results, "run_batch", execute)
    result = extract(case, "y_moment", entity_ids=[29])
    assert result["status"] == "succeeded", result.get("error")
    assert len(calls) == 1
