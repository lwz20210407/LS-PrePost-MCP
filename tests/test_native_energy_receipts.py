"""Check retained receipts from five LS-PrePost versions against both the Q12 baseline and scoped implementation."""

import hashlib
import json
import subprocess

from tests.energy_reader_evidence import NUMERIC_MODULES, assert_native_energy_reader, verify_d77
from tests.history_columns_evidence import check_history_source
from tests.native_numeric_evidence import assert_energy_comparison_source
from tests.test_native_energy_baseline import EVIDENCE, EXTRA, ROOT, digest

EXTENDED = EVIDENCE / "observations.json"
DATA = json.loads(EXTENDED.read_bytes())
BASE = json.loads((EVIDENCE / "baseline.json").read_bytes())
RUNS = DATA["runs"]
CURRENT = EVIDENCE / "guarded.json"
GUARDED = json.loads(CURRENT.read_bytes())
REPLAY = EVIDENCE / "replayed.json"
AFTER_ASCII = json.loads(REPLAY.read_bytes())


def test_q12_jobs_bind_current_code_and_all_known_owners():
    assert digest(EXTENDED) == "953b8f11223234bd3adb0652f30ce3194f3b040d0664ef2b53361d1a7004bbdc"
    assert DATA["tree"] == "07faa3e25291c56a391a4841edf33cb3a8babb7b"
    assert DATA["sources"] == BASE["sources"]
    changed = {k for k, v in DATA["modules_sha256_lf"].items() if BASE["modules_sha256_lf"][k] != v}
    assert changed == {"energy_tools.py", "native_energy_scl.py"}
    assert digest(CURRENT) == "83d507575d4892ab7e41b1b20ea1b0986974d0bf5397128a122499b5df325c5c"
    assert GUARDED["tree"] == "b45ac1313a6de7555af90c128d6cea97217b43fd"
    assert GUARDED["sources"] == DATA["sources"]
    changed = {k for k, v in DATA["modules_sha256_lf"].items() if GUARDED["modules_sha256_lf"][k] != v}
    assert changed == {"native_energy.py", "native_energy_scl.py"}
    assert digest(REPLAY) == "95ff8eb12f12ea078a70035d64430aaa457b315e8bdeceb346b8f2e700bf2632"
    assert AFTER_ASCII["head"] == "a4f39922f9941ded1c950ecef9f7f10bb503c3af"
    assert AFTER_ASCII["tree"] == "0af9ed8c95a50739616dd7764bd89f04b687660f"
    assert AFTER_ASCII["previous_sha256_lf"] == digest(CURRENT)
    assert AFTER_ASCII["sources"] == GUARDED["sources"]
    before, after = GUARDED["modules_sha256_lf"], AFTER_ASCII["modules_sha256_lf"]
    assert before.keys() == after.keys() and {k for k in before if before[k] != after[k]} == {"energy_tools.py"}
    path = EVIDENCE.parent / "q12-sliding-ratio/binary.json"
    assert digest(path) == "d8da5bd8da289b59f40e3919adbd9da33c421383adaf7aae646e607672c7074a"
    replay = json.loads(path.read_bytes())
    assert replay["head"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert replay["sources"] == AFTER_ASCII["sources"] and replay["previous_sha256_lf"] == digest(CURRENT)
    live = replay["modules_sha256_lf"]
    assert live.keys() == after.keys()
    assert {k for k in live if live[k] != after[k]} == {
        "energy_tools.py", "domain/results/energy.py", "domain/results/mpp_shards.py",
    }
    latest = path.with_name("binary-d35b.json")
    assert digest(latest) == "fc2192be8cc60f15f12f9c8535f08443c2417c119ea608927ba2190c4ab03e53"
    new = json.loads(latest.read_bytes())
    assert new["head"] == "65c6664aa31bd18ea0d82a476e1b49158b7da6cd"
    assert new["tree"] == "6361b011f11d0a5d4bbb301c132638fed6a5238c"
    assert new["snapshot"] == "4fe13d201ff17c7627394d750de59fbe4b58796e8fdab86a9abd84b515731937"
    assert new["sources"] == replay["sources"] and new["previous_sha256_lf"] == digest(CURRENT)
    assert new["modules_sha256_lf"].keys() == live.keys()
    assert {k for k in live if live[k] != new["modules_sha256_lf"][k]} == {"domain/results/mpp_shards.py"}
    live = new["modules_sha256_lf"]
    ids = set()
    for data in [new, replay, AFTER_ASCII]:
        for r in data["runs"]:
            ids.update((r["job"], r["native"]["jobs"][0]["job_id"]))
    assert len(ids) == 24
    for a, b in zip(replay["runs"], new["runs"], strict=True):
        assert a.keys() == b.keys()
        for k in a.keys() - {"job", "native", "artifacts", "audit"}:
            assert a[k] == b[k]
        for name in ("energy_balance.csv", "part_energy.csv"):
            assert a["artifacts"][name] == b["artifacts"][name]
        assert a["native"].keys() == b["native"].keys()
        assert all(a["native"][k] == b["native"][k] for k in a["native"] if k != "jobs")
        x, = a["native"]["jobs"]
        y, = b["native"]["jobs"]
        assert x.keys() == y.keys() and all(x[k] == y[k] for k in x if k not in {"job_id", "script_sha256"})
        assert a["audit"].keys() == b["audit"].keys()
        assert all(a["audit"][k] == b["audit"][k] for k in a["audit"] if k not in {"pid", "echo_sha256"})
    recent = path.with_name("binary-d53.json")
    assert digest(recent) == "6d2dab06dc45592879676116654dc621aeb1179534f0a9d5a9a85879e4682f54"
    current_run = json.loads(recent.read_bytes())
    assert current_run["head"] == "9f9131caea704f8e2629562bbff7d27fdc0e7c52"
    assert current_run["tree"] == "006a215a59fdcde3463aea4d39f581e7c53f6797"
    assert current_run["snapshot"] == "8b9b6a7d1bfffef500f2b055c229c6996bad76544a62c20b58dd3ff93c8cfa0f"
    assert set(current_run["modules_sha256_lf"]) == set(live)
    assert {k for k, v in live.items() if current_run["modules_sha256_lf"][k] != v} == {"energy_tools.py"}
    live = current_run["modules_sha256_lf"]
    assert current_run["previous_sha256_lf"] == digest(CURRENT)
    assert current_run["plan_sha256"] == "dd9a516fb30b1625888c9eb1c24bc83ff11ec08d82281760fe653587ccf8f3f2"
    oldest = path.with_name("binary410-d53.json")
    assert digest(oldest) == "ab54fcf69bc3fb78b0587ef4fbf4a7861292da5758928961ca12e3dfd1f1985e"
    extra = json.loads(oldest.read_bytes())
    for key in ("head", "tree", "snapshot", "plan_sha256", "modules_sha256_lf", "sources"):
        assert current_run[key] == extra[key]
    assert current_run["sources"] == new["sources"] and extra["previous_sha256_lf"] == digest(latest)
    assert extra["test_sha256_lf"] == digest(ROOT / "tests/test_check_energy_native.py")
    assert len(extra["report_sha256"]) == 64
    direct = json.loads(path.with_name("direct-d53.json").read_bytes())
    version = "4.10.0.1"
    old_build = [r for r in direct["runs"] if r["version"] == version]
    assert len(old_build) == 3 and {r["profile"] for r in old_build} == {"compact"}
    assert sum(r["native"]["sample_count"] for r in extra["runs"]) == 52762
    assert sum(r["series"]["part_rows"] for r in extra["runs"]) == 8288
    for data, reference in [(current_run, new["runs"]), (extra, new["runs"][1::2])]:
        for a, b in zip(reference, data["runs"], strict=True):
            ids.update((b["job"], b["native"]["jobs"][0]["job_id"]))
            assert a.keys() == b.keys()
            assert all(a[k] == b[k] for k in a.keys() - {"job", "native", "artifacts", "audit"})
            for name in ("energy_balance.csv", "part_energy.csv"):
                assert a["artifacts"][name] == b["artifacts"][name]
            for group, excluded in [
                ("native", {"jobs"}), ("audit", {"pid", "echo_sha256"}),
            ]:
                if data is extra:
                    excluded |= {"file_version", "executable_sha256"} if group == "native" else {"source_config_sha256"}
                assert a[group].keys() == b[group].keys()
                assert all(a[group][k] == b[group][k] for k in a[group].keys() - excluded)
            x, = a["native"]["jobs"]
            y, = b["native"]["jobs"]
            excluded = {"job_id", "script_sha256"}
            if data is extra:
                excluded.add("executable_sha256")
                assert b["native"]["file_version"] == version and b["profile"] == "compact"
                assert {r["exe_sha256"] for r in old_build} == {y["executable_sha256"]}
                assert y["executable_sha256"] == b["native"]["executable_sha256"]
                assert {r["source_config_sha256"] for r in old_build} == {b["audit"]["source_config_sha256"]}
            assert x.keys() == y.keys() and all(x[k] == y[k] for k in x.keys() - excluded)
            assert b["audit"]["pid"] > 0 and len(b["audit"]["echo_sha256"]) == 64
            assert x["script_sha256"]["commands.cfile"] == y["script_sha256"]["commands.cfile"]
            assert x["script_sha256"]["energy.scl"] != y["script_sha256"]["energy.scl"]
    assert len(ids) == 36
    current_path = path.with_name("binary-d68.json")
    oldest_path = path.with_name("binary410-d68.json")
    assert digest(current_path) == "0008e249c18d85cd8d13b2feb757e8318cebe32d54ac64db4bfa65882436e339"
    assert digest(oldest_path) == "c42a7c4a93009b4a00825f441c562db3d1d4911fc7808fa270411fc3ef05d94b"
    measured = json.loads(current_path.read_bytes())
    measured_410 = json.loads(oldest_path.read_bytes())
    assert measured["head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert measured["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert measured["snapshot"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    assert measured["plan_sha256"] == "b4c4ece43b440dbfc895840dbf7f5fd0f5c8f11ae4ce75a78044a0ab57b8b7ec"
    for key in ("head", "tree", "snapshot", "plan_sha256", "modules_sha256_lf", "sources"):
        assert measured[key] == measured_410[key]
    assert measured_410["test_sha256_lf"] == digest(ROOT / "tests/test_check_energy_native.py")
    assert len(measured_410["report_sha256"]) == 64 and measured_410["report_sha256"] != extra["report_sha256"]
    after = measured["modules_sha256_lf"]
    assert after.keys() == live.keys()
    assert {name for name in live if after[name] != live[name]} == {
        "domain/results/energy.py", "domain/results/energy_readers.py", "energy_tools.py",
    }
    live = after
    for original, updated in ((current_run, measured), (extra, measured_410)):
        assert updated["previous_sha256_lf"] == original["previous_sha256_lf"]
        assert updated["sources"] == original["sources"]
        for a, b in zip(original["runs"], updated["runs"], strict=True):
            ids.update((b["job"], b["native"]["jobs"][0]["job_id"]))
            assert a.keys() == b.keys()
            assert all(a[k] == b[k] for k in a.keys() - {"job", "native", "artifacts", "audit"})
            for group, exclude in (("native", {"jobs"}), ("artifacts", {"summary.json"}), ("audit", {"pid", "echo_sha256"})):
                assert a[group].keys() == b[group].keys()
                assert all(a[group][k] == b[group][k] for k in a[group].keys() - exclude)
            assert b["audit"]["pid"] > 0 and len(b["audit"]["echo_sha256"]) == 64
            x, = a["native"]["jobs"]
            y, = b["native"]["jobs"]
            assert x.keys() == y.keys()
            assert all(x[k] == y[k] for k in y.keys() - {"job_id", "script_sha256"})
            assert x["script_sha256"]["commands.cfile"] == y["script_sha256"]["commands.cfile"]
            assert x["script_sha256"]["energy.scl"] != y["script_sha256"]["energy.scl"]
            assert b["audit"]["only_staged_paths_differ"] is True
    assert len(ids) == 48
    assert sum(row["native"]["sample_count"] for run in (measured, measured_410) for row in run["runs"]) == 158286
    assert sum(row["series"]["part_rows"] for run in (measured, measured_410) for row in run["runs"]) == 24864
    path72 = path.with_name("binary-d72.json")
    assert digest(path72) == "d32921f6c4c82c066065c4bb54e4f6ad22593d772b6efb2b23c3c9302178b5cc"
    recent = json.loads(path72.read_bytes())
    assert recent["head"] == "2d5d432e0bab94fb94d7b771a25aef5d08738874"
    assert recent["tree"] == "256242729c50f184b4c1bdc64b631ebfb2a61b85"
    assert recent["snapshot"] == "d80d00a2951fc179ad88442faa4878a2594b1b4d1c5c97dd47a239badc6c11d5"
    assert recent["plan_sha256"] == "0f17dd4dea7200ab53930158e8ee70d73e87233ba9d53aac1e779129c57f8e94"
    assert recent["audit_sha256"] == "822d398c0d6da1163adf52e5e2f9ea26731aa994ff55f95147b3843157ba4634"
    assert recent.keys() == measured.keys()
    assert recent["task"] == "Q12" and recent["sources"] == measured["sources"]
    assert recent["previous_sha256_lf"] == {
        current_path.name: digest(current_path), oldest_path.name: digest(oldest_path),
    }
    modules = recent["modules_sha256_lf"]
    assert modules.keys() == live.keys()
    assert {name for name in modules if modules[name] != live[name]} == {
        "energy_tools.py", "domain/results/energy.py", "domain/results/energy_readers.py",
    }
    _assert_five_version_replay(path, measured, recent, ids)
    _assert_binout_sources_and_replay(recent)
    runs = replay["runs"]
    assert len(runs) == 4 and sum(r["native"]["jobs"][0]["samples"] for r in runs) == 105524
    assert sum(r["series"]["part_rows"] for r in runs) == 16576
    jobs = {j for r in runs + AFTER_ASCII["runs"] for j in (r["job"], r["native"]["jobs"][0]["job_id"])}
    assert len(jobs) == 16
    for archived, fresh in zip(AFTER_ASCII["runs"], runs, strict=True):
        for key in ("case", "profile", "parameters", "status", "verdict", "exact_f32_after_conversion", "max_abs_error"):
            assert archived[key] == fresh[key]
        a, b = archived["native"]["jobs"][0], fresh["native"]["jobs"][0]
        assert all(b[k] == v for k, v in a.items() if k not in {"job_id", "script_sha256"})
        metrics = fresh["series"]
        assert archived["artifacts"]["part_energy.csv"] == fresh["artifacts"]["part_energy.csv"]
        assert archived["artifacts"]["energy_balance.csv"] == metrics["prior_columns_sha256"]
        assert metrics["new_sha256"] == fresh["artifacts"]["energy_balance.csv"]
        expected = (161, 0, 0) if fresh["case"] == "heart" else (988, 967, 12)
        assert (metrics["defined"], metrics["nonzero"], metrics["missing"]["floor"]) == expected
    bolt = DATA["sources"]["bolt"]
    assert set(bolt["sha256"]) == {"binout0000", "binout0004", "binout0005", "binout0007"}
    assert bolt["requested_file"] == "binout0004" and set(bolt["shard_owners"].values()) == {"binout0000"}
    assert set(DATA["sources"]["heart"]["sha256"]) == {"binout"}


def _assert_binout_sources_and_replay(recent):
    """Bind all native measurements to D72. D77 and D81 replay these files offline."""
    modules = recent["modules_sha256_lf"]
    assert set(NUMERIC_MODULES) == {"domain/results/energy.py", "domain/results/energy_readers.py"}
    for name, checksum in modules.items():
        actual = ROOT / "src/ls_prepost_mcp" / name
        ref = recent["head"] + ":" + actual.relative_to(ROOT).as_posix()
        original = subprocess.check_output(["git", "cat-file", "blob", ref], cwd=ROOT, timeout=30)
        assert hashlib.sha256(original).hexdigest() == checksum, name
        if name == "native_results.py":
            check_history_source(actual, checksum)
            continue
        if name == "native_energy.py":
            assert_energy_comparison_source(actual, checksum)
            continue
        if name == "domain/results/energy_readers.py":
            assert_native_energy_reader(actual, checksum, recent, "binout")
        # The shared reader check also pins both numerical modules to their D77 blobs.
        expected = NUMERIC_MODULES.get(name, checksum)
        assert (expected != checksum) == (name in NUMERIC_MODULES)
        assert digest(actual) == expected, name

    directory = ROOT / "docs/decisions/evidence/q12-review-round5"
    path = directory / "binout-offline-d77.json"
    assert digest(path) == "ff08b1d07fb72151b1efe1c744832b605072437a64ece4f51544c662f9cc8a43"
    replay = json.loads(path.read_bytes())
    verify_d77(replay["source"])
    assert replay["source"]["count"] == 1390
    assert replay["archive"] == recent["head"] and replay["native_executed"] is False
    assert replay["driver_sha256"] == "b3e8e713ba256fd89040e8f0e4a73f92bf804d3cfa4ff629d12dcf2c0cb9f0ee"
    # assert_native_energy_reader binds every D75 row to its D72 parent, child,
    # program, commands and both CSVs. Require the exact same 20 distinct rows.
    prior = json.loads((directory / "offline-d75.json").read_bytes())
    assert replay["runs"] == {"binout": prior["runs"]["binout"]}

    # D81 validates the timestamp and sample lexemes before converting them.
    strict_path = directory / "binout-offline-d81.json"
    assert digest(strict_path) == "a9cd901e3ad6461a6efbbfb6143fdafb1fd2d2823c72fe02f42d72eb789c29f1"
    strict = json.loads(strict_path.read_bytes())
    assert strict["source"] == {
        "head": "76d4aff0815fcca9292c0b0eeda88cc1c5389560",
        "tree": "51ad174a6f1248a015d1743a34d9b63bbb04b678",
        "snapshot": "61597f3e923a58ab6efbd2334ed4ba0672b389fb6824a7b3b53e0bdc37405ef4",
        "count": 1416,
    }
    assert strict["driver_sha256"] == "45d819bfb827dcfef69b27e493c7a4c09e086b136fe468805248d7effdef88e5"
    assert strict["archive"] == recent["head"] and strict["native_executed"] is False
    assert strict["runs"] == replay["runs"]


def _assert_five_version_replay(path, previous, current, ids):
    builds = path.with_name("direct-d68.json")
    assert digest(builds) == "fdf3dcdc87d148179ac6dc11f00c2b522470cc9782dee180c628d052757e3dd6"
    archive = json.loads(builds.read_bytes())
    for name in ("energy_tools.py", "domain/results/energy.py", "domain/results/energy_readers.py"):
        assert previous["modules_sha256_lf"][name] == archive["modules_sha256_lf"]["src/ls_prepost_mcp/" + name]
    versions = {f"4.{minor}.0.1" for minor in range(10, 15)}
    expected = {(v, profile, case) for v in versions for profile in ("full", "compact") for case in ("heart", "bolt")}
    rows = current["runs"]
    assert len(rows) == 20
    assert {(r["native"]["file_version"], r["profile"], r["case"]) for r in rows} == expected
    assert sum(r["native"]["sample_count"] for r in rows) == 527620
    assert sum(r["series"]["part_rows"] for r in rows) == 82880
    earlier = {(r["case"], r["profile"]): r for r in previous["runs"]}
    fresh_ids = set()
    for row in rows:
        version = row["native"]["file_version"]
        build = [r for r in archive["runs"] if r["version"] == version]
        assert len(build) == 3
        old = earlier[row["case"], row["profile"]]
        assert old.keys() == row.keys()
        for name in row.keys() - {"job", "native", "audit", "artifacts"}:
            assert old[name] == row[name], name
        for group, ignored in (
            ("native", {"jobs", "file_version", "executable_sha256"}),
            ("audit", {"pid", "echo_sha256", "source_config_sha256"}),
            ("artifacts", {"summary.json"}),
        ):
            assert old[group].keys() == row[group].keys()
            assert all(old[group][key] == row[group][key] for key in row[group].keys() - ignored)
        before, = old["native"]["jobs"]
        child, = row["native"]["jobs"]
        assert before.keys() == child.keys()
        for key in child.keys() - {"job_id", "script_sha256", "executable_sha256"}:
            assert before[key] == child[key], key
        assert before["script_sha256"].keys() == child["script_sha256"].keys()
        assert before["script_sha256"]["commands.cfile"] == child["script_sha256"]["commands.cfile"]
        assert before["script_sha256"]["energy.scl"] != child["script_sha256"]["energy.scl"]
        assert row["audit"]["only_staged_paths_differ"] is True
        assert row["audit"]["pid"] > 0 and len(row["audit"]["echo_sha256"]) == 64
        assert row["native"]["executable_sha256"] == child["executable_sha256"]
        assert {r["exe_sha256"] for r in build} == {child["executable_sha256"]}
        assert {r["source_config_sha256"] for r in build} == {row["audit"]["source_config_sha256"]}
        fresh_ids.update((row["job"], child["job_id"]))
    assert len(fresh_ids) == 40 and len(ids | fresh_ids) == 88
    assert len({r["audit"]["echo_sha256"] for r in rows}) == 20
    assert len({r["native"]["jobs"][0]["script_sha256"]["energy.scl"] for r in rows}) == 20


def test_guarded_replays_use_new_jobs_and_preserve_every_historical_curve_and_bound():
    joined = [*BASE["runs"], *RUNS, *GUARDED["runs"]]
    ids = [uid for r in joined for uid in (r["job"], r["native"]["jobs"][0]["job_id"])]
    assert len(ids) == len(set(ids)) == 24
    for old, new in zip(RUNS, GUARDED["runs"], strict=True):
        for key in ("case", "profile", "status", "verdict", "parameters", "max_abs_error",
                    "exact_f32_after_conversion"):
            assert old[key] == new[key]
        for name in ("energy_balance.csv", "part_energy.csv"):
            assert old["artifacts"][name] == new["artifacts"][name]
        assert {k: v for k, v in old["native"].items() if k != "jobs"} == {
            k: v for k, v in new["native"].items() if k != "jobs"
        }
        first, second = (r["native"]["jobs"][0] for r in (old, new))
        assert len(new["native"]["jobs"]) == 1
        for key in ("csv_sha256", "input_sha256", "executable_sha256", "samples", "series",
                    "max_time_error", "max_abs_error", "shard"):
            assert first[key] == second[key]
        assert first["script_sha256"]["energy.scl"] != second["script_sha256"]["energy.scl"]
        audit = new["audit"]
        assert audit["guarded_reads"] == (16 if new["case"] == "heart" else 18)
        assert audit["pid"] > 0 and audit["returncode"] == 0 and audit["graphics"] is False
        assert len(audit["echo_sha256"]) == len(audit["source_config_sha256"]) == 64


def test_binout_replay_after_ascii_integration_preserves_coverage_and_original_native_program():
    joined = [*BASE["runs"], *RUNS, *GUARDED["runs"], *AFTER_ASCII["runs"]]
    ids = [uid for r in joined for uid in (r["job"], r["native"]["jobs"][0]["job_id"])]
    assert len(ids) == len(set(ids)) == 32
    for old, new in zip(GUARDED["runs"], AFTER_ASCII["runs"], strict=True):
        for key in ("case", "profile", "status", "verdict", "parameters", "max_abs_error",
                    "exact_f32_after_conversion"):
            assert old[key] == new[key]
        for name in ("energy_balance.csv", "part_energy.csv"):
            assert old["artifacts"][name] == new["artifacts"][name]
        assert {k: v for k, v in old["native"].items() if k != "jobs"} == {
            k: v for k, v in new["native"].items() if k != "jobs"
        }
        assert len(new["native"]["jobs"]) == 1
        first, second = (r["native"]["jobs"][0] for r in (old, new))
        for key in ("csv_sha256", "input_sha256", "executable_sha256", "samples", "series",
                    "max_time_error", "max_abs_error", "shard"):
            assert first[key] == second[key]
        audit = new["audit"]
        assert audit["only_staged_paths_differ"] is True
        assert audit["previous_script_sha256"] == first["script_sha256"]["energy.scl"]
        assert first["script_sha256"]["commands.cfile"] == second["script_sha256"]["commands.cfile"]
        assert audit["guarded_reads"] == (16 if new["case"] == "heart" else 18)
        assert audit["pid"] > 0 and audit["returncode"] == 0 and audit["graphics"] is False
        assert len(audit["echo_sha256"]) == len(audit["source_config_sha256"]) == 64
    assert sum(r["native"]["sample_count"] for r in AFTER_ASCII["runs"]) == 105524


def test_both_new_profiles_now_cover_the_old_omissions():
    assert len(RUNS) == 4
    jobs = [
        r[k] if k == "job" else r["native"]["jobs"][0]["job_id"]
        for r in RUNS + BASE["runs"]
        for k in ("job", "native")
    ]
    assert len(set(jobs)) == 16
    assert sum(r["native"]["sample_count"] for r in RUNS) == 105524
    assert sum(r["native"]["series_count"] for r in RUNS) == 176
    for row, prev in zip(RUNS, BASE["runs"], strict=True):
        assert row["status"] == "succeeded" and row["verdict"] == "metrics_only_no_thresholds"
        assert row["case"] == prev["case"] and row["parameters"] == prev["parameters"]
        source = DATA["sources"][row["case"]]
        proof = row["native"]
        assert (
            proof["status"] == "verified_subset"
            and proof["executable_sha256"] == prev["native"]["executable_sha256"]
        )
        assert proof["shard_owners"] == source["shard_owners"]
        (native,) = proof["jobs"]
        assert native["max_time_error"] == 0 and row["exact_f32_after_conversion"]
        assert native["input_sha256"] == source["sha256"][native["shard"]]
        assert proof["branches"]["matsum"]["entity_ids"] == source["entity_ids"]
        for branch in ("glstat", "matsum"):
            actual = proof["branches"][branch]
            stored = source["nonzero_stored_samples"][branch]
            assert set(actual["components"]) == set(row["max_abs_error"][branch]) == set(stored)
            assert all(v == 0 for key, v in stored.items() if key.startswith("eroded_"))
            assert actual["stored_components_not_compared"] == []
            previous = set(prev["native"]["branches"][branch]["components"])
            assert set(actual["components"]) == previous.union(EXTRA if branch == "glstat" else set())
        if row["case"] == "heart":
            assert (native["series"], native["samples"]) == (42, 6762)
            assert native["max_abs_error"] == 3.0495733085444954e-05
            assert "hourglass_energy" not in proof["branches"]["glstat"]["components"]
        else:
            assert (native["series"], native["samples"]) == (46, 46000)
            assert native["max_abs_error"] == 0
        for name in ("energy_balance.csv", "part_energy.csv"):
            assert row["artifacts"][name] == prev["artifacts"][name]


def test_two_public_sources_keep_distinct_ids_and_consistent_native_and_host_artifacts():
    for first, last in (RUNS[:2], RUNS[2:]):
        assert first["profile"] == "full" and first["native"]["file_version"] == "4.13.0.1"
        assert last["profile"] == "compact" and last["native"]["file_version"] == "4.14.0.1"
        assert first["native"]["executable_sha256"] != last["native"]["executable_sha256"]
        assert first["native"]["jobs"][0]["csv_sha256"] == last["native"]["jobs"][0]["csv_sha256"]
        for key in ("energy_balance.csv", "part_energy.csv"):
            assert first["artifacts"][key] == last["artifacts"][key]


def test_public_call_examples_are_the_recorded_requests():
    blocks = (EVIDENCE / "report.md").read_text(encoding="utf8").split("~~~json")[1:]
    full, compact = (json.loads(block.split("~~~")[0]) for block in blocks)
    assert compact["operation"] == "check_energy" and compact["execution"] == "direct"
    for params, row in [(full, RUNS[0]), (compact["arguments"], RUNS[-1])]:
        case = row["case"]
        assert params.pop("path") == case + "/" + DATA["sources"][case]["requested_file"]
        assert dict(ratio_floor=1e-3, relative_floor=1e-12, **params) == {
            k: v for k, v in row["parameters"].items() if v is not None
        }
