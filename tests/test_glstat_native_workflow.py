"""Q12. Strict named and independently printed time/value checks, without native execution."""

import hashlib
import json
import sys
from pathlib import Path

import pytest

from examples.workflows import glstat_native as workflow
from ls_prepost_mcp import native_glstat as native

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
FILE = EVIDENCE / "q12-glstat-native/observations.json"
RESULTS = json.loads(FILE.read_bytes())
CASES = RESULTS["cases"]


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_native_glstat_twelve_channel_plan_and_scope():
    assert digest(FILE) == "33ed9aba29aa3c403a4ea08699efad9b089a0fb461b0a60e31bb2bd47a9a0659"
    assert RESULTS["source_head"] == "46faa7f5fd99313f903b0250a0740d05c4309f7f"
    assert RESULTS["source_tree"] == "0979a0351a9c694ec2bcee7edcd4a0ab33ba11a2"
    assert RESULTS["profile"] == "compact"
    for name, checksum in RESULTS["readback_sha256_lf"].items():
        assert digest(ROOT / name) == checksum
    request = native.program(Path("glstat"), "0" * 64, list(range(1, 13)))
    assert request["code"] == RESULTS["code"] and len(request["outputs"]) == 24
    assert set(CASES) == {"vtk", "al13", "al30"}
    assert len({v["native_job"] for v in CASES.values()}) == len({v["host_job"] for v in CASES.values()}) == 3
    assert sum(v["native"]["sample_count"] for v in CASES.values()) == 25476
    for key, item in CASES.items():
        job, host = item["native"], item["host"]
        assert job["job_id"] == item["native_job"] and host["job_id"] == item["host_job"]
        assert job["version"] == "4.13.0.1" and job["returncode"] == 0 and job["graphics"] is False
        assert job["config"] == RESULTS["config"]
        assert job["source_sha256"] == item["source_sha256"]
        assert job["states"] == (121 if key == "vtk" else 1001)
        assert job["sample_count"] == 12 * job["states"] and job["max_time_error"] < 2.4e-7
        assert job["precision"] == "exact binary32 formatted as %.10e"
        assert host["verdict"] == "metrics_only_no_thresholds" and host["passed"] is None
        curves = job["curves"]
        assert set(curves) == set(workflow.LABELS.values()) - {"time"}
        for i, (name, label) in enumerate(native.CHANNELS, 1):
            assert curves[name]["code"] == i and curves[name]["label"] == label
            assert curves[name]["xy_sha256"] != curves[name]["csv_sha256"]
        assert all(curves[name]["nonzero"] == 0 for name in
                   ("eroded_kinetic_energy", "eroded_hourglass_energy", "damping_energy"))
        assert curves["eroded_internal_energy"]["nonzero"] == host["nonzero_eroded"]


def test_reuse_and_cross_check_original_check_energy_receipts():
    original = json.loads((EVIDENCE / "q12-hemi-draw/host.json").read_bytes())["observations"]["compact"]["original"]
    model, energy = CASES["vtk"], original["energy"]
    assert model["source_sha256"] == original["sha256"]["hemi_draw.glstat"]
    assert model["host_job"] == energy["job"] and model["host"]["csv_sha256"] == energy["csv"]
    assert model["host"]["final_residual"] == energy["balance"]["final_residual"]
    assert model["native"]["curves"]["hourglass_energy"]["nonzero"] == 120
    assert model["native"]["curves"]["external_work"]["nonzero"] == 120
    old = json.loads((EVIDENCE / "q12-ascii-erosion/observations.json").read_bytes())["cases"]
    for key, first, count, peak in (("al13", 26, 976, 34000), ("al30", 25, 977, 80547.1)):
        case, result = CASES[key], CASES[key]["host"]
        reference, = (v for v in old if v["compact_job"] == result["job_id"])
        assert case["source"].endswith(reference["path"]) and case["source_sha256"] == reference["source_sha256"]
        assert result["csv_sha256"] == reference["energy_csv_sha256"]
        assert result["first_nonzero_state"] == reference["first_nonzero_state"] == first
        assert result["first_nonzero_time"] == reference["first_nonzero_time"]
        assert result["nonzero_eroded"] == reference["nonzero_total"] == count
        assert result["peak_eroded"] == result["final_eroded"] == reference["peak_eroded_energy"] == peak


def test_unlabelled_curve_alone_cannot_disambiguate_zero_erosion_channels():
    t0, t1 = "0.0000000000e+00", "1.0000000000e+00"
    xy = f"2\n {t0} {t0}\n {t1} {t0}\n".encode()
    csv = f"glstat,Eroded IE\nTime,Eroded IE,\n {t0}, {t0},\n {t1}, {t0},\n".encode()
    args = ["Eroded IE", [t0, t1], [t0, t0]]
    assert native.compare_curve(xy, csv, *args) == "glstat"
    for pair, table in ((xy, csv.replace(b"IE", b"KE")), (xy, csv + b"\n"), (xy.replace(b"2\n", b"1\n"), csv),
                        (xy.replace(t1.encode(), t0.encode()), csv), (xy, csv.replace(b"1.000", b"1.001")),
                        (xy, csv.replace(b"0.000", b"0.001")), (xy, csv.replace(b"Time,", b"TIME,"))):
        with pytest.raises(ValueError):
            native.compare_curve(pair, table, *args)


@pytest.mark.parametrize("values", [
    [None, 0], [1], [0, float("inf")], [0, 1e100], [0, 1e-100], [0, float("nan")],
])
def test_incomplete_or_unrepresentable_glstat_values_cannot_launch(values):
    with pytest.raises(ValueError):
        native.expected(dict(time=[0.0, 1.0], kinetic_energy=values))


@pytest.mark.parametrize("times", [[0], [0, 0], [2, 1], [1., 1. + 1.e-9], [0, float("nan")]])
def test_collapsed_time_or_reordered_time_cannot_launch(times):
    with pytest.raises(ValueError, match="time"):
        native.expected(dict(time=times, kinetic_energy=[1.0, 2.0]))


def test_offline_preparation_parses_only_complete_labels(tmp_path, monkeypatch):
    source = tmp_path / "glstat"
    text = "".join(f" {key}.... {i}.00000E+00\n" for i in (0, 1) for key in workflow.LABELS)
    text += " energy ratio w/o eroded energy.   1.00000E+00\n"
    source.write_text(text, encoding="ascii")
    monkeypatch.setattr(sys, "argv", ["glstat_native", str(source)])
    monkeypatch.setattr(workflow, "execute", lambda *a: pytest.fail("unexpected native launch"))
    planned = workflow.main()
    assert not planned["native_run"] and planned["states"] == 2 and planned["request"]["code"] == RESULTS["code"]
    for changed in (text + " eroded internal energy.... 1.00000E+00\n",
                    text.replace(" eroded internal energy....", " unrecorded....", 1),
                    text.replace(" total energy....", " total energy....invalid", 1)):
        source.write_text(changed, encoding="ascii")
        with pytest.raises(ValueError):
            workflow.main()
