"""Cross-check the four-build MCP matrix and native shell stress receipts."""

import hashlib
import json
import math
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/decisions/evidence/q02-auto-point/observations-window.json"
EVIDENCE = json.loads(FILE.read_bytes())
ROWS = EVIDENCE["rows"]
CASES = {
    "uq-mid": (40, "mid", 1, 75, 5, 65, "Von Mises stress"),
    "uq-in": (39, "inner", 2, 75, 4, 74, "Von Mises stress"),
    "uq-out": (40, "outer", 3, 75, 4, 73, "Von Mises stress"),
    "uq-avg": (40, "mid", 1, 75, 71, 56, "y-stress"),
    "s-out": (22, "outer", 5, 8, 24, 26, "x-stress"),
}


def lf_sha(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_auto_receipts_and_modules():
    assert lf_sha(FILE) == "51d0db4954bc34542303ee064d57f60e72b60e8335d35eff1b72152da0349d00"
    assert EVIDENCE["tree"] == "77523e46723e4dce1ffa8ff347dd44c5b782a51d"
    latest = json.loads(FILE.with_name("observations-d14.json").read_bytes())
    assert latest["prior_sha256_lf"] == lf_sha(FILE)
    sources = latest["module_sha256_lf"]
    assert sources.keys() == EVIDENCE["module_sha256_lf"].keys()
    assert sources.keys() == {f"src/ls_prepost_mcp/fringe_{n}.py" for n in ("tools", "render", "sampling")}
    for source, digest in sources.items():
        assert lf_sha(ROOT / source) == digest


def test_window_replay_retains_the_original_and_checks_new_native_jobs():
    original = FILE.with_name("observations.json")
    assert lf_sha(original) == "7bcd3a96d0db1f5746b37b4dc9e0b6f9b80df1f7b5f966328a9a0c377be2d1e3"
    prior = json.loads(original.read_bytes())
    assert prior["tree"] == "7c63e0864e03a0c62aee8756871e0007e66a82f2"
    keys = {"job_id", "tensor_job", "plot_job", "reader_job"}

    def ids(rows):
        return {r[k] for r in rows for k in keys if k in r}

    assert ids(ROWS).isdisjoint(ids(prior["rows"]))
    changed_png = []
    for before, now in zip(prior["rows"], ROWS, strict=True):
        excluded = keys | {"image_sha256"}
        assert {k: v for k, v in before.items() if k not in excluded} == {
            k: v for k, v in now.items() if k not in excluded
        }
        if before.get("image_sha256") != now.get("image_sha256"):
            changed_png.append(now["file_version"])
    assert changed_png == ["4.11.0.1"] * 5


def test_each_build_and_case_is_present():
    versions = {f"4.{n}.0.1" for n in range(10, 14)}
    cases = set(CASES) | {"s-zero"}
    assert len(ROWS) == 24
    assert {(r["file_version"], r["name"]) for r in ROWS} == set(product(versions, cases))
    assert len({r[key] for r in ROWS for key in ("job_id", "tensor_job", "plot_job", "reader_job")
                if key in r}) == 88
    assert len({row["executable_sha256"] for row in ROWS}) == 4
    for name in cases:
        group = [r for r in ROWS if r["name"] == name]
        assert {r["profile"] for r in group} == {"compact", "full"}
        for field in ("source_sha256", "tensor_sha256", "plot_csv_sha256", "reader_csv_sha256"):
            assert len({r.get(field) for r in group}) == 1


def test_automatic_point_selection_matches_named_layer_time_and_legend():
    assert sum(r["active"] for r in ROWS if r["status"] == "succeeded") == 1232
    for row in ROWS:
        request = row["request"]
        name = row["name"]
        assert request["family"] == "shell" and request["stored_point"] == "auto"
        assert request["units"] == request["time_units"] == "as_stored"
        assert row["candidates"] == (5 if name.startswith("s-") else 3)
        if name == "s-zero":
            assert row["status"] == "failed" and row["state"] == 1 and row["active"] == 8
            assert row["exact_matches"] == [1, 2, 3, 4, 5] and str(row["exact_matches"]) in row["error"]
            assert not {"plot_job", "image_sha256", "legend"}.intersection(row)
            continue
        assert row["status"] == "succeeded"
        image = row["legend"]
        assert (row["state"], row["native_layer"], row["resolved"], row["active"],
                image["min_id"], image["max_id"], row["result_name"]) == CASES[name]
        assert image["quantity"] == request["quantity"] and len(image["ticks"]) == 11
        assert request["layer"] == row["native_layer"]
        assert len(row["mismatched"]) == row["candidates"]
        assert row["exact_matches"] == [row["resolved"]] == [
            i for i, n in enumerate(row["mismatched"], 1) if n == 0]
        assert row["scalar_max_abs"] < 3.85e-8
        if name == "uq-in":
            assert request["time"] == 38 and request["state"] is None and row["time"] == 37.99950408935547
        else:
            assert request["state"] == row["state"] and request["time"] is None
        for side in ("min", "max"):
            extreme = row["raw_extrema"][side]
            assert image[side + "_id"] == extreme["id"]
            assert math.isclose(float(image[side]), extreme["value"], rel_tol=1e-5)
        if name == "uq-avg":
            display = row["display"]
            assert request["averaging"] == display["observed"] == "minmax"
            assert display["patches"] >= 1294 and display["mismatches"]["minmax"] == 0
            assert all(display["mismatches"][mode] > 0 for mode in ("none", "nodal"))
        else:
            assert request["averaging"] == "none" and row["display"] is None
