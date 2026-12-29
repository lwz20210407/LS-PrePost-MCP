"""Q12. Strict named and independently printed time/value checks, without native execution."""

import hashlib
import json
import sys
from pathlib import Path

import pytest
from version_policy_evidence import assert_version_extension

from examples.workflows import glstat_native as workflow
from ls_prepost_mcp import native_glstat as native
from tests.compact_policy_evidence import assert_compact_direct_extension
from tests.energy_reader_evidence import NUMERIC_MODULES, assert_native_energy_reader, verify_d77
from tests.native_numeric_evidence import assert_energy_comparison_source
from tests.server_policy_evidence import assert_server_extension
from tests.version_policy_evidence import before_binout_policy

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
FILE = EVIDENCE / "q12-glstat-native/observations.json"
RESULTS = json.loads(FILE.read_bytes())
CASES = RESULTS["cases"]
DIRECT = FILE.with_name("direct.json")
SINGLE = json.loads(DIRECT.read_bytes())


def digest(path):
    return hashlib.sha256(before_binout_policy(path)).hexdigest()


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


def test_single_check_energy_call_five_versions_cover_the_same_stored_channels():
    assert digest(DIRECT) == "d1f2665ac4c2f4271fb04e265542e7e9029e50904f194611216bfc08bde319c0"
    assert SINGLE["head"] == "a4f39922f9941ded1c950ecef9f7f10bb503c3af"
    assert SINGLE["tree"] == "0af9ed8c95a50739616dd7764bd89f04b687660f"
    assert SINGLE["reference_sha256_lf"] == digest(FILE)
    path = EVIDENCE / "q12-sliding-ratio/direct.json"
    assert digest(path) == "d9f35103df455bfae80f38d4bb26ef514376abdfdc063c89439a353005c24f6a"
    replay = json.loads(path.read_bytes())
    assert replay["head"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert replay["reference_sha256_lf"] == digest(FILE)
    live = replay["modules_sha256_lf"]
    before = SINGLE["modules_sha256_lf"]
    assert len(live) == 15 and before.keys() < live.keys()
    assert {k for k in before if before[k] != live[k]} == {"src/ls_prepost_mcp/energy_tools.py"}
    latest = path.with_name("direct-d35b.json")
    assert digest(latest) == "3d0bf0f3898a4b89f54f01a057d7be9f3a1182c30c1e9713aeb709f0b56b134d"
    new = json.loads(latest.read_bytes())
    assert new["head"] == "65c6664aa31bd18ea0d82a476e1b49158b7da6cd"
    assert new["tree"] == "6361b011f11d0a5d4bbb301c132638fed6a5238c"
    assert new["snapshot"] == "4fe13d201ff17c7627394d750de59fbe4b58796e8fdab86a9abd84b515731937"
    assert new["reference_sha256_lf"] == replay["reference_sha256_lf"]
    assert new["modules_sha256_lf"].keys() == live.keys()
    assert {k for k in live if new["modules_sha256_lf"][k] != live[k]} == {
        "src/ls_prepost_mcp/domain/results/mpp_shards.py",
    }
    live = new["modules_sha256_lf"]
    assert len({r[k] for d in (new, replay, SINGLE) for r in d["runs"] for k in ("host_job", "child")}) == 90
    for a, b in zip(replay["runs"], new["runs"], strict=True):
        assert a.keys() == b.keys()
        for k in a.keys() - {"host_job", "child", "pid", "echo_sha256", "summary_sha256"}:
            assert a[k] == b[k]
    # The archived run used the exact pre-G01 policy. Validate both the old bytes and the current addition.
    policy = "src/ls_prepost_mcp/native/versions.py"
    assert_version_extension(ROOT / policy, live[policy])
    recent = path.with_name("direct-d53.json")
    assert digest(recent) == "5b715f279ab89b771b303e0c70fe65c5dab8a9a3faad121aba5038478730b401"
    current_run = json.loads(recent.read_bytes())
    assert current_run["head"] == "9f9131caea704f8e2629562bbff7d27fdc0e7c52"
    assert current_run["tree"] == "006a215a59fdcde3463aea4d39f581e7c53f6797"
    assert current_run["snapshot"] == "8b9b6a7d1bfffef500f2b055c229c6996bad76544a62c20b58dd3ff93c8cfa0f"
    assert current_run["reference_sha256_lf"] == new["reference_sha256_lf"]
    assert current_run["plan_sha256"] == "dd9a516fb30b1625888c9eb1c24bc83ff11ec08d82281760fe653587ccf8f3f2"
    assert current_run["modules_sha256_lf"].keys() == live.keys()
    assert {k for k in live if live[k] != current_run["modules_sha256_lf"][k]} == {
        "src/ls_prepost_mcp/energy_tools.py", "src/ls_prepost_mcp/server.py", policy,
    }
    live = current_run["modules_sha256_lf"]
    assert len({r[k] for d in (current_run, new, replay, SINGLE)
                for r in d["runs"] for k in ("host_job", "child")}) == 120
    for a, b in zip(new["runs"], current_run["runs"], strict=True):
        assert a.keys() == b.keys()
        assert all(a[k] == b[k] for k in a.keys() - {"host_job", "child", "pid", "echo_sha256", "summary_sha256"})
        assert b["pid"] > 0 and len(b["echo_sha256"]) == len(b["summary_sha256"]) == 64
    assert_server_extension(ROOT / "src/ls_prepost_mcp/server.py", live["src/ls_prepost_mcp/server.py"])
    newest = path.with_name("direct-d68.json")
    assert digest(newest) == "fdf3dcdc87d148179ac6dc11f00c2b522470cc9782dee180c628d052757e3dd6"
    measured = json.loads(newest.read_bytes())
    assert measured["head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert measured["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert measured["snapshot"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    assert measured["plan_sha256"] == "aae5320cd929a2f6216f1f77ad47e5857cd25cd66d3cc0320cb593d9427a2172"
    assert measured["reference_sha256_lf"] == digest(FILE)
    after = measured["modules_sha256_lf"]
    assert after.keys() == live.keys() | {
        "src/ls_prepost_mcp/core/validation.py", "src/ls_prepost_mcp/domain/results/ascii_records.py",
        "src/ls_prepost_mcp/post_backend.py",
    }
    assert {name for name in live if after[name] != live[name]} == {
        "src/ls_prepost_mcp/domain/results/energy.py", "src/ls_prepost_mcp/domain/results/energy_readers.py",
        "src/ls_prepost_mcp/energy_tools.py", "src/ls_prepost_mcp/server.py",
    }
    assert_compact_direct_extension(ROOT / "src/ls_prepost_mcp/compact_server.py",
                                    after["src/ls_prepost_mcp/compact_server.py"])
    path72 = path.with_name("direct-d72.json")
    assert digest(path72) == "1d114bdc01de2d4d151a6c24f24431e5fd9a5099a348a944bc451ca4d0886c0c"
    recent = json.loads(path72.read_bytes())
    assert recent["head"] == "2d5d432e0bab94fb94d7b771a25aef5d08738874"
    assert recent["tree"] == "256242729c50f184b4c1bdc64b631ebfb2a61b85"
    assert recent["snapshot"] == "d80d00a2951fc179ad88442faa4878a2594b1b4d1c5c97dd47a239badc6c11d5"
    assert recent["plan_sha256"] == "d86f907989dcf062b4e5ca925d5cfdb58a605fdb1330ac2a8b8d572c08c25359"
    assert recent["audit_sha256"] == "6087cdebf6bbf6210d1518fe08dfdbb5c4f1d3af3d52c10e4878cf263a59b288"
    assert recent["reference_sha256_lf"] == digest(FILE)
    modules = recent["modules_sha256_lf"]
    assert modules.keys() == after.keys()
    assert {name for name in modules if modules[name] != after[name]} == {
        "src/ls_prepost_mcp/compact_server.py", "src/ls_prepost_mcp/energy_tools.py",
        "src/ls_prepost_mcp/domain/results/energy.py", "src/ls_prepost_mcp/domain/results/energy_readers.py",
    }
    historical = path.with_name("binary-d68.json")
    assert digest(historical) == "0008e249c18d85cd8d13b2feb757e8318cebe32d54ac64db4bfa65882436e339"
    prior_modules = json.loads(historical.read_bytes())["modules_sha256_lf"]
    for name in ("energy_tools.py", "domain/results/energy.py", "domain/results/energy_readers.py"):
        assert after["src/ls_prepost_mcp/" + name] == prior_modules[name]
    latest_path = path.with_name("direct-d77.json")
    assert digest(latest_path) == "aadb9113d933a72da015d248159e0f9ab53d195d3fb8053815c3b0285175301f"
    numeric = json.loads(latest_path.read_bytes())
    verify_d77(numeric)
    assert numeric["plan_sha256"] == "2dff02019c37dff614f124f5188c53c67942639818de204af844fabdc4504909"
    assert numeric["audit_sha256"] == "168f707ee05105486e29c01e65491e5f80399bc997a8aed86b34b94da13c89eb"
    assert numeric.keys() == recent.keys()
    assert {k for k in numeric if numeric[k] != recent[k]} == {
        "head", "tree", "snapshot", "plan_sha256", "audit_sha256", "runs", "modules_sha256_lf",
    }
    changed_modules = {"src/ls_prepost_mcp/" + k: v for k, v in NUMERIC_MODULES.items()}
    assert numeric["modules_sha256_lf"] == modules | changed_modules
    reader = "src/ls_prepost_mcp/domain/results/energy_readers.py"
    assert_native_energy_reader(ROOT / reader, modules[reader], recent, "ascii")
    for name, checksum in numeric["modules_sha256_lf"].items():
        if name == "src/ls_prepost_mcp/native_energy.py":
            assert_energy_comparison_source(ROOT / name, checksum)
        else:
            assert digest(ROOT / name) == checksum, name
    assert len(numeric["runs"]) == 15 and sum(r["samples"] for r in numeric["runs"]) == 116765
    for a, b in zip(recent["runs"], numeric["runs"], strict=True):
        assert a.keys() == b.keys()
        assert {k for k in a if a[k] != b[k]} - {"pid"} == {"host_job", "child", "echo_sha256", "summary_sha256"}
        assert b["pid"] > 0 and len(b["echo_sha256"]) == len(b["summary_sha256"]) == 64
    assert recent.keys() == measured.keys()
    assert all(len(study["runs"]) == 15 for study in (measured, recent))
    assert sum(row["samples"] for row in recent["runs"]) == 116765
    for original, rerun in zip(measured["runs"], recent["runs"], strict=True):
        assert original.keys() == rerun.keys()
        changed = {"host_job", "child", "echo_sha256", "summary_sha256"}
        assert {k for k in original if original[k] != rerun[k]} - {"pid"} == changed
        assert rerun["pid"] > 0 and len(rerun["echo_sha256"]) == len(rerun["summary_sha256"]) == 64
    studies = (measured, current_run, new, replay, SINGLE)
    assert len({row[k] for run in studies for row in run["runs"] for k in ("host_job", "child")}) == 150
    assert len({row[k] for run in (*studies, recent) for row in run["runs"] for k in ("host_job", "child")}) == 180
    all_direct = (*studies, recent, numeric)
    assert len({r[k] for run in all_direct for r in run["runs"] for k in ("host_job", "child")}) == 210
    assert sum(row["samples"] for row in measured["runs"]) == 116765
    for a, b in zip(current_run["runs"], measured["runs"], strict=True):
        assert a.keys() == b.keys()
        assert all(a[k] == b[k] for k in a.keys() - {"host_job", "child", "pid", "echo_sha256", "summary_sha256"})
        assert b["pid"] > 0 and len(b["echo_sha256"]) == len(b["summary_sha256"]) == 64
    previous = {(row["version"], row["case"]): row for row in SINGLE["runs"]}
    cases = replay["runs"]
    assert len(cases) == 15 and set(previous) == {(r["version"], r["case"]) for r in cases}
    assert len({k for r in cases + SINGLE["runs"] for k in (r["host_job"], r["child"])}) == 60
    assert sum(r["samples"] for r in cases) == 116765
    for row in cases:
        old = previous[row["version"], row["case"]]
        for key, value in old.items():
            if key not in {"host_job", "child", "pid", "echo_sha256", "host_csv", "summary_sha256"}:
                assert row[key] == value, key
        assert row["pid"] > 0 and len(row["echo_sha256"]) == len(row["summary_sha256"]) == 64
        metrics = row["series"]
        assert metrics["prior_columns_sha256"] == old["host_csv"] and metrics["new_sha256"] == row["host_csv"]
        expected = (87, 34) if row["case"] == "vtk" else (993, 8)
        assert (metrics["defined"], metrics["missing"]["floor"]) == expected
        assert metrics["nonzero"] == metrics["defined"] and metrics["maximum"] > 0
    runs = SINGLE["runs"]
    assert len(runs) == 15 and sum(r["samples"] for r in runs) == 116765
    assert len({k for r in runs for k in (r["host_job"], r["child"])}) == 30
    assert len({r["exe_sha256"] for r in runs}) == 5
    codes = [i for i in range(1, 13) if i != 4]
    code = native.program(Path("glstat"), "0" * 64, codes)["code"]
    assert {r["program_sha256"] for r in runs} == {hashlib.sha256(code.encode()).hexdigest()}
    for minor in range(10, 15):
        version = f"4.{minor}.0.1"
        group = [r for r in runs if r["version"] == version]
        assert len(group) == 3 and {r["case"] for r in group} == set(CASES)
        assert len({r["source_config_sha256"] for r in group}) == len({r["exe_sha256"] for r in group}) == 1
        assert sum(r["samples"] for r in group) == 23353
        for row in group:
            name = row["case"]
            prior = CASES[name]
            assert row["profile"] == ("compact" if minor in (10, 12, 14) else "full")
            assert row["source"] == prior["source_sha256"] and row["host_csv"] == prior["host"]["csv_sha256"]
            assert row["returncode"] == 0 and row["pid"] > 0 and row["graphics"] is False
            assert row["max_time_error"] == prior["native"]["max_time_error"]
            branch = row["branch"]
            assert not branch["entity_ids"] and branch["states"] == prior["native"]["states"]
            assert branch["samples"] == row["samples"] == 11 * branch["states"]
            assert branch["components"] == [native.CHANNELS[i - 1][0] for i in codes]
            assert branch["stored_components_not_compared"] == [
                "stonewall_energy" if name == "vtk" else "drilling_energy"]
            curves = {k: v for k, v in prior["native"]["curves"].items() if k != "reported_energy_ratio"}
            encoded = (json.dumps(curves, sort_keys=True, indent=2) + "\n").encode()
            assert row["curves_sha256"] == hashlib.sha256(encoded).hexdigest()


def test_documented_single_call_requests_use_direct_execution_and_no_implicit_limits():
    blocks = FILE.with_name("report.md").read_text(encoding="utf8").split("~~~json")[1:]
    full, compact = (json.loads(block.split("~~~")[0]) for block in blocks)
    assert compact["operation"] == "check_energy" and compact["execution"] == "direct"
    assert full.pop("path") == "hemi.draw/hemi_draw.glstat"
    assert compact["arguments"].pop("path") == "D12_Position13_3mm/glstat"
    assert full == compact["arguments"] == {**workflow.HOST_ARGS, "native_check": True}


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
