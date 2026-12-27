"""Historical Q12 per-part and exact-limit comparisons on published binout files."""

import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
PATH = EVIDENCE / "q12-partition/observations.json"
DATA = json.loads(PATH.read_bytes())
GUARDED = json.loads((EVIDENCE / "q12-native-binout/guarded.json").read_bytes())


def test_real_partitions_preserve_three_independent_global_minus_part_gaps():
    assert hashlib.sha256(PATH.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == (
        "45eb164adad73a249f23c9f9d0102a0b22f2488527f91cf935713cf0f0f11c47")
    assert DATA["native_tree"] == GUARDED["tree"] == "b45ac1313a6de7555af90c128d6cea97217b43fd"
    assert DATA["partition_tree"] == "bc5cab7afc4fbe267de01305954e04a73c884975"
    assert DATA["threshold_tree"] == "0a8ed270f7116d2740232e2c9453ef4ae842f106"
    for case, states, parts, kinetic_gap, internal_gap in [
        ("heart", 161, 8, 0.02722421181106638, 6.133205359863041),
        ("bolt", 1000, 7, 1.6774703860282898, -9.5367431640625e-6),
        ("qd", 3201, 9, 1.4894465659108391, 3.637978807091713e-12),
    ]:
        run = DATA["partition_runs"][case]
        assert run["states"] == states and len(set(run["part_ids"])) == parts
        assert run["job_id"] != run["native_parent"]
        if case != "qd":
            old, = [r for r in GUARDED["runs"] if r["case"] == case and r["profile"] == "compact"]
            assert old["job"] == run["native_parent"]
            for name in ("energy_balance.csv", "part_energy.csv"):
                assert old["artifacts"][name] == DATA["exports"][case][name]
        for field, values in run["components"].items():
            unavailable = field == "eroded_hourglass_energy" or field == "hourglass_energy" and case == "heart"
            assert values["unavailable"] == (states if unavailable else 0)
            assert values["compared"] + values["unavailable"] == states
            peak = values["largest_absolute_gap"]
            if unavailable:
                assert peak is None
            else:
                assert 1 <= peak["state"] <= states
                assert peak["global_value"] - peak["parts_sum"] == peak["difference"]
                assert peak["difference"] == {"kinetic_energy": kinetic_gap, "internal_energy": internal_gap}.get(field, 0.)


def test_public_energy_limits_equal_and_one_representable_number_below():
    raw, equal, lower, partition = DATA["threshold_runs"]
    assert [r["id"] for r in DATA["threshold_runs"]] == ["raw", "equal", "lower", "partition"]
    assert raw["verdict"] == "metrics_only_no_thresholds" and raw["passed"] is None
    assert equal["verdict"] == "passed" and equal["passed"] is True
    assert lower["verdict"] == partition["verdict"] == "exceeded"
    assert lower["passed"] is partition["passed"] is False
    assert partition["checks"]["energy_balance"]["limit"] == 0.009
    assert len({r["job"] for r in DATA["threshold_runs"]}) == 4
    for r in DATA["threshold_runs"]:
        assert r["status"] == "succeeded" and r["native"] is (r["id"] == "raw")
        assert r["energy_sha256"] == DATA["exports"]["qd"]["energy_balance.csv"]
        assert r["parts_sha256"] == DATA["exports"]["qd"]["part_energy.csv"]
        for ratio in r["ratio_defined"].values():
            assert ratio == {"defined_samples": 3171, "undefined_samples": 30}
    for name, check in equal["checks"].items():
        previous = raw["checks"][name]
        below = lower["checks"][name]
        assert previous["limit"] is None and previous["passed"] is None
        assert previous["maximum"] == check["maximum"] == check["limit"] == below["maximum"]
        assert check["status"] == "passed"
        assert below["limit"] == math.nextafter(check["limit"], 0.)
        assert below["status"] == ("passed" if name == "hourglass_energy" else "failed")


def test_native_qd_raw_fields_and_undefined_erosion_remain_separate():
    info = DATA["qd_details"]
    native = info["native"]
    assert native["status"] == "verified_subset" and native["file_version"] == "4.14.0.1"
    assert info["exact_f32_after_conversion"] and native["sample_count"] == 176055
    assert native["series_count"] == 55 and len(native["jobs"]) == 1
    assert native["jobs"][0]["input_sha256"] == DATA["qd_origins"]["binout"]["sha256"]
    assert native["branches"]["matsum"]["entity_ids"] == DATA["partition_runs"]["qd"]["part_ids"]
    assert info["missing_erosion_total"] == 3201 and info["missing_part_eroded_hourglass"] == 3201 * 9
    assert info["parts_undefined_hourglass_ratio"] == [24, 26]
    assert info["peak_state"] == 1924 and info["peak_time"] == 19.22985260979493
    assert info["balance"]["max_relative_residual"] == 0.009797178424362507
    assert info["solver_energy_ratio_peak"] == 1.0098941128129417
