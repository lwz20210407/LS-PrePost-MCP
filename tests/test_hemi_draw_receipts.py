"""Q01/Q12: an explicitly translated input cannot be counted as a raw read."""

import hashlib
import json
import re
from pathlib import Path

from examples.workflows.hemi_draw_source import COMMIT, INPUTS

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/decisions/evidence/q12-hemi-draw/host.json"
PROOF = json.loads(FILE.read_bytes())
RUNS = PROOF["observations"]


def fingerprint(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_four_original_inputs_and_three_recorded_reader_failures():
    assert fingerprint(FILE) == "813445244ef2ac9fb67293e8fe5147ef10af8007fa20601a1b6ef0a1492104a5"
    assert PROOF["source_tree"] == "d79cd1fe43df0ba4736f17b8be7116bbb7b3a56c"
    for name, expected in PROOF["client_sha256_lf"].items():
        assert fingerprint(ROOT / name) == expected
    assert PROOF["source"]["commit"] == COMMIT
    files = PROOF["source"]["files"]
    assert {entry["path"]: (entry["size"], entry["sha256"]) for entry in files} == INPUTS
    for entry in files:
        assert COMMIT in entry["reference"] and re.fullmatch("[0-9a-f]{128}", entry["sha512"])
        assert entry["fetched"] == "https://www.vtk.org/files/ExternalData/SHA512/" + entry["sha512"]
    assert set(RUNS) == {"full", "compact", "original"}
    assert RUNS["original"]["compatibility_copy"] is None
    assert len({r["original"]["result_info"]["job"] for r in RUNS.values()}) == 3
    for run in RUNS.values():
        original = run["original"]
        assert not run["native_run"] and original["sha256"] == {name: value[1] for name, value in INPUTS.items()}
        assert (original["nodes"], original["shells"]) == (1603, 1453)
        assert (original["keyword_nodes"], original["keyword_shells"]) == (1599, 1452)
        assert original["result_info"]["status"] == "failed"
        assert original["result_info"]["error"]["message"] == "Invalid header entry ndim: 6240587481094"


def test_original_energy_checks_keep_unpaired_time_and_distinct_totals():
    results = [r["original"]["energy"] for r in RUNS.values()]
    assert len({r["job"] for r in results}) == 3 and len({r["csv"] for r in results}) == 1
    for energy in results:
        assert energy["samples"] == 121 and energy["verdict"] == "metrics_only_no_thresholds"
        assert energy["overlap"] == dict(pairs=[[i + 1, 4 * i + 1] for i in range(31)],
                                         unpaired_plot_states=[32], unequal_total_energy_states=list(range(2, 32)))
        final = energy["last"]
        assert float(final["time"]) == 5.99893
        assert float(final["total_energy"]) - float(final["external_work"]) == energy["balance"]["final_residual"]
        assert energy["balance"]["max_relative_residual"] == 0.0018240242748651045
        assert energy["ratios"]["max_hourglass_ratio"] == 0.03722345025810235


def test_separate_legacy_copy_and_both_profile_outputs():
    jobs, csvs = [], []
    for profile in ("full", "compact"):
        record = RUNS[profile]
        assert record["profile"] == profile
        copy = record["compatibility_copy"]
        assert (copy["header_byte_offset"], copy["original_value"], copy["copy_value"]) == (44, 0, 1)
        assert copy["sha256"]["d3plot"] != INPUTS["hemi_draw.d3plot"][1]
        assert copy["sha256"]["d3plot01"] == INPUTS["hemi_draw.d3plot01"][1]
        assert len(set(copy["compared_arrays"])) == 16
        inventory = copy["inventory"]
        assert inventory["part_id_scope"] == "unavailable" and inventory["states"] == 32
        assert inventory["time_range"][-1] > float(record["original"]["energy"]["last"]["time"])
        stress, strain = copy["fields"]
        assert stress["state"] == 30 and stress["maximum"] == dict(id=391, value=0.4951667086068254)
        assert strain["state"] == 31 and strain["maximum"] == dict(id=313, value=0.424271821975708)
        assert all(f["point"] == 2 and f["workpiece_count"] == 528 for f in copy["fields"])
        traces = [t for group in copy["histories"] for t in group["traces"]]
        assert len(traces) == 12 and all(t["samples"] == 32 for t in traces)
        csvs.append([entry["csv"] for entry in [stress, strain, *traces]])
        jobs.extend(x["job"] for x in [inventory, stress, strain, *copy["histories"]])
    assert len(set(jobs)) == len(jobs) == 14 and csvs[0] == csvs[1] and len(set(csvs[0])) == 14
