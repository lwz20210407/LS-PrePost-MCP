"""Join the four independent A08 CSV outputs without relying on native row order."""

import asyncio
import csv
import io
from pathlib import Path

import pytest

from examples.workflows import shell_part_quality as client
from examples.workflows import shell_quality_reference as ref

MODEL = Path(__file__).resolve().parents[1] / "examples/native/quality/shells.k"


@pytest.fixture
def source():
    pytest.importorskip("ansys.dyna.core")
    shells, _ = ref.read_part(MODEL, 11)
    tables = {}
    for key in client.NAMES:
        rows = ref.reference(MODEL, key, {"part_id": 11})[key + ".csv"]
        tables[key] = [list(map(str, row)) for row in reversed(rows)]
    return shells, tables


def test_reversed_native_rows_and_shared_edges(source):
    shells, tables = source
    rows = client.merge(shells, 11, tables)
    assert [int(row[0]) for row in rows] == sorted(shells)
    indexed = {int(row[0]): dict(zip(client.COLUMNS, row, strict=True)) for row in rows}
    assert indexed[205]["orientation"] == "-1" and indexed[205]["representative_id"] == "101"
    assert indexed[101]["nonmanifold_edges"] == 4
    assert sum(row["free_edges"] for row in indexed.values()) == 14
    assert sum(row["winding_conflicts"] for row in indexed.values()) == 2
    assert indexed[409]["warpage_deg"] == ""
    assert float(indexed[607]["warpage_deg"]) == pytest.approx(60)
    stats = client.extremes(rows)
    assert stats["warpage_deg"] == {"value": 180.0, "first_id": 811, "ties": 1}
    assert stats["min_scaled_jacobian"]["value"] == pytest.approx(-0.8)
    assert stats["min_scaled_jacobian"]["first_id"] == 811


def test_all_triangles_and_equal_minimum():
    # No diagonal warpage for triangles. Resolve tied IDs independently of input order.
    records = [(str(eid), "2", "3", str(eid), "1", "1", 3, 0, 0, "45", "90", "0.7071", "")
               for eid in (44, 3)]
    stats = client.extremes(records)
    assert stats["warpage_deg"] is None
    assert stats["min_angle_deg"] == {"value": 45.0, "first_id": 3, "ties": 2}


@pytest.mark.parametrize("error", ["repeated", "missing", "foreign", "extra", "wrong_id", "part", "arity"])
def test_refuse_mixups(source, error):
    shells, tables = source
    edges = tables[ref.EDGE]
    if error == "repeated":
        edges.append(edges[0])
    elif error == "missing":
        edges.pop()
    elif error == "foreign":
        edges[0][0] = "2"
    elif error == "extra":
        edges.append(["11", "100", "101", *edges[0][3:]])
    elif error == "wrong_id":
        tables[ref.CORNER][0][0] = "76"
    elif error == "part":
        tables[ref.WARP][0][1] = "13"
    else:
        tables[ref.DUP][0][2] = "7"
    with pytest.raises(ValueError):
        client.merge(shells, 11, tables)


@pytest.mark.parametrize("bad", ["none", "reused", "version", "hash", "input", "model", "exe"])
def test_collect_or_reject_changed_sources(source, tmp_path, bad):
    _, tables = source
    model = tmp_path / "input.k"
    model.write_bytes(MODEL.read_bytes())
    checksum = client.digest(model)
    runs = []
    for n, (key, rows) in enumerate(tables.items()):
        job = tmp_path / "jobs" / str(n)
        job.mkdir(parents=True)
        (job / "input_data").write_bytes(model.read_bytes())
        path = job / (key + ".csv")
        with path.open("w", encoding="ascii", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(ref.HEADERS[key].split(","))
            writer.writerows(rows)
        runs.append(dict(job_id=str(n), recipe=key, file_version="fixture", parameters={"part_id": 11},
                         model_sha256=checksum, sha256={path.name: client.digest(path)}))
    exe = Path(__file__)
    args = (tmp_path, runs, model, checksum, 11, client.digest(exe), exe)
    if bad == "none":
        data, extrema, size = client.collect(*args)
        assert size == 9 and extrema["min_scaled_jacobian"]["first_id"] == 811
        assert len(list(csv.DictReader(io.StringIO(data.decode("ascii"))))) == 9
        return
    if bad == "reused":
        runs[-1]["job_id"] = "0"
    elif bad == "version":
        runs[0]["file_version"] = "other"
    elif bad == "hash":
        path.write_bytes(path.read_bytes() + b"\n")
    elif bad == "input":
        (job / "input_data").write_bytes(b"replacement")
    elif bad == "model":
        model.write_bytes(model.read_bytes() + b"\n")
    else:
        args = (*args[:-2], "f" * 64, exe)
    with pytest.raises(ValueError):
        client.collect(*args)


@pytest.mark.parametrize("part_id", [22, 0, True, 47])
def test_bad_part_before_session(tmp_path, part_id):
    pytest.importorskip("ansys.dyna.core")
    output = tmp_path / "never"
    with pytest.raises(ValueError):
        asyncio.run(client.run(MODEL, part_id, output, Path(__file__)))
    assert not output.exists()
