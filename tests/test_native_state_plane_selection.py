"""G03.2 independently reconcile all state positions and plane selections with native SCL."""
import csv
import hashlib
import io
import json
import re
from pathlib import Path

PATH = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/g03-paired-sets/states.json"


def test_native_positions_explain_every_reference_and_deformed_selection():
    raw = PATH.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "a75617e161f53a731762765efd375cd7be8ac1f8f26c37267d1d90273107a075"
    data = json.loads(raw)
    assert data["source"] == {
        "head": "648be4db083f78f8b7304190093100e4593787ae",
        "tree": "5539dd7f3ac035c7c8cfbe19e358713a4439050a",
        "snapshot": "4cd698456e62e7d08a9dc6a5798407cd0c23349a9f89732956d5642c51e00e47",
        "count": 1286,
    }
    assert len(data["files"]) == 107
    assert sum(k.startswith("d3plot") for k in data["files"]) == 103
    assert "8e89e01394267a2b18dc314cc3b01461c5735839" in data["url"]
    selector = data["selector"]
    assert selector["state"] == 102 and selector["configuration"] == "deformed"
    pred = selector["predicate"]
    assert pred["operator"] == "intersection"
    assert pred["operands"] == [
        dict(kind="sets", set_type="node", ids=[20]),
        dict(kind="plane", origin=[77.5, 0, 0], normal=[1, 0, 0], side="positive", tolerance=0),
    ]
    points = data["points"]
    ids = points["ids"]
    assert len(ids) == len(set(ids)) == len(points["ref"]) == 17
    assert all(x == 75 for x, _, _ in points["ref"])
    assert [r["state"] for r in points["frames"]] == [1, 52, 102]
    records = list(csv.DictReader(io.StringIO(data["csv"])))
    native = {(int(row["entity_id"]), int(row["state"])): row for row in records}
    assert len(records) == len(native) == 51
    expected = {"keyword-set": ids, "keyword-plane": [], "reference-set": ids, "reference-plane": []}
    peak = 0.0
    for frame in points["frames"]:
        state = frame["state"]
        selected = []
        for node, reference, current in zip(ids, points["ref"], frame["xyz"], strict=True):
            row = native[node, state]
            assert float(row["time"]) == frame["time"]
            for axis, x, x0 in zip("xyz", current, reference, strict=True):
                assert float(row["state_node_" + axis]) == x
                peak = max(peak, abs(x - float(row["disp_" + axis]) - x0))
            if float(row["state_node_x"]) > 77.5:
                selected.append(node)
        assert selected == (ids if state == 102 else [])
        expected[f"{state}-set"] = ids
        expected[f"{state}-plane"] = selected
    assert peak <= 1e-5
    jobs = set()
    samples = data["samples"]
    assert [s["profile"] for s in samples[:2]] == ["full", "compact"]
    assert [s["version"]["file_version"] for s in samples[2:]] == [f"4.{n}.0.1" for n in range(10, 15)]
    for sample in samples:
        calls = sample["calls"]
        assert set(calls) == set(expected) | ({"native"} if "version" in sample else set())
        for label, call in calls.items():
            assert call["job"] not in jobs
            jobs.add(call["job"])
            assert re.fullmatch("[0-9a-f]{64}", call["receipt"])
            if label == "native":
                assert sample["rows"] == 51 and sample["peak"] == peak
                assert sample["hashes"]["native.csv"] == hashlib.sha256(data["csv"].encode()).hexdigest()
            else:
                assert call["ids"] == expected[label]
                assert call["status"] == ("succeeded" if label.startswith("keyword-") else "partial")
    assert len(jobs) == 75
