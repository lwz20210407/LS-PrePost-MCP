"""Handwritten export fixtures; no SDK, downloaded data or generated expectations."""
import builtins
import hashlib

import pytest

from ls_prepost_mcp.domain.results import lspp_rbdout_csv as reader
from ls_prepost_mcp.domain.results.lasso_backend import ResultsError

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
THIRD = ("2,-201,202,-203,204,-205,0,207,-208,209,-310,311,-212,213,-214,215,-216,217,"
         "-318,319,-220,221,-222,223,-224,225,-326,327")
TEXT = HEADER + "\n" + FIRST + "\n" + SECOND + "\n" + THIRD + "\n"
# Independently handwritten expected component identities AND three field values.
EXPECTED = [
    ("x_coordinate", "90 X-coord", [1., 101., -201.]),
    ("y_coordinate", "90 Y-coord", [-2., -102., 202.]),
    ("z_coordinate", "90 Z-coord", [0., 103., -203.]),
    ("x_displacement", "90 X-displ", [4., -104., 204.]),
    ("y_displacement", "90 Y-displ", [-5., 0., -205.]),
    ("z_displacement", "90 Z-displ", [6., -106., 0.]),
    ("x_rotation_displacement", "90 Xrot-displ", [-7., 107., 207.]),
    ("y_rotation_displacement", "90 Yrot-displ", [8., -108., -208.]),
    ("z_rotation_displacement", "90 Zrot-displ", [-9., 109., 209.]),
    ("resultant_displacement", "90 Res. Displ", [110., -210., -310.]),
    ("resultant_rotation_displacement", "90 Res. Rot-displ", [-111., 211., 311.]),
    ("x_velocity", "90 X-vel", [12., -112., -212.]),
    ("y_velocity", "90 Y-vel", [-13., 113., 213.]),
    ("z_velocity", "90 Z-vel", [14., -114., -214.]),
    ("x_rotation_velocity", "90 Xrot-vel", [-15., 115., 215.]),
    ("y_rotation_velocity", "90 Yrot-vel", [16., -116., -216.]),
    ("z_rotation_velocity", "90 Zrot-vel", [-17., 117., 217.]),
    ("resultant_velocity", "90 Res. Vel", [118., -218., -318.]),
    ("resultant_rotation_velocity", "90 Res. Rot-vel", [-119., 219., 319.]),
    ("x_acceleration", "90 X-accel", [20., -120., -220.]),
    ("y_acceleration", "90 Y-accel", [-21., 121., 221.]),
    ("z_acceleration", "90 Z-accel", [22., -122., -222.]),
    ("x_rotation_acceleration", "90 X-rot-accel", [-23., 123., 223.]),
    ("y_rotation_acceleration", "90 Y-rot-accel", [24., -124., -224.]),
    ("z_rotation_acceleration", "90 Z-rot-accel", [-25., 125., 225.]),
    ("resultant_acceleration", "90 Res. Accel", [126., -226., -326.]),
    ("resultant_rotation_acceleration", "90 Res. Rot-Accel", [-127., 227., 327.]),
]


def titled(text=TEXT):
    return "Synthetic export title; Part 777 is only prose\n" + "".join(
        line + ",\n" for line in text.splitlines())


@pytest.mark.parametrize("component,label,expected", EXPECTED)
@pytest.mark.parametrize("with_title", [False, True])
def test_all_27_stored_columns_and_resultants_keep_equal_time_order(component, label, expected, with_title):
    source = titled() if with_title else TEXT
    data = reader.parse(source.splitlines(True), component)
    assert data["backend"] == "ls-prepost-csv-export"
    assert data["source_kind"] == "lspp_csv_export" and data["source_format"] == "rbdout"
    assert data["time"] == [0., 0., 2.] and data["values"] == [[value] for value in expected]
    assert all(type(value) is float for row in data["values"] for value in row)
    assert data["ids"] is None and data["repeated_times_dropped"] == 0
    assert type(data["duplicate_time_count"]) is int and data["duplicate_time_count"] == 1
    assert data["source_column_names"] == dict(time=["time"], id=[], value=[label],
                                                all_values=HEADER.split(",")[1:])
    meta = data["entity_metadata"]
    assert meta["printed_export_entity_token"] == "90" and meta["id_mapping"] == "mapping_unknown"
    assert meta["entity_kind"] == "unknown" and meta["scope"] == "single_export_trace"
    assert meta["sample_indices_1based"] == [1, 2, 3]
    assert meta["source_data_line_numbers"] == ([3, 4, 5] if with_title else [2, 3, 4])
    assert meta["source_header_line_number"] == (2 if with_title else 1)
    assert meta["export_title"] == (source.splitlines()[0] if with_title else None)
    assert meta["component_index"] == EXPECTED.index((component, label, expected))
    assert meta["duplicate_time_count"] == 1 and "basis unknown" in meta["frame"]
    assert "caller must declare" in meta["units"] and "degrees or radians" in meta["angular_units"]
    assert not meta["alive_mask_available"] and meta["deletion_validity"] == "unknown"
    assert meta["validity"] == "raw_unmasked" and "independent stored" in meta["resultants"]
    assert "part_ids" not in meta and "node_ids" not in meta and "coordinate_system_ids" not in meta


def test_observed_time_capitalization_and_literal_leading_zero_token():
    data = reader.parse(TEXT.replace("time,", "Time,", 1).replace("90 ", "00090 ").splitlines(True),
                        "x_rotation_velocity")
    assert data["entity_metadata"]["printed_export_entity_token"] == "00090"
    assert data["source_column_names"]["time"] == ["Time"]
    assert data["source_column_names"]["value"] == ["00090 Xrot-vel"] and data["ids"] is None


@pytest.mark.parametrize("token,value", [("1.25E+2", 125.), ("-1.25D+2", -125.), ("+.25d1", 2.5),
                                         (".5e-1", .05), ("0D-999", 0.), ("-0.0e999", -0.),
                                         ("  +7.5  ", 7.5)])
def test_only_finite_explicit_e_or_d_numeric_forms(token, value):
    fields = FIRST.split(",")
    fields[1] = token
    data = reader.parse((HEADER+"\n"+",".join(fields)+"\n").splitlines(True), "x_coordinate")
    assert data["values"] == [[value]]


@pytest.mark.parametrize("column", range(28))
@pytest.mark.parametrize("token", ["", " ", "NaN", "Inf", "-Infinity", "1e999", "1D-999", "1.0-345",
                                   "bad", "1E -3", "1_000", "\u0661"])
def test_every_field_must_be_present_and_representable_even_when_not_requested(column, token):
    fields = FIRST.split(",")
    fields[column] = token
    with pytest.raises(ResultsError, match="numeric|underflows"):
        reader.parse((HEADER+"\n"+",".join(fields)+"\n").splitlines(True), "y_velocity")


@pytest.mark.parametrize("column", range(1, 28))
def test_unknown_or_reordered_label_is_rejected_in_any_column(column):
    fields = HEADER.split(",")
    fields[column] = "90 unknown-label"
    with pytest.raises(ResultsError, match="header label or order"):
        reader.parse((",".join(fields)+"\n"+FIRST).splitlines(True), "x_displacement")


@pytest.mark.parametrize("text,reason", [
    ("", "No complete"), ("native RBDOUT title only\n", "No complete"), (HEADER+"\n", "No complete"),
    ("native RBDOUT\nrigid body at time 0\n", "trailing empty"),
    ("a title\na second title\n"+TEXT, "trailing empty"),
    (TEXT.replace("90 X-coord", "090 X-coord", 1), "Mixed"),
    (TEXT.replace("90 X-coord", "+90 X-coord", 1), "header label"),
    (TEXT.replace("90 X-coord", "90  X-coord", 1), "header label"),
    (TEXT.replace("time,", "TIME,", 1), "time column"),
    (TEXT+HEADER+"\n", "Duplicate"),
    (TEXT+"\n", "empty or multiline"),
    (TEXT.replace(FIRST, FIRST+",extra", 1), "column count"),
    (TEXT.replace(FIRST, FIRST+",", 1), "column count"),
    (TEXT.replace(FIRST, FIRST.rsplit(",", 1)[0], 1), "column count"),
    (TEXT.replace("90 X-coord", '"90 X-coord"', 1), "quoted"),
    (TEXT.replace(FIRST, FIRST.replace("0,1,", '0,"1",', 1), 1), "quoted"),
    (TEXT.replace(THIRD, THIRD.replace("2,", "-1,", 1)), "must not decrease"),
    (titled().replace(FIRST+",", FIRST+",,", 1), "trailing empty"),
    (titled().replace(FIRST+",", FIRST+", ", 1), "trailing empty"),
    (titled().replace(FIRST+",", FIRST, 1), "trailing empty"),
    (titled().replace(HEADER+",", HEADER, 1), "trailing empty"),
    (TEXT.replace("90 X-coord", "90 X-coord\x00", 1), "empty or multiline"),
])
def test_damaged_layouts_never_return_a_partial_trace(text, reason):
    with pytest.raises(ResultsError, match=reason):
        reader.parse(text.splitlines(True), "x_displacement")


def test_source_decimal_time_descent_cannot_hide_behind_float_rounding():
    text = HEADER+"\n"+FIRST.replace("0,", "1.00000000000000001,", 1)+"\n"+SECOND.replace("0,", "1,", 1)
    with pytest.raises(ResultsError, match="must not decrease"):
        reader.parse(text.splitlines(True), "x_displacement")


@pytest.mark.parametrize("component", ["X-coord", "x_force", "resultant", "rotation_x", "90", ""])
def test_only_explicit_canonical_component_aliases(component):
    with pytest.raises(ResultsError, match="component must be"):
        reader.parse(TEXT.splitlines(True), component)


def test_internal_reader_has_no_physical_entity_filter():
    with pytest.raises(TypeError, match="entity_ids"):
        reader.parse(TEXT.splitlines(True), "x_coordinate", entity_ids=[90])


def test_read_is_sdk_free_and_leaves_original_bytes_stat_and_namespace_unchanged(tmp_path, monkeypatch):
    original_import = builtins.__import__

    def sdk_forbidden(name, *args, **kwargs):
        if name == "lasso" or name.startswith(("lasso.", "ansys.")):
            raise AssertionError("optional SDK import is forbidden")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", sdk_forbidden)
    source = tmp_path / "arbitrary-filename.csv"
    source.write_bytes(b"\xef\xbb\xbf" + titled().replace("\n", "\r\n").encode("utf8"))
    before = source.read_bytes(), source.stat(), sorted(p.name for p in tmp_path.iterdir())
    data = reader.read(source, "z_rotation_acceleration")
    after = source.read_bytes(), source.stat(), sorted(p.name for p in tmp_path.iterdir())
    assert hashlib.sha256(before[0]).digest() == hashlib.sha256(after[0]).digest()
    assert before == after and data["values"] == [[-25.], [125.], [225.]]


def test_row_record_and_source_byte_budgets(tmp_path, monkeypatch):
    monkeypatch.setattr(reader, "MAX_ROWS", 2)
    with pytest.raises(ResultsError, match="one million"):
        reader.parse(TEXT.splitlines(True), "x_coordinate")
    source = tmp_path / "export.csv"
    source.write_text(TEXT, encoding="utf8")
    monkeypatch.setattr(reader, "MAX_BYTES", 10)
    with pytest.raises(ResultsError, match="256 MiB"):
        reader.read(source, "x_coordinate")
    monkeypatch.setattr(reader, "MAX_BYTES", 10_000)
    monkeypatch.setattr(reader, "MAX_RECORD_CHARS", 10)
    with pytest.raises(ResultsError, match="16384"):
        reader.read(source, "x_coordinate")
    with pytest.raises(ResultsError, match="16384"):
        reader.parse(TEXT.splitlines(True), "x_coordinate")


def test_growth_during_bounded_read_is_rejected(tmp_path, monkeypatch):
    source = tmp_path / "export.csv"
    source.write_text(TEXT, encoding="utf8")
    original = reader.bounded_lines
    monkeypatch.setattr(reader, "MAX_BYTES", source.stat().st_size+1)

    def grow(path, **kwargs):
        assert kwargs["max_bytes"] == reader.MAX_BYTES
        assert kwargs["max_record_chars"] == 16_384
        for index, line in enumerate(original(path, **kwargs)):
            yield line
            if index == 0:
                with path.open("a", encoding="utf8") as stream:
                    stream.write("x"*100)

    monkeypatch.setattr(reader, "bounded_lines", grow)
    with pytest.raises(ResultsError, match="while reading"):
        reader.read(source, "x_coordinate")


def test_invalid_utf8_is_an_explicit_reader_failure(tmp_path):
    source = tmp_path / "export.csv"
    source.write_bytes(TEXT.encode("utf8")+b"\xff")
    with pytest.raises(ResultsError, match="valid UTF-8"):
        reader.read(source, "x_coordinate")


def test_exact_row_byte_and_record_budget_limits_are_inclusive(tmp_path, monkeypatch):
    source = tmp_path / "export.csv"
    source.write_bytes(TEXT.encode("utf8"))
    monkeypatch.setattr(reader, "MAX_ROWS", 3)
    monkeypatch.setattr(reader, "MAX_BYTES", len(TEXT.encode("utf8")))
    monkeypatch.setattr(reader, "MAX_RECORD_CHARS", len(HEADER)+1)
    assert reader.read(source, "x_coordinate")["time"] == [0., 0., 2.]


def test_zero_with_unrepresentable_decimal_time_exponent_is_an_explicit_failure():
    fields = FIRST.split(",")
    fields[0] = "0E+999999999999999999999999999"
    with pytest.raises(ResultsError, match="exact time exponent"):
        reader.parse((HEADER+"\n"+",".join(fields)+"\n").splitlines(True), "x_coordinate")
