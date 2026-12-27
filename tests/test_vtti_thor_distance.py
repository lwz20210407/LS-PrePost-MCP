"""Reconstruct six host histories, both trajectories and VTTI's own distance export."""

import csv
import hashlib
import io
import json
import math
import re
import struct
import zlib
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/q03-vtti-d3plot"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load():
    data = (FOLDER / "external-distance.json").read_bytes().replace(b"\r\n", b"\n")
    assert sha(data) == "2b67c29b22dc4d576e45fb33e960d8aac835a370804623b511f8590076add814"
    item = json.loads(data)
    base = (FOLDER / "measurements.json").read_bytes().replace(b"\r\n", b"\n")
    assert sha(base) == item["family"] == "5aa25cefbb25ea014ad021fafcffa45ec49d6f6e3209b888f6295e8cf776ee70"
    return item, json.loads(base)


def csv_bytes(rows):
    stream = io.StringIO(newline="")
    csv.writer(stream, lineterminator="\r\n").writerows(rows)
    return stream.getvalue().encode("ascii")


def rounded(value, printed):
    expected = Decimal(printed)
    return Decimal.from_float(value).quantize(expected, rounding=ROUND_HALF_UP) == expected


def single(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def test_dual_node_histories_bind_original_archived_trajectory_and_six_files():
    data, model = load()
    assert data["schema"] == 1 and data["native_executed"] is data["solver_executed"] is False
    assert data["head"] == model["head"] and data["tree"] == model["tree"]
    assert data["license"] == model["archive"]["license"] == "CC0 1.0"
    assert data["doi"] == model["archive"]["doi"] == "10.15787/VTT1/D9UA9N"
    assert data["source_sha"] == model["archive"]["source_sha"]
    assert data["source_numbering"] == model["numbering"]["numbering_offset"]
    assert data["ids"] == [50129815, 50108462] and data["ordinals"] == [165643, 144290]
    assert data["unit_policy"] == "as_stored"
    assert [r["profile"] for r in data["jobs"]] == ["full", "compact", "full"]
    jobs = {r["job"] for r in model["jobs"].values()}
    files = set()
    assert len(model["times"]) == 60 and len(jobs) == 13
    for axis, job in zip("xyz", data["jobs"], strict=True):
        assert job["component"] == "displacement_" + axis
        assert job["job"] not in jobs and re.fullmatch("[a-f0-9]{32}", job["job"])
        jobs.add(job["job"])
        assert all(re.fullmatch("[a-f0-9]{64}", job[k]) for k in ("manifest", "reply"))
        assert len(job["files"]) == len(job["values"]) == 2
        for expected, values in zip(job["files"], job["values"], strict=True):
            assert values[0] == 0 and len(values) == 60 and all(math.isfinite(v) for v in values)
            rows = [("time", "value"), *zip(model["times"], values, strict=True)]
            assert expected == sha(csv_bytes(rows))
            files.add(expected)
    assert len(jobs) == 16 and len(files) == 6


def test_public_distance_table_is_reproducible_from_all_360_displacements():
    data, model = load()
    export, command = data["reference"]
    assert export in model["archive"]["reference_files"] and command in model["archive"]["reference_files"]
    prefix = "T2_Injury_Risk/TL5CMB2_last/THOR/results/"
    assert export["path"] == prefix + "chestleft.csv" and command["path"] == prefix + "lspost.cfile"
    title = "LS-DYNA THOR-NT model mm kg kN ms".ljust(72)
    lines = [[title, "", "", "", ""], ["time", "50129815-50108462", "", "", ""]]
    changes = []
    for i, (time, printed) in enumerate(zip(model["times"], data["xy"], strict=True)):
        coordinates = [
            [v + job["values"][n][i] for v, job in zip(initial, data["jobs"], strict=True)]
            for n, initial in enumerate(data["coordinates"])
        ]
        assert all(single(v) == v for point in coordinates for v in point)
        dx, dy, dz = (single(v - w) for v, w in zip(*coordinates, strict=True))
        total = single(single(single(dx * dx) + single(dy * dy)) + single(dz * dz))
        value = single(math.sqrt(total))
        if i == 0:
            start, first_exact = value, math.dist(*coordinates)
            assert rounded(start, data["baseline"])
        change = single(value - start)
        changes.append(change)
        t, length, delta = printed
        assert rounded(time, t) and rounded(value, length) and rounded(change, delta)
        assert rounded(math.dist(*coordinates), length)
        assert rounded(math.dist(*coordinates) - first_exact, delta)
        peak = data["max_shortening"]
        if i + 1 == peak["state"]:
            assert time == peak["time"] and change == peak["delta32"]
            assert math.isclose(math.dist(*coordinates) - first_exact, peak["delta64"], rel_tol=0, abs_tol=1e-12)
        lines.append([t, length, data["baseline"], delta, "" if i else peak["printed"]])
    assert len(changes) == 60 and changes.index(min(changes)) + 1 == peak["state"] == 18
    assert rounded(min(changes), peak["printed"]) and peak["printed"] == "-26.30522919"
    result = csv_bytes(lines)
    assert len(result) == export["uncompressed"] and zlib.crc32(result) == export["crc32"]
    assert sha(result) == export["sha256"]
