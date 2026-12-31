"""Independent arithmetic, rejection paths and optional genuine public workbook readbacks."""

import asyncio
import copy
import csv
import json
import math
import os
from pathlib import Path

import pytest

from examples.workflows import fair_train as client
from examples.workflows import fair_train_data as data
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.fringe_validation import digest
from ls_prepost_mcp.service import Service


def fixture():
    labels = dict(B="Width (mm)", D="Thickness (mm)", F="Initial Marked Gage Length (mm)", G="Area (mm²)",
                  I="Maximum Force (N)", O="Ultimate Tensile Strength (N/mm²)")
    summary = dict(B=4., D=2., F=50., G=8., I=24., O=3.)
    history = [dict(A=i, B=f, C=x, D=d, E=t) for i, (t, f, x, d) in enumerate([
        (0.021, -0.2, 0., -0.001), (0.040, 8., 1.5, 1.), (0.060, 24., 5.5, 5.),
        (0.083, 24., 8., 7.), (0.107, 1., 11., 10.)])]
    return labels, summary, data._HEADERS.copy(), history


def case():
    return data.Specimen(279, "fixture.xlsx", "0" * 64, *data._validate(*fixture()))


def test_true_conversion_uses_extension_through_first_force_maximum(tmp_path):
    record = case()
    assert (record.area, record.gauge, record.rows, len(record.loading)) == (8., 50., 5, 3)
    path = tmp_path / "measured.csv"
    with path.open("x", newline="", encoding="utf8") as f:
        writer = csv.writer(f)
        writer.writerow(("time", "load", "slide", "extension"))
        writer.writerows(record.loading)
    settings = Settings(tmp_path)
    result = Service(settings).curve_ops(**client.request(record, path))
    job = JobResult.model_validate(result)
    report = client.verify(record, tmp_path, path, digest(path), job)
    assert report["peak_mpa"] == 3 and report["strain_at_peak"] == .1
    assert report["selected_samples"] == 3 and report["excluded_after_peak"] == 2
    assert report["operation_metadata"]["extra_travel"]["parameters"]["alignment"] == "exact"
    paths = {item.metadata["curve"]: Path(item.path) for item in job.artifacts}
    for curve, expected in {"extra_travel": [.06, .5], "load_extension": [5., 24.], "engineering": [.1, 3.],
                            "engineering_percent": [10., 3.], "uniform_true": [math.log(1.1), 3.3]}.items():
        with paths[curve].open(encoding="utf8") as f:
            rows = list(csv.reader(f))
        assert len(rows) == 4 and list(map(float, rows[-1])) == pytest.approx(expected)
    paths["uniform_true"].write_text("wrong values\n", encoding="utf8")
    with pytest.raises(ValueError, match="Unbound artifact"):
        client.verify(record, tmp_path, path, digest(path), job)


@pytest.mark.parametrize("key, value, reason", [
    ("B", 0., "dimensions"), ("F", float("inf"), "dimensions"), ("G", 8.1, "area"),
    ("I", 24.001, "summary"), ("O", 3.001, "summary"),
])
def test_dimensions_and_independent_summary_must_agree(key, value, reason):
    labels, values, header, rows = fixture()
    values[key] = value
    with pytest.raises(ValueError, match=reason):
        data._validate(labels, values, header, rows)


@pytest.mark.parametrize("key, value, reason", [
    ("A", 2, "sample"), ("C", float("nan"), "Non-finite"), ("D", -50., "strain"), ("E", .021, "clock"),
])
def test_original_order_validity_and_diagnostic(key, value, reason):
    labels, values, header, rows = fixture()
    rows[1][key] = value
    with pytest.raises(ValueError, match=reason):
        data._validate(labels, values, header, rows)


def test_column_units_must_not_change_and_source_is_checked_before_decoding(tmp_path):
    labels, values, header, rows = fixture()
    with pytest.raises(ValueError, match="time in seconds"):
        data._validate(labels, values, {**header, "E": "Time (ms)"}, rows)
    path = tmp_path / "archive.zip"
    path.write_bytes(b"unknown source")
    with pytest.raises(ValueError, match="original FAIR Train"):
        asyncio.run(client.run(path, tmp_path / "new", [279], "compact"))
    assert not (tmp_path / "new").exists()
    with pytest.raises(ValueError, match="direct output"):
        asyncio.run(client.run(path, tmp_path, [279], "full"))
    with pytest.raises(ValueError, match="distinct"):
        list(data.read_archive(path, [279, 279]))


@pytest.mark.parametrize("kind", ["damaged", "misordered", "incomplete"])
def test_readback_requires_every_row_and_column(tmp_path, kind):
    record = case()
    content = [[x, y] for x, y in (r["load_extension"] for r in client._expected(record))]
    if kind == "damaged":
        content[1][1] = float("inf")
    elif kind == "misordered":
        content.reverse()
    else:
        content.pop()
    path = tmp_path / "load_extension.csv"
    with path.open("x", newline="", encoding="utf8") as f:
        writer = csv.writer(f)
        writer.writerow(["x", "y"])
        writer.writerows(content)
    with pytest.raises(ValueError):
        client._verify_csv(path, "load_extension", record)


def test_genuine_original_workbooks_and_both_mcp_profiles(tmp_path):
    source = os.getenv("LSPP_FAIR_TRAIN_ZIP")
    if not source:
        pytest.skip("Set LSPP_FAIR_TRAIN_ZIP to the FAIR Train v1 archive")
    summaries = []
    for profile in ("compact", "full"):
        out = tmp_path / profile
        result = asyncio.run(client.run(source, out, data.SPECIMENS, profile))
        assert json.loads((out / "summary.json").read_bytes()) == result
        assert result["archive_sha256"] == data.SHA256 and result["profile"] == profile
        assert len({c["job_id"] for c in result["tests"]}) == 11
        comparable = copy.deepcopy(result["tests"])
        for test in comparable:
            test.pop("job_id")
            assert len(test["files_sha256"]) == 5 and test["excluded_after_peak"] > 0
            assert abs(test["peak_n"] - test["reported_peak_n"]) <= .0005
            assert abs(test["peak_mpa"] - test["reported_uts_mpa"]) <= .0005
        summaries.append(comparable)
    assert summaries[0] == summaries[1]
