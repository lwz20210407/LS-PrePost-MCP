"""Small threshold fixtures prove bounded public metadata without large files."""
import csv
import hashlib
import json
from pathlib import Path

import pytest

import ls_prepost_mcp.results_target_tools as route
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.test_lspp_rbdout_csv_service import FIRST, HEADER, SECOND


def source_file(tmp_path, count, titled=False):
    records = [FIRST, SECOND, SECOND.replace("0,", "2,", 1), FIRST.replace("0,", "3,", 1)][:count]
    text = HEADER + "\n" + "\n".join(records) + "\n"
    if titled:
        text = "Unmapped export title\n" + "".join(line + ",\n" for line in text.splitlines())
    source = tmp_path / "explicit-export.csv"
    source.write_bytes(text.encode("utf-8"))
    return source


def extract(tmp_path, source):
    return Service(Settings(tmp_path)).extract_database(str(source), "rbdout", "x_displacement", "caller_units",
                                                       source_kind="lspp_csv_export")


@pytest.mark.parametrize("count", [1, 2, 3, 4])
@pytest.mark.parametrize("titled", [False, True])
def test_export_metadata_inline_boundary_and_exact_range_reconstruction(tmp_path, monkeypatch, count, titled):
    monkeypatch.setattr(route, "MAX_INLINE_EXPORT_SAMPLES", 2, raising=False)
    source = source_file(tmp_path, count, titled)
    before = source.read_bytes()
    result = extract(tmp_path, source)
    assert result["status"] == "succeeded", result["error"]
    data, meta = result["data"], result["data"]["entity_metadata"]
    assert data["row_count"] == data["state_count"] == count
    samples = list(range(1, count + 1))
    first_line = 3 if titled else 2
    physical_lines = list(range(first_line, first_line + count))
    if count <= 2:
        assert meta["sample_indices_1based"] == samples
        assert meta["source_data_line_numbers"] == physical_lines
        assert "sample_identity_encoding" not in meta and "sample_identity_ranges" not in meta
    else:
        assert "sample_indices_1based" not in meta and "source_data_line_numbers" not in meta
        assert meta["sample_identity_encoding"] == "contiguous_ranges_v1"
        ranges = meta["sample_identity_ranges"]
        assert ranges["count"] == count
        for name, expected in (("sample_indices_1based", samples), ("source_data_line_numbers", physical_lines)):
            stored = ranges[name]
            assert stored["step"] == 1
            reconstructed = [stored["first"] + offset * stored["step"] for offset in range(ranges["count"])]
            assert reconstructed == expected and stored["last"] == expected[-1]
        # Only a fixed-size range descriptor is returned, never hidden full arrays.
        assert len(json.dumps(ranges)) < 220
    assert meta["printed_export_entity_token"] == "90" and meta["id_mapping"] == "mapping_unknown"
    assert meta["deletion_validity"] == "unknown" and meta["alive_mask_available"] is False
    assert data["ids"] is None and data["backend"] == "ls-prepost-csv-export"
    artifact = result["artifacts"][0]
    output = Path(artifact["path"])
    with output.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.reader(stream))
    assert rows[0] == ["time", "x_displacement"]
    assert [[float(x) for x in row] for row in rows[1:]] == [[0., 4.], [0., -104.], [2., -104.], [3., 4.]][:count]
    assert len(rows) == count + 1 and len(result["artifacts"]) == 1
    assert artifact["sha256"] == hashlib.sha256(output.read_bytes()).hexdigest()
    assert source.read_bytes() == before


@pytest.mark.parametrize("defect", ["sample_gap", "source_gap", "count_mismatch", "bool_line", "header_offset"])
def test_export_range_encoding_validates_actual_identity_arrays(tmp_path, monkeypatch, defect):
    from ls_prepost_mcp.domain.results import lspp_rbdout_csv

    monkeypatch.setattr(route, "MAX_INLINE_EXPORT_SAMPLES", 2, raising=False)
    source = source_file(tmp_path, 3)
    original = lspp_rbdout_csv.read

    def damaged(*args, **kwargs):
        data = original(*args, **kwargs)
        meta = data["entity_metadata"]
        if defect == "sample_gap":
            meta["sample_indices_1based"][2] = 4
        elif defect == "source_gap":
            meta["source_data_line_numbers"][2] = 5
        elif defect == "count_mismatch":
            meta["source_data_line_numbers"].pop()
        elif defect == "bool_line":
            meta["sample_indices_1based"][0] = True
        else:
            meta["source_header_line_number"] = 2  # No title exists in this source.
            meta["source_data_line_numbers"] = [3, 4, 5]
        return data

    monkeypatch.setattr(lspp_rbdout_csv, "read", damaged)
    result = extract(tmp_path, source)
    assert result["status"] == "failed" and "sample identity" in result["error"]["message"]
    assert not result["artifacts"] and result["backend"] == "ls-prepost-csv-export"
    job_directory = tmp_path / "jobs" / result["job_id"]
    assert not (job_directory / "database.csv").exists()
