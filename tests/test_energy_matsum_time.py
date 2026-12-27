"""Q12 MATSUM non-monotonic and duplicate timestamp semantics.

Non-monotonic or duplicate MATSUM timestamps must not be treated as full success,
nor silently discard GLSTAT/MATSUM raw data or diagnostics.
"""
import csv
import json
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.results import ascii_matsum, energy, energy_readers, lasso_backend
from ls_prepost_mcp.domain.results.lasso_backend import MissingComponentError
from ls_prepost_mcp.service import Service

GLSTAT_VALID = (
    "time.... 0\ntotal energy.... 100\ninternal energy.... 100\nexternal work.... 0\n"
    "time.... 1\ntotal energy.... 100\ninternal energy.... 100\nexternal work.... 0\n"
    "time.... 2\ntotal energy.... 100\ninternal energy.... 100\nexternal work.... 0\n"
)

GLSTAT_EXCEEDED = (
    "time.... 0\ntotal energy.... 100\ninternal energy.... 100\nexternal work.... 0\n"
    "time.... 1\ntotal energy.... 50\ninternal energy.... 50\nexternal work.... 0\n"
)


def _run_ascii(tmp_path, matsum_text, *, glstat_text=GLSTAT_VALID, **kwargs):
    source = tmp_path / "glstat"
    source.write_text(glstat_text, encoding="ascii")
    (tmp_path / "matsum").write_text(matsum_text, encoding="ascii")
    service = Service(Settings(tmp_path / "jobs", allowed_roots=(tmp_path,)))
    raw = service.check_energy(str(source), "J", **kwargs)
    job = JobResult.model_validate_json(json.dumps(raw, allow_nan=False))
    manifest = json.loads((service.jobs.root / job.job_id / "job.json").read_text(encoding="utf-8"))
    part_csv = next(Path(a.path) for a in job.artifacts if Path(a.path).name == "part_energy.csv")
    with part_csv.open(encoding="utf-8", newline="") as stream:
        part_rows = list(csv.DictReader(stream))
    return job, manifest, part_rows


def test_ascii_matsum_nonmonotonic_time_degrades_to_partial_and_preserves_raw_rows(tmp_path):
    matsum = (
        "time = 0\nmat.#= 10 inten= 40 kinen= 0\nhgeng= 1\n"
        "time = 2\nmat.#= 10 inten= 42 kinen= 0\nhgeng= 2\n"
        "time = 1\nmat.#= 10 inten= 41 kinen= 0\nhgeng= 1.5\n"
    )
    job, manifest, rows = _run_ascii(tmp_path, matsum, residual_ratio_limit=0.01)
    assert job.status == "partial" and manifest["status"] == "partial"
    assert job.data["verdict"] == "incomplete" and job.data["passed"] is None
    assert job.data["global_verdict"] == "passed"
    assert job.data["time_monotonic"] is True
    assert job.data["parts_time_monotonic"] is False
    assert job.data["part_status"] == "incomplete"
    part = job.data["parts"]["10"]
    assert part["time_monotonic"] is False
    assert part["time_reversals"] == 1 and part["duplicate_time_count"] == 0
    assert any("nonmonotonic" in w.lower() and "part 10" in w for w in job.warnings)
    assert len(job.artifacts) == 3
    assert [(float(r["time"]), int(r["part_id"]), float(r["internal_energy"]), float(r["hourglass_energy"]))
            for r in rows] == [(0.0, 10, 40.0, 1.0), (2.0, 10, 42.0, 2.0), (1.0, 10, 41.0, 1.5)]


def test_ascii_matsum_nonmonotonic_without_thresholds_is_still_partial(tmp_path):
    matsum = (
        "time = 0\nmat.#= 10 inten= 40\n"
        "time = 2\nmat.#= 10 inten= 42\n"
        "time = 1\nmat.#= 10 inten= 41\n"
    )
    job, manifest, rows = _run_ascii(tmp_path, matsum)
    assert job.status == "partial" and manifest["status"] == "partial"
    assert job.data["verdict"] == "metrics_only_no_thresholds" and job.data["passed"] is None
    assert "global_verdict" not in job.data
    assert job.data["part_status"] == "incomplete" and job.data["parts_time_monotonic"] is False
    assert [float(r["time"]) for r in rows] == [0.0, 2.0, 1.0]


@pytest.mark.parametrize(
    "matsum,expected_ie,expected_hg",
    [
        (
            "time = 0\nmat.#= 10 inten= 40\nhgeng= 1\n"
            "time = 1\nmat.#= 10 inten= 45\nhgeng= 2\n"
            "time = 1\nmat.#= 10 inten= 45\nhgeng= 2\n"
            "time = 2\nmat.#= 10 inten= 50\nhgeng= 3\n",
            [40.0, 45.0, 45.0, 50.0],
            ["1.0", "2.0", "2.0", "3.0"],
        ),
        (
            "time = 0\nmat.#= 10 inten= 40\nhgeng= 1\n"
            "time = 1\nmat.#= 10 inten= 45\nhgeng= 2\n"
            "time = 1\nmat.#= 10 inten= 48\n"
            "time = 2\nmat.#= 10 inten= 50\nhgeng= 3\n",
            [40.0, 45.0, 48.0, 50.0],
            ["1.0", "2.0", "", "3.0"],
        ),
        (
            "time = 0\nmat.#= 10 inten= 40\nhgeng= 1\n"
            "time = 1\nmat.#= 10 inten= 45\nhgeng= 2\nmat.#= 10 inten= 47\nhgeng= 2.5\n"
            "time = 2\nmat.#= 10 inten= 50\nhgeng= 3\n",
            [40.0, 45.0, 47.0, 50.0],
            ["1.0", "2.0", "2.5", "3.0"],
        ),
    ],
    ids=["dup-block-identical", "dup-block-different-and-sparse", "dup-part-in-same-block"],
)
def test_ascii_matsum_duplicate_timestamps_degrade_status_and_preserve_all_rows(
    tmp_path, matsum, expected_ie, expected_hg
):
    job, manifest, rows = _run_ascii(tmp_path, matsum, residual_ratio_limit=0.01)
    assert job.status == "partial" and manifest["status"] == "partial"
    assert job.data["verdict"] == "incomplete" and job.data["passed"] is None
    assert job.data["global_verdict"] == "passed"
    assert job.data["part_status"] == "incomplete" and job.data["parts_time_monotonic"] is False
    part = job.data["parts"]["10"]
    assert part["time_monotonic"] is False
    assert part["time_reversals"] == 0 and part["duplicate_time_count"] == 1
    assert any("duplicate timestamps" in w.lower() and "part 10" in w for w in job.warnings)
    assert [float(r["time"]) for r in rows] == [0.0, 1.0, 1.0, 2.0]
    assert [float(r["internal_energy"]) for r in rows] == expected_ie
    assert [r["hourglass_energy"] for r in rows] == expected_hg


def test_matsum_restart_overlap_reports_both_reversals_and_nonadjacent_duplicates(tmp_path):
    matsum = (
        "time = 0\nmat.#= 10 inten= 40\n"
        "time = 1\nmat.#= 10 inten= 45\n"
        "time = 2\nmat.#= 10 inten= 50\n"
        "time = 1\nmat.#= 10 inten= 46\n"
        "time = 2\nmat.#= 10 inten= 52\n"
    )
    job, _, rows = _run_ascii(tmp_path, matsum)
    assert job.status == "partial"
    part = job.data["parts"]["10"]
    assert part["time_monotonic"] is False
    assert part["time_reversals"] == 1 and part["duplicate_time_count"] == 2
    assert any("nonmonotonic" in w.lower() for w in job.warnings)
    assert any("duplicate timestamps" in w.lower() for w in job.warnings)
    assert [(float(r["time"]), float(r["internal_energy"])) for r in rows] == [
        (0.0, 40.0), (1.0, 45.0), (2.0, 50.0), (1.0, 46.0), (2.0, 52.0),
    ]


def test_matsum_mixed_valid_and_anomalous_parts_preserves_per_part_diagnostics(tmp_path):
    matsum = (
        "time = 0\nmat.#= 10 inten= 40\nmat.#= 90 inten= 60\n"
        "time = 1\nmat.#= 10 inten= 45\nmat.#= 10 inten= 47\nmat.#= 90 inten= 55\n"
        "time = 2\nmat.#= 10 inten= 50\nmat.#= 90 inten= 50\n"
    )
    job, _, rows = _run_ascii(tmp_path, matsum, residual_ratio_limit=0.01)
    assert job.status == "partial" and job.data["parts_time_monotonic"] is False
    assert job.data["parts"]["10"]["time_monotonic"] is False
    assert job.data["parts"]["10"]["duplicate_time_count"] == 1
    assert job.data["parts"]["90"]["time_monotonic"] is True
    assert job.data["parts"]["90"]["time_reversals"] == 0
    assert job.data["parts"]["90"]["duplicate_time_count"] == 0
    assert [int(r["part_id"]) for r in rows].count(10) == 4
    assert [int(r["part_id"]) for r in rows].count(90) == 3


def test_matsum_time_anomaly_never_masks_glstat_threshold_exceedance(tmp_path):
    matsum = (
        "time = 0\nmat.#= 10 inten= 40\n"
        "time = 2\nmat.#= 10 inten= 42\n"
        "time = 1\nmat.#= 10 inten= 41\n"
    )
    job, _, _ = _run_ascii(tmp_path, matsum, glstat_text=GLSTAT_EXCEEDED, residual_ratio_limit=0.01)
    assert job.status == "partial"
    assert job.data["verdict"] == "exceeded" and job.data["passed"] is False
    assert job.data["part_status"] == "incomplete" and job.data["parts_time_monotonic"] is False


@pytest.mark.parametrize(
    "times,values,exp_rev,exp_dup",
    [
        ([0.0, 2.0, 1.0], [[40.0, 60.0], [42.0, 58.0], [41.0, 59.0]], 1, 0),
        ([0.0, 1.0, 1.0, 2.0], [[40.0, 60.0], [45.0, 55.0], [48.0, 52.0], [50.0, 50.0]], 0, 1),
    ],
    ids=["binout-nonmonotonic", "binout-duplicate"],
)
def test_binout_matsum_time_anomalies_degrade_to_partial_and_preserve_raw_rows(
    tmp_path, monkeypatch, times, values, exp_rev, exp_dup
):
    source = tmp_path / "binout"
    source.write_bytes(bytes([8, 8, 8, 1, 1, 0, 0, 0]))

    def fake_curves(path, database, component, branch=None, shard=None):
        if database == "glstat":
            if component == "time":
                return {"time": [0.0, 1.0, 2.0], "values": [0.0, 1.0, 2.0], "ids": None}
            if component in ("total_energy", "internal_energy"):
                return {"time": [0.0, 1.0, 2.0], "values": [100.0, 100.0, 100.0], "ids": None}
            if component == "external_work":
                return {"time": [0.0, 1.0, 2.0], "values": [0.0, 0.0, 0.0], "ids": None}
            raise MissingComponentError("not recorded")
        if database == "matsum":
            if component == "time":
                return {"time": times, "values": times, "ids": [10, 90]}
            if component == "internal_energy":
                return {"time": times, "values": values, "ids": [10, 90]}
            raise MissingComponentError("not recorded")
        raise MissingComponentError(database)

    monkeypatch.setattr(lasso_backend, "binout_curves", fake_curves)
    service = Service(Settings(tmp_path / "jobs", allowed_roots=(tmp_path,)))
    raw = service.check_energy(str(source), "J", input_format="binout", residual_ratio_limit=0.01)
    job = JobResult.model_validate_json(json.dumps(raw, allow_nan=False))
    assert job.status == "partial"
    assert job.data["verdict"] == "incomplete" and job.data["global_verdict"] == "passed"
    assert job.data["part_status"] == "incomplete" and job.data["parts_time_monotonic"] is False
    for pid in ("10", "90"):
        assert job.data["parts"][pid]["time_monotonic"] is False
        assert job.data["parts"][pid]["time_reversals"] == exp_rev
        assert job.data["parts"][pid]["duplicate_time_count"] == exp_dup
    part_csv = next(Path(a.path) for a in job.artifacts if Path(a.path).name == "part_energy.csv")
    with part_csv.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [float(r["time"]) for r in rows if r["part_id"] == "10"] == times
    assert [float(r["internal_energy"]) for r in rows if r["part_id"] == "10"] == [v[0] for v in values]


@pytest.mark.parametrize("bad_time", [[], [0.0, float("nan")], [0.0, float("inf")]])
def test_structurally_invalid_matsum_time_axis_still_raises(bad_time):
    energies = {"time": [0.0, 1.0], "internal_energy": [100.0, 100.0]}
    parts = {10: {"time": bad_time, "internal_energy": [40.0] * len(bad_time)}}
    with pytest.raises(energy.EnergyBalanceError, match="invalid time axis"):
        energy.calculate_energy_balance(energies, parts=parts)


def test_q06_strict_ascii_matsum_reader_remains_fail_closed(tmp_path):
    source = tmp_path / "matsum"
    source.write_text(
        "time = 0\nmat.#= 10 inten= 40 kinen= 0 hgeng= 1\n"
        "time = 1\nmat.#= 10 inten= 45 kinen= 0 hgeng= 2\n"
        "time = 1\nmat.#= 10 inten= 45 kinen= 0 hgeng= 2\n",
        encoding="ascii",
    )
    with pytest.raises(ValueError, match="strictly increasing"):
        ascii_matsum.read(source, "internal_energy")
    assert energy_readers.read_ascii_matsum(source)[10]["time"] == [0.0, 1.0, 1.0]
