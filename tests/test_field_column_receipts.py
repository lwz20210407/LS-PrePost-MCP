"""Check all archived raw native field tables used in the D81 parser replay."""

import hashlib
import json
import subprocess
from pathlib import Path

from tests.history_columns_evidence import (
    FIELD_TABLE,
    PRIOR,
    TABLES,
    check_field_reader,
    check_history_source,
)

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
DIRECTORY = EV / "q03-serial-tensors"


def stamp(p):
    return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def encode(rows):
    payload = (json.dumps(sorted(rows), indent=2) + "\n").encode()
    return hashlib.sha256(payload).hexdigest()


def load():
    path = DIRECTORY / "columns-d81.json"
    assert stamp(path) == "6e510a9ebbd1d1006562e12af35e40ff4cb6fb416802373810420586afcbb025"
    data = json.loads(path.read_bytes())
    assert data["audit"] == "3c06b0c250660b8d0f0b12f9003fa90e90252727635773d8708b14a394ca1fad"
    assert data["native_executed"] is False and data["prior"] == stamp(DIRECTORY / "numeric-d80.json")
    return data


def test_replay_uses_the_verified_raw_field_parser():
    report = load()
    source = report["source"]
    assert source["head"] == "76d4aff0815fcca9292c0b0eeda88cc1c5389560"
    assert source["tree"] == "51ad174a6f1248a015d1743a34d9b63bbb04b678" and source["count"] == 1416
    assert source["snapshot"] == "61597f3e923a58ab6efbd2334ed4ba0672b389fb6824a7b3b53e0bdc37405ef4"
    assert report["modules"].keys() == {
        "native_field_table.py", "native_numbers.py", "native_results.py", "fringe_sampling.py",
    }
    check_history_source(TABLES, PRIOR[TABLES])
    for name, digest in report["modules"].items():
        path = "src/ls_prepost_mcp/" + name
        blob = subprocess.check_output(["git", "show", source["head"] + ":" + path], cwd=ROOT)
        assert hashlib.sha256(blob).hexdigest() == digest
        if path in {TABLES, FIELD_TABLE}:
            check_field_reader(source["head"], path, digest)
        else:
            assert digest == stamp(ROOT / path)


def test_d87_deleted_value_rule_preserves_raw_d81_tensor_and_layer_outputs():
    old = load()
    path = DIRECTORY / "columns-d87.json"
    assert stamp(path) == "c9d95a6a738ad64638113497cb9857e365591e30dbc2999cfad1f9e4971f14f3"
    new = json.loads(path.read_bytes())
    assert new["source"] == {
        "head": "2e4998599fdb097ba4cfb8c19fe66b69caec8efc",
        "tree": "c04e43ae26ff8fe01244d7f5dcd77d320facdecd",
        "snapshot": "9340a405f90f1396474d3010240961509933bec5d62175b08be3c8561cc0056b",
        "count": 1450,
    }
    assert new["native_executed"] is False
    assert new["audit"] == "01986a17a26f5eef0dda10ea8470baf3155d3e45901db4ede054a72dab02800f"
    assert all(new[key] == old[key] for key in ("Q02", "Q03", "prior"))
    assert new["modules"].keys() == old["modules"].keys()
    assert {name for name, value in new["modules"].items() if value != old["modules"][name]} == {
        "native_results.py", "native_field_table.py",
    }
    for name, value in new["modules"].items():
        key = "src/ls_prepost_mcp/" + name
        blob = subprocess.check_output(["git", "show", new["source"]["head"] + ":" + key], cwd=ROOT)
        assert hashlib.sha256(blob).hexdigest() == value
        if key == FIELD_TABLE:
            assert value == "f36cf9b57c10700c31defa53ca045f10d914e6e652b7087eb13a9066c6984408"
        else:
            assert value == stamp(ROOT / key)


def test_d88_rejects_bad_clock_syntax_without_changing_either_raw_corpus():
    old = json.loads((DIRECTORY / "columns-d87.json").read_bytes())
    path = DIRECTORY / "columns-d88.json"
    assert stamp(path) == "9a908a7ca4f4ac29d871c52ab54f8149c00d779ae45063a8468614d07c92eb23"
    new = json.loads(path.read_bytes())
    assert new["source"] == {
        "head": "8d347529ab5bb0f3a8c945791396e19cd263d5f5",
        "tree": "95ef8a989160443b20a71636855f0183eb29a328",
        "snapshot": "08ddb644e0b6aed8bb87dd572a314b05c06cb6b8d3d66959ebff0dbdf84b7164",
        "count": 1450,
    }
    assert new["native_executed"] is False
    assert new["audit"] == "41111d6eca7a91bd9512318bee08b840dc015d56d8da9e6d49da0ab1b437e893"
    assert all(new[key] == old[key] for key in ("Q02", "Q03", "prior"))
    assert new["modules"].keys() == old["modules"].keys() | {"tensor_batches.py"}
    assert {k for k, v in old["modules"].items() if v != new["modules"][k]} == {"native_field_table.py"}
    for name, value in new["modules"].items():
        key = "src/ls_prepost_mcp/" + name
        blob = subprocess.check_output(["git", "show", new["source"]["head"] + ":" + key], cwd=ROOT)
        assert hashlib.sha256(blob).hexdigest() == value == stamp(ROOT / key)


def test_replay_covers_every_raw_layer_and_tensor_job_including_ambiguities():
    report = load()
    archive = json.loads((EV / "q02-auto-point/host-d68.json").read_bytes())
    layers = [[r["tensor"], r["rows"], r["sha256"]] for r in archive["records"] if r["tensor"]]
    assert report["Q02"]["jobs"] == len(layers) == 42
    assert report["Q02"]["rows"] == sum(row[1] for row in layers) == 2346
    assert report["Q02"]["raw"] == encode(layers)

    rows, tensors = [], []
    observations = json.loads((DIRECTORY / "observations-d65.json").read_bytes())
    for obs in observations["measurements"].values():
        for batch in obs.get("batches", [obs]):
            uid = batch["job"] if "batches" in obs else obs["native_job"]
            rows.append([uid, batch.get("rows", obs["active"]), batch["native_csv_sha256"]])
            tensors.append([uid, batch["ordered_tensor_f64le_sha256"]])
    assert len({row[0] for row in [*layers, *rows]}) == 157
    assert report["Q03"]["jobs"] == len(rows) == 115
    assert report["Q03"]["rows"] == sum(row[1] for row in rows) == 97958
    assert report["Q03"]["raw"] == encode(rows)
    assert report["Q03"]["values"] == encode(tensors)
