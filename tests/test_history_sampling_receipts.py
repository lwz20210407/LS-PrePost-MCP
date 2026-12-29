"""Check host replays against the original native files and the five wrong-point controls."""

import json
import re

from tests.history_columns_evidence import D81, FIELD_TABLE, TABLES, check_field_reader
from tests.history_host_evidence import ROOT, digest
from tests.nonfield_reader_evidence import BINOUT, assert_binout_source
from tests.results_help_evidence import check_entry_source

D3 = ROOT / "docs/decisions/evidence/q05-d3plot-histories"
MPP = D3.parent / "q05-native-mpp"
SOURCE = "76d4aff0815fcca9292c0b0eeda88cc1c5389560"


def replay(folder, checksum, job_ids):
    path = folder / "host-d81.json"
    assert digest(path) == checksum
    previous = json.loads((folder / "host-d65.json").read_bytes())
    data = json.loads(path.read_bytes())
    assert data.keys() == previous.keys()
    assert data["task"] == "Q05" and data["native_executed"] is data["solver_executed"] is False
    assert data["previous_sha256_lf"] == digest(folder / "observations-d56.json")
    assert data["source"] == {
        "candidate": False, "head": SOURCE, "tree": "51ad174a6f1248a015d1743a34d9b63bbb04b678",
        "snapshot": "61597f3e923a58ab6efbd2334ed4ba0672b389fb6824a7b3b53e0bdc37405ef4",
        "pins": previous["source"]["pins"] | D81,
    }
    for filename, sha in data["source"]["pins"].items():
        if filename == BINOUT:
            assert_binout_source(ROOT / filename, sha)
        elif filename in {TABLES, FIELD_TABLE}:
            check_field_reader(SOURCE, filename, sha)
        else:
            check_entry_source(ROOT / filename, sha)
    assert data["groups"].keys() == previous["groups"].keys()
    for key, group in data["groups"].items():
        prior = previous["groups"][key]
        assert group == dict(prior, cases=group["cases"])
        for row, old in zip(group["cases"], prior["cases"], strict=True):
            assert row == dict(old, host=row["host"])
            for job in (row["host"], old["host"]):
                assert re.fullmatch("[a-f0-9]{32}", job) and job not in job_ids
                job_ids.add(job)
    return data["groups"]


def test_all_host_curves_and_sampling_limits():
    ids = set()
    groups = replay(D3, "21d36b1548fbdb6f09b02d17de57327881800224a4382ad1377dfebd9982482b", ids)
    mpp = replay(MPP, "634c81d29446db3c8ef9999a6304ba8291fb187c7c4e6be2c3f729edbb53b3da", ids)
    assert len(ids) == 116
    parts = [row for group in mpp.values() for row in group["cases"]]
    assert len(parts) == 28 and sum(len(row["curve_csv"]) for row in parts) == 52
    assert sum(row["samples"] for row in parts) == 41656
    assert all(row["max_time_error"] == row["max_abs_error"] == row["mismatches"] == 0 for row in parts)
    path = D3 / "sampling-d81.json"
    assert digest(path) == "792f9e34d70b7582f033050f825f54da3c77a5f907aa7886d0939ce4fc80cecd"
    samples = json.loads(path.read_bytes())
    controls = {item["host"]: item for item in samples}
    assert len(controls) == len(samples) == 30
    assert list(groups) == [f"d4{i}" for i in range(10, 15)]
    total = 0
    for key, group in groups.items():
        expected = (("node", None), ("solid", "mid"), ("shell1", "mid"), ("shell2", "inner"),
                    ("shell5", "outer"), ("shell3", "mid"))
        for row, (case, layer) in zip(group["cases"], expected, strict=True):
            control = controls.pop(row["host"])
            point = None
            if layer:
                point = {
                    "kind": "stored_point", "index": 1 if case == "solid" else int(case[-1]),
                    "count": 1 if case == "solid" else 5, "native_layer_equivalence": "not inferred",
                }
            assert control == {
                "case": case, "group": key, "zero_states": [1], "host": row["host"], "reference": row["reference"],
                "sampling": point, "native_selection": layer, "agrees": case != "shell3",
                "native_csv_sha256": row["native_csv"],
            }
            if case == "shell3":
                assert row["mismatches"] == 12 and row["samples"] == 14
            else:
                assert row["mismatches"] == 0
            total += row["samples"]
    assert not controls and total == 600
