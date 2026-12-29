"""Q03 native point resolution, CSV/NPZ round-trip and ambiguous control on public d3plots."""

import hashlib
import json
import subprocess
from pathlib import Path

from tests.fringe_archive_evidence import assert_current_sampling
from tests.history_columns_evidence import check_tensor_batches

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
PRIOR = EV / "q03-automatic-layer/observations.json"
PREVIOUS = PRIOR.with_name("observations-d23.json")
LAST = PRIOR.with_name("observations-d34b.json")
RECEIPTS = PRIOR.with_name("observations-d35b.json")
DATA = json.loads(RECEIPTS.read_bytes())
INPUTS = json.loads((EV / "q02-fringe-display/titles.json").read_bytes())["sources"]


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_automatic_tensor_receipts_are_bound_to_reader_and_native_sampling():
    assert digest(PRIOR) == "2d9777432ddbc2d06cfe8da31966d5ef84efcffad9a89c94f27de5f57bf1867b"
    prior = json.loads(PRIOR.read_bytes())
    previous = json.loads(PREVIOUS.read_bytes())
    assert prior["tree"] == "02a7f72df8c384595825eb7d9de44cc3e5f028b4"
    assert digest(PREVIOUS) == "00c4481b2948156f1f4d12b86ca31a67985e2cb9f9535300a2ea4ee0c449af07"
    assert previous["head"] == "76a39ca33175919c4687caa6ad59f5d7af8fdf6f"
    assert previous["tree"] == "adbb19e41120596e44ecde9ebf22973791783bca"
    assert previous["source_snapshot_sha256"] == "661546d1b1a26d7c31dd4fd0714c3be929608a397f340b525e379f302bf44638"
    assert previous["source_files"] == 1085
    assert previous["prior_receipts_sha256_lf"] == digest(PRIOR)
    last = json.loads(LAST.read_bytes())
    assert last["prior_receipts_sha256_lf"] == digest(PREVIOUS)
    assert digest(LAST) == "73548b65744cd60cc67f9e17d0ba6026abe86d4839233277317325b7bb6b35bc"
    assert last["head"] == "b946e7b515ffe656b47f4b25f36d8f148b241640"
    assert last["tree"] == "f3fdeb79e4812d94d75025cc13fa8c25a0e22401"
    assert last["source_snapshot_sha256"] == "56e84cec7e53f2d1d6753b0d173b2165d2ae8b1bf536475063dc1daefbe1212b"
    assert last["source_files"] == 1181
    assert DATA["prior_receipts_sha256_lf"] == digest(LAST)
    assert digest(RECEIPTS) == "08c08814722cf63f53e68731333e084bd4f826f60e7f325375252d17f8b923e4"
    assert DATA["head"] == "65c6664aa31bd18ea0d82a476e1b49158b7da6cd"
    assert DATA["tree"] == "6361b011f11d0a5d4bbb301c132638fed6a5238c"
    assert DATA["source_snapshot_sha256"] == "4fe13d201ff17c7627394d750de59fbe4b58796e8fdab86a9abd84b515731937"
    assert DATA["source_files"] == 1188
    for history in (prior, previous, last):
        for old, current in zip(history["runs"], DATA["runs"], strict=True):
            assert old.keys() == current.keys()
            assert {k for k in old if old[k] != current[k]} == {"job", "native_job"}
    jobs = [r[k] for history in (prior, previous, last, DATA) for r in history["runs"] for k in ("job", "native_job")]
    assert len(jobs) == len(set(jobs)) == 48
    assert DATA["modules_sha256_lf"].keys() == {
        "field_metrics_tools.py", "tensor_field.py", "fringe_sampling.py",
        "tensor_batches.py", "tensor_batch_shell.py",
        "domain/results/lasso_backend.py", "domain/results/export.py",
    }
    current = EV / "q03-serial-tensors/observations-d65.json"
    assert digest(current) == "6333f11cfac0a629e798917c88a9a88e6dec449df0bc81f0330704499fe9ff8b"
    identity = json.loads(current.read_bytes())["source_identity"]
    for rel, value in DATA["modules_sha256_lf"].items():
        name = "src/ls_prepost_mcp/" + rel
        historical = subprocess.check_output(["git", "show", DATA["head"] + ":" + name], cwd=ROOT)
        assert hashlib.sha256(historical.replace(b"\r\n", b"\n")).hexdigest() == value
        if rel == "fringe_sampling.py":
            assert_current_sampling(ROOT / name, identity[name])
        elif rel == "tensor_batches.py":
            check_tensor_batches(json.loads(current.read_bytes())["head"], identity[name])
        else:
            assert digest(ROOT / name) == identity[name]


def test_registered_automatic_layer_roundtrips_cover_each_build_and_all_selectors():
    rows = DATA["runs"]
    assert len(rows) == 6
    assert len({r[k] for r in rows for k in ("job", "native_job")}) == 12
    assert len({r["executable_sha256"] for r in rows}) == 5
    passed = [r for r in rows if r["status"] == "succeeded"]
    assert len(passed) == 5
    assert [(r["version"], r["parameters"]["native_sampling"], r["profile"]) for r in passed] == [
        ("4.10.0.1", "inner", "full"),
        ("4.11.0.1", "mid", "compact"),
        ("4.12.0.1", "outer", "compact"),
        ("4.13.0.1", "mid", "full"),
        ("4.14.0.1", "outer", "compact"),
    ]
    assert sum(r["active"] * len(r["components"]) for r in passed) == 2250
    for r in passed:
        request, sampling = r["parameters"], r["sampling"]
        layer = request["native_sampling"]
        index = {"mid": 1, "inner": 2, "outer": 3}[layer]
        assert r["family_sha256"] == INPUTS["uqpy"]["family_sha256"] and r["volumes"] == 3
        assert (request["family"], request["quantity"], request["units"]) == ("shell", "stress", "as_stored")
        assert request["state"] == 40 and r["time"] == 38.0006103515625
        assert request["output_format"] == "both" and request["native_check"] is True
        assert request["stored_point"] == sampling["requested_stored_point"] == "auto"
        assert sampling["native_layer"] == layer and sampling["index"] == index
        assert r["components"] == ["sxx", "syy", "szz", "sxy", "syz", "szx"]
        assert r["coordinate_system"] == "as stored"
        assert request["mask"] == r["mask_policy"]["mode"] == "alive"
        assert r["mask_policy"]["deletion_status"] == "stored" and r["mask_policy"]["excluded"] == 0
        assert r["active"] == r["mask_policy"]["rows"] == 75
        assert r["matches"] == [index] and r["max_abs_error"] == 0
        assert r["mismatched"] == [0 if i == index else 75 for i in (1, 2, 3)]
    for key in ("native_csv_sha256", "csv_sha256", "npz_sha256", "ordered_tensor_f64le_sha256"):
        assert len({r[key] for r in passed}) == 3
        assert passed[1][key] == passed[3][key] and passed[2][key] == passed[4][key]
    assert len({r["ordered_ids_i64le_sha256"] for r in passed}) == 1


def test_automatic_nonunique_native_tensor_is_not_an_export():
    row, = [r for r in DATA["runs"] if r["status"] == "failed"]
    assert row["version"] == "4.14.0.1" and row["profile"] == "full"
    assert row["family_sha256"] == INPUTS["solid-int"]["family_sha256"] and row["volumes"] == 23
    assert row["parameters"]["part_ids"] == [3000] and row["time"] == 0
    assert row["active"] == 8 and row["mismatched"] == [0] * 5
    assert row["matches"] == [1, 2, 3, 4, 5] and str(row["matches"]) in row["error"]
    assert not {"csv_sha256", "npz_sha256", "sampling"}.intersection(row)


def test_examples_reproduce_the_successful_mid_and_outer_routes():
    blocks = RECEIPTS.with_name("report.md").read_text(encoding="utf8").split("~~~json")[1:]
    direct, compact = (json.loads(b.split("~~~")[0]) for b in blocks)
    assert compact["operation"] == "extract_field" and compact["execution"] == "direct"
    for version, params in (("4.13.0.1", direct), ("4.14.0.1", compact["arguments"])):
        row, = [r for r in DATA["runs"] if r["version"] == version and r["status"] == "succeeded"]
        assert params.pop("path") == "uqpy/d3plot"
        assert params == {k: v for k, v in row["parameters"].items() if v is not None}
