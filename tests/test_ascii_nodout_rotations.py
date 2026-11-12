"""Handwritten NODOUT rotation oracle, separate from the product component map."""
import csv
import hashlib
import json
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.results import ascii_nodout
from ls_prepost_mcp.service import Service

TRANSLATION = "nodal point x-disp y-disp z-disp x-vel y-vel z-vel x-accl y-accl z-accl x-coor y-coor z-coor"
ROTATION = "nodal point x-rot y-rot z-rot x-rot vel y-rot vel z-rot vel x-rot acc y-rot acc z-rot acc"


def row(node, values):
    return f"{node:10d}" + "".join(f"{value:12.5E}" for value in values) + "\n"


def table(time, step, header, rows):
    return (f"nodal print out for time step {step} ( at time {time:.7E} )\n{header}\n"
            + "".join(row(node, values) for node, values in rows))


T0 = table(0, 73, TRANSLATION, [
    (1200000, [101, -102, 103, -104, 105, -106, 107, -108, 109, 110, 111, 112]),
    (1100002, [-201, 202, -203, 204, -205, 206, -207, 208, -209, 210, 211, 212]),
])
R0 = table(0, 73, ROTATION, [
    (1100002, [-11.25, 12.5, -13.75, 14.25, -15.5, 16.75, -17.25, 18.5, -19.75]),
    (1200000, [1.25, -2.5, 3.75, -4.25, 5.5, -6.75, 7.25, -8.5, 9.75]),
])
# Solver steps deliberately decrease; output samples are ordered by written time.
T1 = table(2, 4, TRANSLATION, [
    (1100002, [-301, 302, -303, 304, -305, 306, -307, 308, -309, 310, 311, 312]),
    (1200000, [401, -402, 403, -404, 405, -406, 407, -408, 409, 410, 411, 412]),
])
R1 = table(2, 4, ROTATION, [
    (1200000, [21.25, -22.5, 23.75, -24.25, 25.5, -26.75, 27.25, -28.5, 29.75]),
    (1100002, [-31.25, 32.5, -33.75, 34.25, -35.5, 36.75, -37.25, 38.5, -39.75]),
])
TEXT = "Synthetic rotation case\n{BEGIN LEGEND}\n1 unrelated legend ID\n{END LEGEND}\n" + T0 + R0 + T1 + R1

# Each expected field is handwritten in source translation ID order at both times.
ROTATION_CASES = [
    ("x_rotation", "x-rot", [1.25, -11.25, 21.25, -31.25]),
    ("y_rotation", "y-rot", [-2.5, 12.5, -22.5, 32.5]),
    ("z_rotation", "z-rot", [3.75, -13.75, 23.75, -33.75]),
    ("x_angular_velocity", "x-rot vel", [-4.25, 14.25, -24.25, 34.25]),
    ("y_angular_velocity", "y-rot vel", [5.5, -15.5, 25.5, -35.5]),
    ("z_angular_velocity", "z-rot vel", [-6.75, 16.75, -26.75, 36.75]),
    ("x_angular_acceleration", "x-rot acc", [7.25, -17.25, 27.25, -37.25]),
    ("y_angular_acceleration", "y-rot acc", [-8.5, 18.5, -28.5, 38.5]),
    ("z_angular_acceleration", "z-rot acc", [9.75, -19.75, 29.75, -39.75]),
]


def extract(tmp_path, component="x_rotation", text=TEXT, units="caller_angle_label", **options):
    source = tmp_path / "nodout"
    source.write_text(text, encoding="utf8")
    return Service(Settings(tmp_path / "jobs", allowed_roots=(tmp_path,))).extract_database(
        str(source), "nodout", component, units, time_units="caller_time_label", **options)


def exported(result):
    artifact = result["artifacts"][0]
    path = Path(artifact["path"])
    assert hashlib.sha256(path.read_bytes()).hexdigest() == artifact["sha256"]
    with path.open(newline="", encoding="utf8") as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == ["time", "entity_id", result["data"]["component"]]
        return list(reader)


@pytest.mark.parametrize("component,label,expected", ROTATION_CASES)
def test_nine_named_rotations_are_literal_service_fields(tmp_path, component, label, expected):
    result = extract(tmp_path, component)
    assert result["status"] == "succeeded", result["error"]
    data = result["data"]
    assert result["backend"] == "ls-dyna-ascii"
    assert data["source_kind"] == "ascii" and data["source_format"] == "nodout"
    assert data["ids"] == [1200000, 1100002] and data["stored_columns"] == [0, 1]
    assert (data["state_count"], data["entity_count"], data["row_count"]) == (2, 2, 4)
    assert data["source_column_names"] == {"time": ["at time"], "id": ["nodal point"], "value": [label]}
    assert data["units"] == "caller_angle_label" and data["time_units"] == "caller_time_label"
    assert data["repeated_times_dropped"] == 0
    assert data["entity_metadata"] == {
        "scope": "per_node", "id_source": "printed nodal point ID", "column_order": "first translation table",
        "frame": "as written; no transform", "rotation_tables_validated": 2, "rotation_exported": True,
        "validity": "raw_unmasked", "alive_mask_available": False, "deletion_validity": "unknown",
        "solver_step_range": [73, 4],
    }
    assert any("unknown deletion validity" in item for item in result["warnings"])
    rows = exported(result)
    assert [float(r["time"]) for r in rows] == [0., 0., 2., 2.]
    assert [int(r["entity_id"]) for r in rows] == [1200000, 1100002, 1200000, 1100002]
    assert [float(r[component]) for r in rows] == expected
    source = tmp_path / "nodout"
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    assert data["source_sha256"] == source_hash
    job = json.loads(next((tmp_path / "jobs").rglob("job.json")).read_text())
    assert job["inputs"] == [{"path": str(source), "sha256": source_hash}]


def test_rotation_selection_retains_source_columns_and_written_frame(tmp_path):
    result = extract(tmp_path, "z_angular_acceleration", entity_ids=[1100002, 1200000])
    assert result["status"] == "succeeded", result["error"]
    assert result["data"]["ids"] == [1100002, 1200000]
    assert result["data"]["stored_columns"] == [1, 0]
    assert [float(r["z_angular_acceleration"]) for r in exported(result)] == [-19.75, 9.75, -39.75, 29.75]


@pytest.mark.parametrize("component,label", [
    ("x_rotation", "X-ROT"), ("y_rotation", "Y-Rot"), ("z_rotation", "z-ROT"),
    ("x_angular_velocity", "X-ROT  VeL"), ("y_angular_velocity", "Y-Rot\tVEL"),
    ("z_angular_velocity", "z-ROT Vel"), ("x_angular_acceleration", "X-ROT aCC"),
    ("y_angular_acceleration", "Y-Rot ACC"), ("z_angular_acceleration", "z-ROT AcC"),
])
def test_rotation_source_labels_keep_each_complete_multiword_field(component, label):
    heading = "nodal point X-ROT Y-Rot z-ROT X-ROT  VeL Y-Rot\tVEL z-ROT Vel X-ROT aCC Y-Rot ACC z-ROT AcC"
    data = ascii_nodout.parse(TEXT.replace(ROTATION, heading).splitlines(True), component)
    assert data["source_column_names"]["value"] == [label]


@pytest.mark.parametrize("units", ["rad", "deg", "opaque_source_units"])
def test_angle_unit_declarations_do_not_convert_stored_values(tmp_path, units):
    result = extract(tmp_path, units=units)
    assert result["status"] == "succeeded", result["error"]
    assert result["data"]["units"] == units
    assert [float(r["x_rotation"]) for r in exported(result)] == [1.25, -11.25, 21.25, -31.25]


@pytest.mark.parametrize("text,reason", [
    (T0 + T1, "No NODOUT rotation"),
    (R0 + R1, "No NODOUT translation"),
    (R0 + T0 + R1 + T1, "rotation"),
    (T0 + R0 + T1, "pairs"),
    (T0 + R0 + R0 + T1 + R1, "pairs"),
    (T0 + R0 + T1 + R1.replace("time step 4", "time step 5"), "rotation"),
    (T0 + R0 + T1 + R1.replace("2.0000000E+00", "3.0000000E+00"), "rotation"),
    (T0 + R0 + T1 + R1.replace("   1100002", "   1100003"), "rotation"),
    (T0 + R0 + T1 + R1.replace("   1100002", "   1200000"), "Duplicate"),
    (T0 + R0 + T1 + R1[:R1.rfind("   1100002")], "rotation"),
    (T0 + R0 + T1 + R1.replace("x-rot acc", "x-unknown acc"), "header"),
    (T0 + R0 + T1.replace("   1100002", "   1100003") + R1, "membership"),
    (T0 + R0 + T1.replace("2.0000000E+00", "0.0000000E+00") + R1, "increasing"),
])
def test_incomplete_or_mismatched_rotation_tables_fail_without_numeric_output(tmp_path, text, reason):
    result = extract(tmp_path, text=text)
    assert result["status"] == "failed" and not result["artifacts"]
    assert reason in result["error"]["message"]
    assert not any(key in result["data"] for key in ("time", "values", "ids"))


@pytest.mark.parametrize("column", range(9))
@pytest.mark.parametrize("token", ["NaN", "Infinity", "1.00000-345", "1.0000E+999", "************", "", "bad"])
@pytest.mark.parametrize("requested", ["x_displacement", "z_angular_acceleration"])
def test_every_rotation_slot_is_checked_even_when_not_requested(column, token, requested):
    original = row(1200000, [1.25, -2.5, 3.75, -4.25, 5.5, -6.75, 7.25, -8.5, 9.75])
    damaged = original[:10+12*column] + f"{token:>12}" + original[22+12*column:]
    with pytest.raises(ValueError):
        ascii_nodout.parse(TEXT.replace(original, damaged).splitlines(True), requested)


@pytest.mark.parametrize("limit", ["MAX_BYTES", "MAX_RECORD_CHARS", "MAX_ROWS"])
def test_rotation_reads_share_existing_resource_budgets(tmp_path, monkeypatch, limit):
    monkeypatch.setattr(ascii_nodout, limit, 1)
    result = extract(tmp_path)
    assert result["status"] == "failed" and not result["artifacts"]


def test_rotation_source_mutation_cannot_return_a_verified_artifact(tmp_path, monkeypatch):
    original = ascii_nodout.parse

    def changed(lines, component):
        result = original(lines, component)
        with (tmp_path / "nodout").open("a", encoding="utf8") as stream:
            stream.write("changed")
        return result

    monkeypatch.setattr(ascii_nodout, "parse", changed)
    result = extract(tmp_path)
    assert result["status"] == "failed" and not result["artifacts"]
    assert "changed" in result["error"]["message"]


@pytest.mark.parametrize("native_check", [True, "false"])
def test_rotation_native_check_is_rejected_before_job_creation(tmp_path, monkeypatch, native_check):
    def forbidden(*args, **kwargs):
        pytest.fail("unsupported native_check must not create a host or native job")

    monkeypatch.setattr("ls_prepost_mcp.jobs.Jobs.create", forbidden)
    result = extract(tmp_path, native_check=native_check)
    assert result["status"] == "failed" and not result["artifacts"]
    assert "native_check" in result["error"]["message"]


@pytest.mark.parametrize("component", ["rotation_magnitude", "angular_velocity", "x_coordinate"])
def test_rotation_extension_adds_no_derived_quantity(component):
    with pytest.raises(ValueError, match="component"):
        ascii_nodout.parse(TEXT.splitlines(True), component)


def test_default_translation_remains_distinct_from_rotation():
    data = ascii_nodout.parse(TEXT.splitlines(True), "x_displacement")
    assert data["values"] == [[101., -201.], [401., -301.]]
    assert data["entity_metadata"]["rotation_exported"] is False
    assert data["source_column_names"]["value"] == ["x-disp"]
