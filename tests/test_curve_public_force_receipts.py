"""Retained real RCFORC evidence for Q07. No XYPlot launch."""

import hashlib
import json
import subprocess
from pathlib import Path

from tests.results_help_evidence import check_entry_source
from tests.server_policy_evidence import assert_server_extension

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/decisions/evidence/q07-public-force/observations.json"
DATA = json.loads(FILE.read_bytes())


def digest(p):
    return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_force_source_and_plot_profiles_remain_scoped_to_the_captured_versions():
    assert digest(FILE) == "f4805cb5b2c7f2274d8bb364b83ed8721a6b60a2c5e4765a5480f3a303751587"
    assert DATA["tree"] == "8c6b798b54bf8fca27fa1f3afd51896621b24fc9"
    assert DATA["commit"] == "fa433c12960ccd1f02b6daac2c9918ab97673022"
    current = FILE.with_name("matrix-d34.json")
    assert digest(current) == "72aa4246d274b82db8f2ba2f309eb7d99bffa989c35ded6f34df89f8c856d12a"
    matrix = json.loads(current.read_bytes())
    assert matrix["actual_git_revision"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert matrix["source_tree"] == "6b55cee8228233ee0e76b9e879975bb0a9be640d"
    assert matrix["prior_sha256_lf"] == digest(FILE)
    before, after = DATA["modules_sha256_lf"], matrix["modules_sha256_lf"]
    assert before.keys() == after.keys()
    assert {m for m in before if before[m] != after[m]} == {"domain/results/curves.py", "results_target_tools.py"}
    historical = json.loads(FILE.with_name("host-d34.json").read_bytes())
    for path, fingerprint in matrix["dependencies"].items():
        assert historical["source_identity"][path] == fingerprint
    for name in (
        "curve_target_tools.py",
        "domain/results/curves.py",
        "domain/results/ascii_forces.py",
        "gui_curves.py",
    ):
        assert digest(ROOT / "src/ls_prepost_mcp" / name) == after[name]
    assert len({r["source_sha256"] for r in DATA["host"]}) == 5
    assert len({job for r in DATA["host"] for jobs in r["jobs"].values() for job in jobs}) == 20
    for row in DATA["host"]:
        assert row["samples"] == 1500 and row["rows"] == 1001 and row["peak_absolute_N"] > 0
        assert row["min_step_s"] > DATA["time_step_s"] == 0.00002
        assert 0 < row["source_end_s"] - row["grid_end_s"] < DATA["time_step_s"]
        assert row["grid_end_s"] == (row["samples"] - 1) * DATA["time_step_s"]
        assert set(row["xy_pair_sha256"]) == {"s", "ms"}
        assert set(row["filters"]) == {
            f"{kind}_{hz}_{unit}" for kind in ("sae", "bw") for hz in (60, 600) for unit in ("s", "ms")
        }


def test_xyplot_keeps_control_samples_and_all_endpoints_in_tolerance():
    left, right = DATA["native"]
    assert (left["file_version"], left["profile"]) == ("4.13.0.1", "full")
    assert (right["file_version"], right["profile"]) == ("4.14.0.1", "compact")
    assert left["executable_sha256"] != right["executable_sha256"]
    cases = {r["case"]: r for r in DATA["host"]}
    for run in (left, right):
        assert len(run["comparisons"]) == 8
        assert {(r["case"], r["kind"], r["frequency"]) for r in run["comparisons"]} == {
            (c, kind, hz)
            for c in ("Baseline_5mm", "D12_Position30_3mm")
            for kind in ("sae", "bw")
            for hz in (60, 600)
        }
        for row in run["comparisons"]:
            assert (
                row["unit"] == "s"
                and row["command"] == f"xyplot 1 filter {row['kind']} {row['frequency']} sec 0"
            )
            assert row["curve_job"] == cases[row["case"]]["jobs"][run["profile"]][1]
            assert (
                row["samples"] == row["control"]["sample_count"] == 1500
                and row["control"]["row_order_preserved"]
            )
            assert row["control"]["native_storage_dtype"] == "float32"
            assert (
                row["control"]["relative_tolerance_to_native_storage"] == 5e-11
                and row["control"]["absolute_tolerance"] == 0
            )
            assert row["rtol"] == 2e-5 and row["atol"] > 0
            assert (
                row["mismatched"] == 0 and row["first_mismatch"] is None and row["maximum_error_ratio"] <= 1
            )
            assert (
                len(row["endpoint_errors"]) == 2 and max(row["endpoint_errors"]) <= row["max_absolute_error"]
            )
    assert [r["filtered_sha256"] for r in left["comparisons"]] == [
        r["filtered_sha256"] for r in right["comparisons"]
    ]


def test_all_five_xyplot_builds_compare_against_fresh_host_samples_and_original_controls():
    assert digest(FILE.with_name("comparison-d34.md")) == "c5d050b0dfca9a1ccac45d29979696be1265ae09a487b4af222f75665c713c7e"
    current = json.loads(FILE.with_name("matrix-d34.json").read_bytes())
    d14 = json.loads(FILE.with_name("matrix-d14.json").read_bytes())
    host = json.loads(FILE.with_name("host-d34.json").read_bytes())
    assert current["source_snapshot_sha256"] == host["source_snapshot_sha256"]
    assert current["host_execution_tree"] == host["tree"]
    jobs = {r["case"]: r["jobs"] for r in host["host"]}
    original = {
        (run["file_version"], x["case"], x["unit"], x["kind"], x["frequency"]): x
        for run in DATA["native"] + d14["native"] for x in run["comparisons"]
    }
    assert len(original) == 80
    versions = {f"4.{v}.0.1" for v in range(10, 15)}
    assert len(current["native"]) == 10
    assert {(r["file_version"], r["unit"]) for r in current["native"]} == {
        (version, unit) for version in versions for unit in ("ms", "s")
    }
    hashes, echoes, keys, samples = set(), set(), set(), 0
    previous_hashes = {x["engine_receipt_sha256"] for x in original.values() if "engine_receipt_sha256" in x}
    for run in current["native"]:
        build, profile = run["file_version"], run["profile"]
        assert profile == ("full" if build in {"4.11.0.1", "4.13.0.1"} else "compact")
        assert len(run["comparisons"]) == 8
        for x in run["comparisons"]:
            key = (build, x["case"], x["unit"], x["kind"], x["frequency"])
            assert key not in keys and x["unit"] == run["unit"]
            keys.add(key)
            prior = original[key]
            assert x["curve_job"] == jobs[x["case"]][profile][1] != prior["curve_job"]
            for field in DATA["native"][0]["comparisons"][0].keys() - {"curve_job"}:
                assert x[field] == prior[field]
            assert x["graphics"] is False and x["returncode"] == 0 and x["pid"] > 0
            assert x["mismatched"] == 0 and x["first_mismatch"] is None
            assert 0 <= x["maximum_error_ratio"] <= 1 and 1 <= x["worst_sample"] <= x["samples"]
            assert len(x["endpoint_errors"]) == 2 and x["samples"] == 1500
            hashes.add(x["engine_receipt_sha256"])
            echoes.add(x["command_echo_sha256"])
            samples += x["samples"]
    assert samples == 120_000 and keys == original.keys()
    assert len(hashes) == len(echoes) == 80 and hashes.isdisjoint(previous_hashes)


def test_repeated_native_force_profiles_match_controls_and_bind_fresh_host_jobs():
    current_path = FILE.with_name("matrix-d56.json")
    assert digest(current_path) == "9593b8e96977b12a150028a03c83b63e9651d69b87b5333486a2f66fa4fd8204"
    assert digest(FILE.with_name("comparison-d56.md")) == "fe343e85f83cba780e5403a788df7a6617712593c361af721c9b4b08974a6efb"
    fresh = json.loads(current_path.read_bytes())
    previous = json.loads(FILE.with_name("matrix-d34.json").read_bytes())
    host = json.loads(FILE.with_name("host-d56.json").read_bytes())
    assert fresh["actual_git_revision"] == host["actual_git_revision"] == "9d77ff8f0070e80a7162c399969cc46dbb07ad93"
    assert fresh["source_snapshot_sha256"] == host["source_snapshot_sha256"]
    assert fresh["host_execution_tree"] == fresh["source_tree"] == host["tree"]
    assert fresh["plan_sha256"] == "123269041a3573f228d21f9d3193e4a39f701d118357053b7d334e972b3fda1e"
    assert fresh["modules_sha256_lf"] == previous["modules_sha256_lf"]
    assert fresh["prior_sha256_lf"] == previous["prior_sha256_lf"] == digest(FILE)
    before, after = previous["dependencies"], fresh["dependencies"]
    assert before.keys() == after.keys()
    assert {path for path in after if before[path] != after[path]} == {"src/ls_prepost_mcp/server.py"}
    for path, fingerprint in after.items():
        assert host["source_identity"][path] == fingerprint
        if path == "src/ls_prepost_mcp/server.py":
            assert_server_extension(ROOT / path, fingerprint)
        elif path == "src/ls_prepost_mcp/native/commands.py":
            raw = subprocess.check_output(["git", "show", fresh["source_tree"] + ":" + path], cwd=ROOT)
            assert hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() == fingerprint
        else:
            check_entry_source(ROOT / path, fingerprint)
    _assert_comparisons(previous, fresh, host)


def test_new_command_guard_matches_all_native_force_controls_and_filtered_samples():
    path = FILE.with_name("matrix-d68.json")
    assert digest(path) == "2325defb2148bc983bbf712986f123b6d289eaf27e1624a54c272b8710a1ac57"
    fresh = json.loads(path.read_bytes())
    host = json.loads(FILE.with_name("host-d68.json").read_bytes())
    previous = json.loads(FILE.with_name("matrix-d56.json").read_bytes())
    assert fresh["actual_git_revision"] == host["actual_git_revision"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert fresh["source_snapshot_sha256"] == host["source_snapshot_sha256"]
    assert fresh["host_execution_tree"] == fresh["source_tree"] == host["tree"]
    assert fresh["plan_sha256"] == "c5d183ff02defbebb47a918c81021f6cd4f62d11aa73d61dcbcf719783725862"
    assert fresh["prior_sha256_lf"] == previous["prior_sha256_lf"] == digest(FILE)
    before, after = previous["dependencies"], fresh["dependencies"]
    assert before.keys() == after.keys()
    assert {key for key in before if before[key] != after[key]} == {
        "src/ls_prepost_mcp/server.py", "src/ls_prepost_mcp/native/commands.py",
    }
    for name, fingerprint in after.items():
        assert host["source_identity"][name] == fingerprint
        check_entry_source(ROOT / name, fingerprint)
    modules = fresh["modules_sha256_lf"]
    assert modules.keys() == previous["modules_sha256_lf"].keys()
    assert {m for m in modules if modules[m] != previous["modules_sha256_lf"][m]} == {"native/commands.py"}
    assert modules["native/commands.py"] == after["src/ls_prepost_mcp/native/commands.py"]
    _assert_comparisons(previous, fresh, host)


def _assert_comparisons(previous, fresh, host):
    jobs = {(item["case"], p): pair[1] for item in host["host"] for p, pair in item["jobs"].items()}
    assert len(jobs) == 10
    groups = {(run["file_version"], run["unit"]): run for run in previous["native"]}
    receipts, echoes, samples = set(), set(), 0
    assert len(fresh["native"]) == len(groups) == 10
    for run in fresh["native"]:
        prior = groups.pop((run["file_version"], run["unit"]))
        assert run == dict(prior, comparisons=run["comparisons"])
        assert len(run["comparisons"]) == 8
        expected = {(x["case"], x["kind"], x["frequency"]): x for x in prior["comparisons"]}
        for row in run["comparisons"]:
            old = expected.pop((row["case"], row["kind"], row["frequency"]))
            assert row["curve_job"] == jobs[row["case"], run["profile"]] != old["curve_job"]
            assert row["pid"] > 0 and row["returncode"] == 0 and row["graphics"] is False
            assert row == dict(
                old, curve_job=row["curve_job"], pid=row["pid"],
                engine_receipt_sha256=row["engine_receipt_sha256"], command_echo_sha256=row["command_echo_sha256"],
            )
            assert row["unit"] == run["unit"] and row["samples"] == 1500
            assert row["first_mismatch"] is None and row["mismatched"] == 0
            assert row["maximum_error_ratio"] <= 1
            receipts.add(row["engine_receipt_sha256"])
            echoes.add(row["command_echo_sha256"])
            samples += row["samples"]
        assert not expected
    assert not groups and samples == 120_000
    assert len(receipts) == len(echoes) == 80
    for run in previous["native"]:
        for row in run["comparisons"]:
            assert row["engine_receipt_sha256"] not in receipts
            assert row["command_echo_sha256"] not in echoes
