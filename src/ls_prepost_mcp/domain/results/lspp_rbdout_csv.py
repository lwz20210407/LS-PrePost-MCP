"""Literal LS-PrePost RBDOUT CSV export reader, never native LS-DYNA RBDOUT.

Only the registered 27-column, single-token export layout is supported. Stored
resultants are independent fields. No physical identity, units, angular units,
coordinate basis, validity mask or mechanical quantity is inferred or computed.
"""
from __future__ import annotations

import math
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .ascii_records import ByteBudgetExceeded, RecordTooLong, bounded_lines
from .lasso_backend import ResultsError

MAX_BYTES = 256 * 1024 * 1024
MAX_RECORD_CHARS = 16_384
MAX_ROWS = 1_000_000
# Literal, ordered labels; punctuation and rotational spellings are significant.
COMPONENTS = {
    "x_coordinate": "X-coord", "y_coordinate": "Y-coord", "z_coordinate": "Z-coord",
    "x_displacement": "X-displ", "y_displacement": "Y-displ", "z_displacement": "Z-displ",
    "x_rotation_displacement": "Xrot-displ", "y_rotation_displacement": "Yrot-displ",
    "z_rotation_displacement": "Zrot-displ", "resultant_displacement": "Res. Displ",
    "resultant_rotation_displacement": "Res. Rot-displ",
    "x_velocity": "X-vel", "y_velocity": "Y-vel", "z_velocity": "Z-vel",
    "x_rotation_velocity": "Xrot-vel", "y_rotation_velocity": "Yrot-vel",
    "z_rotation_velocity": "Zrot-vel", "resultant_velocity": "Res. Vel",
    "resultant_rotation_velocity": "Res. Rot-vel",
    "x_acceleration": "X-accel", "y_acceleration": "Y-accel", "z_acceleration": "Z-accel",
    "x_rotation_acceleration": "X-rot-accel", "y_rotation_acceleration": "Y-rot-accel",
    "z_rotation_acceleration": "Z-rot-accel", "resultant_acceleration": "Res. Accel",
    "resultant_rotation_acceleration": "Res. Rot-Accel",
}
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eEdD][+-]?[0-9]+)?")
HEADER_CELL = re.compile(r"([0-9]+) (.+)")


def _number(token):
    text = token.strip()
    if not NUMBER.fullmatch(text):
        raise ResultsError("Invalid or missing LS-PrePost RBDOUT CSV numeric field")
    normalized = text.replace("D", "E").replace("d", "e")
    value = float(normalized)
    if not math.isfinite(value):
        raise ResultsError("Nonfinite LS-PrePost RBDOUT CSV numeric field")
    if value == 0 and any(char in "123456789" for char in re.split("[eE]", normalized)[0]):
        raise ResultsError("LS-PrePost RBDOUT CSV numeric field underflows float64")
    return value


def _fields(text, *, trailing_empty):
    # These exports are unquoted, one physical record per row. Do not extend
    # admission to arbitrary CSV dialects or join malformed/multiline records.
    if '"' in text:
        raise ResultsError("Unsupported quoted LS-PrePost RBDOUT CSV record")
    fields = text.split(",")
    if trailing_empty:
        if len(fields) != 29 or fields[-1] != "":
            raise ResultsError("Unsupported LS-PrePost RBDOUT CSV trailing empty field layout")
        fields.pop()  # Exactly one empty final field, never an interior blank.
    if len(fields) != 28:
        raise ResultsError("Unsupported LS-PrePost RBDOUT CSV column count; expected time and 27 values")
    return fields


def _header(text, *, trailing_empty):
    fields = _fields(text, trailing_empty=trailing_empty)
    if fields[0] not in ("time", "Time"):
        raise ResultsError("Unsupported LS-PrePost RBDOUT CSV time column header")
    printed_token = None
    for cell, label in zip(fields[1:], COMPONENTS.values()):
        match = HEADER_CELL.fullmatch(cell)
        if match is None or match[2] != label:
            raise ResultsError("Unsupported LS-PrePost RBDOUT CSV column header label or order")
        if printed_token is None:
            printed_token = match[1]
        elif match[1] != printed_token:
            raise ResultsError("Mixed printed export entity tokens in LS-PrePost RBDOUT CSV header")
    return fields, printed_token


def read(path, component):
    """Read one explicitly selected export with byte, record and growth budgets."""
    if Path(path).stat().st_size > MAX_BYTES:
        raise ResultsError("LS-PrePost RBDOUT CSV input exceeds 256 MiB")
    try:
        return parse(bounded_lines(path, max_record_chars=MAX_RECORD_CHARS, max_bytes=MAX_BYTES,
                                   encoding="utf-8-sig", errors="strict"), component)
    except RecordTooLong as error:
        raise ResultsError("LS-PrePost RBDOUT CSV record exceeds 16384 characters") from error
    except ByteBudgetExceeded as error:
        raise ResultsError("LS-PrePost RBDOUT CSV input exceeds 256 MiB while reading") from error
    except UnicodeError as error:
        raise ResultsError("LS-PrePost RBDOUT CSV input is not valid UTF-8") from error


def parse(lines, component):
    """Return a single export trace in original row order, including equal times.

    This internal reader accepts no entity filter: the printed number has no
    certified node/group/part/PID meaning. Public routing must select the export
    source kind explicitly rather than identify it by a filename or extension.
    """
    if component not in COMPONENTS:
        raise ResultsError(f"LS-PrePost RBDOUT CSV component must be one of {list(COMPONENTS)}")
    column = list(COMPONENTS).index(component)
    title, header, header_line, printed_token = None, None, None, None
    times, values, data_lines = [], [], []
    previous_time, duplicates = None, 0
    for line_number, line in enumerate(lines, 1):
        if len(line) > MAX_RECORD_CHARS:
            raise ResultsError("LS-PrePost RBDOUT CSV record exceeds 16384 characters")
        text = line.removesuffix("\n").removesuffix("\r")
        if line_number == 1:
            text = text.removeprefix("\ufeff")
        if not text or any(char in text for char in "\r\n\x00"):
            raise ResultsError("Unsupported empty or multiline LS-PrePost RBDOUT CSV record")
        if header is None:
            if line_number == 1 and "," not in text:
                title = text  # Source title only; it does not certify physical identity.
                continue
            header, printed_token = _header(text, trailing_empty=title is not None)
            header_line = line_number
            continue
        if len(times) >= MAX_ROWS:
            raise ResultsError("LS-PrePost RBDOUT CSV exceeds one million data rows")
        fields = _fields(text, trailing_empty=title is not None)
        if fields[0] in ("time", "Time"):
            raise ResultsError("Duplicate LS-PrePost RBDOUT CSV column header")
        numbers = [_number(token) for token in fields]  # Validate even unrequested fields.
        try:
            exact_time = Decimal(fields[0].strip().replace("D", "E").replace("d", "e"))
        except InvalidOperation as error:
            raise ResultsError("Unsupported LS-PrePost RBDOUT CSV exact time exponent") from error
        if previous_time is not None:
            if exact_time < previous_time:
                raise ResultsError("LS-PrePost RBDOUT CSV times must not decrease")
            duplicates += exact_time == previous_time
        previous_time = exact_time
        times.append(numbers[0])
        values.append([numbers[column+1]])
        data_lines.append(line_number)
    if header is None or not times:
        raise ResultsError("No complete LS-PrePost RBDOUT CSV header and data rows")
    return dict(
        backend="ls-prepost-csv-export", source_kind="lspp_csv_export", source_format="rbdout",
        time=times, ids=None, values=values,
        entity_metadata=dict(
            scope="single_export_trace", printed_export_entity_token=printed_token,
            id_mapping="mapping_unknown", entity_kind="unknown", export_title=title,
            source_header_line_number=header_line, component_index=column,
            sample_indices_1based=list(range(1, len(times)+1)), source_data_line_numbers=data_lines,
            duplicate_time_count=duplicates, sample_order="source row order; equal times preserved",
            frame="as exported; basis unknown; no transform", units="unknown; caller must declare",
            angular_units="unknown; caller must declare degrees or radians",
            validity="raw_unmasked", alive_mask_available=False, deletion_validity="unknown",
            resultants="independent stored columns; no norm calculation",
        ),
        # all_values contains only the 27 header strings, never an N-by-27 data matrix.
        source_column_names=dict(time=[header[0]], id=[], value=[header[column+1]], all_values=header[1:]),
        shards=[], repeated_times_dropped=0, duplicate_time_count=duplicates,
        warnings=["Export entity token has no certified node/group/part/PID mapping",
                  "Export units, angular units and coordinate basis are unknown; caller must declare units",
                  "Export has no alive/deletion mask; raw/unmasked validity is unknown"],
        merge="none; one explicit LS-PrePost CSV export; no sorting, deduplication or interpolation",
    )
