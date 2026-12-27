"""Q12 per-state part sums are diagnostic; noncoincident samples are never paired."""

import copy
import csv
import json
from pathlib import Path

import pytest

from examples.workflows import energy_partition as client
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.results import energy, energy_readers
from ls_prepost_mcp.native_energy import identity
from ls_prepost_mcp.service import Service

GLOBAL = dict(time=[0., 1.], total_energy=[8., 10.], external_work=[0., 2.],
              kinetic_energy=[1., 5.], internal_energy=[7., 5.], hourglass_energy=[0., 0.])
PARTS = {
    91: dict(time=[0., 1.], kinetic_energy=[1e16, 2.], internal_energy=[2., 2.], hourglass_energy=[0., 0.]),
    19: dict(time=[0., 1.], kinetic_energy=[1., 2.], internal_energy=[4., 2.], hourglass_energy=[None, 0.]),
    54: dict(time=[0., 1.], kinetic_energy=[-1e16, 3.], internal_energy=[1., 1.], hourglass_energy=[0., 0.]),
}


def write(path, header, data):
    with path.open("w", encoding="utf8", newline="") as stream:
        csv.writer(stream).writerows([header, *data])


def fixture(tmp_path):
    result = energy.calculate_energy_balance(GLOBAL, PARTS)
    data = result["summary"]
    data["part_status"] = "read"
    paths = {name: tmp_path / name for name in client.ARTIFACTS}
    write(paths["energy_balance.csv"], energy.SERIES_HEADER, result["series_rows"])
    # Valid interleaving across parts. A part must still be in state order.
    rows = sorted(result["part_series_rows"], key=lambda r: r[0])
    write(paths["part_energy.csv"], energy.PART_HEADER, rows)
    return paths, data, rows


def test_signed_compensated_sums_missing_parts_and_measured_zeros(tmp_path):
    paths, summary, _ = fixture(tmp_path)
    target = tmp_path / "partition.csv"
    result = client.compare(paths, summary, target)
    with target.open(encoding="utf8", newline="") as stream:
        rows = {(r["component"], int(r["state"])): r for r in csv.DictReader(stream)}
    assert len(rows) == 2 * len(energy.PART_FIELDS)
    assert rows["kinetic_energy", 1]["parts_sum"] == "1.0"
    assert rows["kinetic_energy", 1]["global_minus_parts"] == "0.0"
    assert rows["kinetic_energy", 2]["global_minus_parts"] == "-2.0"
    assert result["kinetic_energy"]["largest_absolute_gap"] == dict(
        state=2, time=1., global_value=5., parts_sum=7., difference=-2.)
    assert rows["hourglass_energy", 1]["missing_parts"] == "1"
    assert rows["hourglass_energy", 1]["parts_sum"] == rows["hourglass_energy", 1]["global_minus_parts"] == ""
    assert rows["hourglass_energy", 2]["parts_sum"] == "0.0"
    assert result["hourglass_energy"]["compared"] == result["hourglass_energy"]["unavailable"] == 1
    assert result["eroded_kinetic_energy"] == dict(compared=0, unavailable=2, largest_absolute_gap=None)
    assert summary["passed"] is None
    with pytest.raises(FileExistsError):
        client.compare(paths, summary, target)


@pytest.mark.parametrize("mutation", ["unknown", "duplicate", "different", "nonfinite", "absent", "malformed"])
def test_different_part_table_never_yields_a_balance(tmp_path, mutation):
    paths, summary, rows = fixture(tmp_path)
    if mutation == "unknown":
        rows[0][1] = "099"
    elif mutation == "duplicate":
        rows[-1] = rows[0]
    elif mutation == "different":
        rows[-1][0] = 1.000000000001
    elif mutation == "nonfinite":
        rows[-1][2] = float("inf")
    elif mutation == "absent":
        rows.pop()
    else:
        rows[-1].pop()
    write(paths["part_energy.csv"], energy.PART_HEADER, rows)
    with pytest.raises(ValueError):
        client.compare(paths, summary, tmp_path / "partition.csv")
    assert not (tmp_path / "partition.csv").exists()


@pytest.mark.parametrize("issue", ["length", "missing_id", "missing_count", "part_state_count", "bad_time"])
def test_summary_cannot_relabel_the_population(tmp_path, issue):
    paths, summary, _ = fixture(tmp_path)
    if issue == "length":
        summary["sample_count"] += 1
    elif issue == "missing_id":
        summary["parts"]["19"]["part_id"] = 91
    elif issue == "missing_count":
        summary["parts"]["19"]["missing_samples"]["hourglass_energy"] = 0
    elif issue == "part_state_count":
        summary["parts"]["19"]["sample_count"] = 1
    else:
        summary["time_range"][1] = 2.
    with pytest.raises(ValueError):
        client.tables(paths, summary)


def test_confirm_reader_inputs_and_preserve_a_reported_threshold_exceedance(tmp_path, monkeypatch):
    source = tmp_path / "input" / "binout"
    source.parent.mkdir()
    source.write_bytes(b"mock-data")
    work = tmp_path / "work"
    service = Service(Settings(work, allowed_roots=(source.parent,)))
    monkeypatch.setattr(energy_readers, "read_binout_glstat", lambda _: copy.deepcopy(GLOBAL))
    monkeypatch.setattr(energy_readers, "read_binout_matsum", lambda _: copy.deepcopy(PARTS))
    limits = {"kinetic_ratio_limit": 0.5}
    response = service.check_energy(str(source), units="mJ", time_units="ms", input_format="binout", **limits)
    job = JobResult.model_validate(response)
    assert job.data["verdict"] == "exceeded" and job.status == "succeeded"
    files = {source: identity(source)}
    paths = client.inspect(job, work, source, files, False, limits, "mJ", "ms")
    assert json.loads(paths["summary.json"].read_bytes()) == job.data
    with pytest.raises(ValueError):
        client.inspect(job, work, source, files, True, limits, "mJ", "ms")
    with pytest.raises(ValueError):
        client.inspect(job, work, source, files, False, {"kinetic_ratio_limit": None}, "mJ", "ms")
    with pytest.raises(ValueError):
        client.inspect(job, work, source, {Path("other"): identity(source)}, False, limits, "mJ", "ms")
    with pytest.raises(ValueError, match="input changed"):
        client.inspect(job, work, source, {source: dict(identity(source), sha256=None)}, False, limits, "mJ", "ms")
    paths["energy_balance.csv"].write_bytes(b"changed")
    with pytest.raises(ValueError):
        client.inspect(job, work, source, files, False, limits, "mJ", "ms")
