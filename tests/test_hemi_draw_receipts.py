"""Q01/Q12: an explicitly translated input cannot be counted as a raw read."""

import copy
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
    verify_replay()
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


def verify_replay():
    receipt = FILE.with_name("replay-d68h.json")
    assert fingerprint(receipt) == "24090719fe194d5bae5f78d63abaf54920639efbaa78701b129f04eb7d95e0ab"
    capture = json.loads(receipt.read_bytes())
    assert capture["source"] == dict(
        head="e0cb46c88c839e621364477f8b9eef80d9029c89", tree="5d2fcac2b43c9e8c53d92c6b1d39341bcbc80b2b",
        snapshot="5b1225072ca087a3955dbb2a700672c8b82e8b433c427821a982849d14ca6e5c", count=1338,
    )
    assert capture["historical_sha256_lf"] == fingerprint(FILE)
    previous = PROOF["client_sha256_lf"]
    assert capture["clients"].keys() == previous.keys()
    assert {Path(k).name for k, v in capture["clients"].items() if previous[k] != v} == {
        "hemi_draw_energy.py", "hemi_draw.py",
    }
    for name, expected in capture["clients"].items():
        assert fingerprint(ROOT / name) == expected
    assert capture["changes"].keys() == RUNS.keys()
    runs = copy.deepcopy(RUNS)
    all_ids, manifests = set(), set()
    for key, record in runs.items():
        change = capture["changes"][key]
        original, translated = record["original"], record["compatibility_copy"]
        energy = original["energy"]
        entries = [original["result_info"], energy]
        fields = []
        if translated:
            fields = translated["fields"]
            entries.extend([translated["inventory"], *fields, *translated["histories"]])
        assert len(entries) == (2 if key == "original" else 9)
        for entry, uid, manifest in zip(entries, change["jobs"], change["manifest_sha256"], strict=True):
            assert re.fullmatch("[0-9a-f]{32}", uid) and re.fullmatch("[0-9a-f]{64}", manifest)
            all_ids.update((entry["job"], uid))
            manifests.add(manifest)
            entry["job"] = uid
        assert change["sliding_ratio"] == dict(defined=87, blank=34, maximum=energy["ratios"]["max_sliding_energy_ratio"])
        assert energy["samples"] == change["sliding_ratio"]["defined"] + change["sliding_ratio"]["blank"]
        assert energy["csv"] == change["energy_prior_csv"]
        assert change["field_prior_csv"] == [item["csv"] for item in fields]
        for item, current in zip([energy, *fields], [change["energy_csv"], *change["field_csv"]], strict=True):
            assert re.fullmatch("[0-9a-f]{64}", current) and current != item["csv"]
            item["csv"] = current
        actual = json.dumps(record, sort_keys=True, allow_nan=False).encode()
        assert hashlib.sha256(actual).hexdigest() == change["summary_sha256"]
    assert len(all_ids) == 40 and len(manifests) == 20
    assert len({r["original"]["energy"]["csv"] for r in runs.values()}) == 1
    assert capture["changes"]["full"]["field_csv"] == capture["changes"]["compact"]["field_csv"]
