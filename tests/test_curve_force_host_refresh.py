"""Check the refreshed raw RCFORC selection and its link to retained XYPlot comparisons."""

import hashlib
import json
import subprocess
from pathlib import Path

from tests.compact_policy_evidence import assert_compact_direct_extension
from tests.results_help_evidence import check_entry_source

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs/decisions/evidence/q07-public-force"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_real_force_inputs_and_filter_outputs_survive_the_database_extension():
    record = BASE / "host-d34.json"
    assert digest(record) == "63a8c1687643b156a38a1dd314acc1c1348356beeda74d9c9e3dcb2d2a6c1f82"
    current = json.loads(record.read_bytes())
    old = json.loads((BASE / "observations.json").read_bytes())
    matrix = json.loads((BASE / "matrix-d14.json").read_bytes())
    assert current["actual_git_revision"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert current["tree"] == "6b55cee8228233ee0e76b9e879975bb0a9be640d"
    assert current["fresh_native_execution"] is False
    assert current["dataset_commit"] == old["commit"]
    assert len(set(current["units_git_blobs"].values())) == 1
    assert old["modules_sha256_lf"] == matrix["modules_sha256_lf"]
    pins = current["source_identity"]
    for name, signature in pins.items():
        archived = subprocess.check_output(["git", "show", current["actual_git_revision"] + ":" + name], cwd=ROOT)
        assert hashlib.sha256(archived.replace(b"\r\n", b"\n")).hexdigest() == signature
    changed = [
        name for name, signature in old["modules_sha256_lf"].items()
        if pins["src/ls_prepost_mcp/" + name] != signature
    ]
    assert changed == current["refreshed_modules"] == ["domain/results/curves.py", "results_target_tools.py"]
    assert len(current["host"]) == 5 and current["matched_csv_files"] == 120
    jobs = set()
    formulas = {(v["profile"], v["case"]): v for v in current["formulas"]}
    assert len(formulas) == 10
    for observed, original in zip(current["host"], old["host"], strict=True):
        assert observed.keys() == original.keys()
        assert all(observed[k] == original[k] for k in observed.keys() - {"jobs"})
        assert set(observed["jobs"]) == {"full", "compact"}
        assert len(observed["filters"]) == 8
        assert set(observed["xy_pair_sha256"]) == {"s", "ms"}
        for profile, pair in observed["jobs"].items():
            jobs.update(pair + original["jobs"][profile])
            proof = formulas[profile, observed["case"]]
            assert proof["job_id"] == pair[1] and proof["formula_count"] == 10
    assert len(jobs) == 40
    comparisons = [row for batch in old["native"] + matrix["native"] for row in batch["comparisons"]]
    assert len(comparisons) == current["prior_comparisons"] == 80
    assert sum(r["samples"] for r in comparisons) == current["prior_samples"] == 120_000


def test_fresh_jobs_reproduce_every_previous_force_formula_and_csv():
    earlier = BASE / "host-d33.json"
    assert digest(earlier) == "a60aad2f8a5b65409d376a8e728dd9a255ba70ed9a9b6b6a04a6adba109c1e20"
    previous = json.loads(earlier.read_bytes())
    new = json.loads((BASE / "host-d34.json").read_bytes())
    assert previous["actual_git_revision"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0"
    assert previous["source_repository"] == new["source_repository"]
    assert previous["dataset_commit"] == new["dataset_commit"]
    before, after = previous["source_identity"], new["source_identity"]
    assert set(before) <= set(after)
    assert {k for k, v in after.items() if before.get(k) != v} == {
        "src/ls_prepost_mcp/" + m + ".py" for m in ("domain/results/curves", "core/contracts", "compact_server", "server")
    }
    all_jobs = set()
    for old, fresh in zip(previous["host"], new["host"], strict=True):
        assert fresh == dict(old, jobs=fresh["jobs"])
        for row in (old, fresh):
            for jobs in row["jobs"].values():
                all_jobs.update(jobs)
    assert len(all_jobs) == 40
    for old, fresh in zip(previous["formulas"], new["formulas"], strict=True):
        assert fresh["job_id"] != old["job_id"]
        assert fresh == dict(old, job_id=fresh["job_id"])


def test_server_change_preserves_five_real_force_cases_and_all_formula_outputs():
    path = BASE / "host-d56.json"
    assert digest(path) == "209b1fde205768c0e9552cb78638b88cc5f36588aa1b74ae9dc70d2e37251bcf"
    fresh = json.loads(path.read_bytes())
    previous = json.loads((BASE / "host-d34.json").read_bytes())
    assert fresh["actual_git_revision"] == "9d77ff8f0070e80a7162c399969cc46dbb07ad93"
    assert fresh["tree"] == "b039eef489d9815e59a6841618defa14799c9f98"
    assert fresh["source_snapshot_sha256"] == "f1c33484e536f3b282cd8ce597a5df192b0c26d804e8509b6f742794a20d9509"
    assert fresh["source_count"] == 1276 and fresh["fresh_native_execution"] is False
    assert fresh.keys() == previous.keys()
    changed = {name for name in previous if previous[name] != fresh[name]}
    assert changed == {"actual_git_revision", "tree", "source_snapshot_sha256", "source_count",
                       "source_identity", "formulas", "host", "units_git_blobs"}
    assert set(previous["units_git_blobs"].values()) == set(fresh["units_git_blobs"].values())
    before, after = previous["source_identity"], fresh["source_identity"]
    assert before.keys() == after.keys()
    assert {name for name in before if before[name] != after[name]} == {"src/ls_prepost_mcp/server.py"}
    for name, expected in after.items():
        blob = subprocess.check_output(["git", "show", fresh["actual_git_revision"] + ":" + name], cwd=ROOT)
        assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == expected
    assert fresh["matched_csv_files"] == 120
    ids = set()
    for name in ("observations.json", "host-d33.json", "host-d34.json", "host-d56.json"):
        for row in json.loads((BASE / name).read_bytes())["host"]:
            assert set(row["jobs"]) == {"full", "compact"}
            for jobs in row["jobs"].values():
                assert len(jobs) == 2 and ids.isdisjoint(jobs)
                ids.update(jobs)
    assert len(ids) == 80
    for prior, row in zip(previous["host"], fresh["host"], strict=True):
        assert row == dict(prior, jobs=row["jobs"]) and row["samples"] == 1500
        assert len(row["filters"]) == 8 and set(row["xy_pair_sha256"]) == {"s", "ms"}
    mapping = {(item["case"], profile): pair[1] for item in fresh["host"] for profile, pair in item["jobs"].items()}
    assert len(mapping) == len(fresh["formulas"]) == 10
    for prior, formula in zip(previous["formulas"], fresh["formulas"], strict=True):
        assert formula["job_id"] == mapping.pop((formula["case"], formula["profile"]))
        assert formula == dict(prior, job_id=formula["job_id"]) and formula["formula_count"] == 10
    assert not mapping


def test_alias_argument_guard_preserves_all_real_force_samples_and_filters():
    record = BASE / "host-d62.json"
    assert digest(record) == "2dcc8f2fcea4265e039fca9c9da9bcb5d60f7d21d426627624de84bc78de1fd9"
    fresh = json.loads(record.read_bytes())
    previous = json.loads((BASE / "host-d56.json").read_bytes())
    assert fresh["actual_git_revision"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
    assert fresh["tree"] == "84fa9528b71db30271b98daa337c49fe61ac10dc"
    assert fresh["source_snapshot_sha256"] == "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7"
    assert fresh["source_count"] == 1295 and fresh["fresh_native_execution"] is False
    assert fresh.keys() == previous.keys()
    changed = {name for name in previous if previous[name] != fresh[name]}
    assert changed == {"actual_git_revision", "tree", "source_snapshot_sha256", "source_count",
                       "source_identity", "formulas", "host", "units_git_blobs"}
    assert set(previous["units_git_blobs"].values()) == set(fresh["units_git_blobs"].values())
    before, after = previous["source_identity"], fresh["source_identity"]
    assert before.keys() == after.keys()
    assert {name for name in before if before[name] != after[name]} == {"src/ls_prepost_mcp/server.py"}
    for name, expected in after.items():
        if name == "src/ls_prepost_mcp/compact_server.py":
            assert_compact_direct_extension(ROOT / name, expected)
        elif name == "src/ls_prepost_mcp/native/commands.py":
            raw = subprocess.check_output(["git", "show", fresh["tree"] + ":" + name], cwd=ROOT)
            assert hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() == expected
        else:
            check_entry_source(ROOT / name, expected)
    assert fresh["matched_csv_files"] == 120
    ids = set()
    for name in ("observations.json", "host-d33.json", "host-d34.json", "host-d56.json", "host-d62.json"):
        for row in json.loads((BASE / name).read_bytes())["host"]:
            assert set(row["jobs"]) == {"full", "compact"}
            for jobs in row["jobs"].values():
                assert len(jobs) == 2 and ids.isdisjoint(jobs)
                ids.update(jobs)
    assert len(ids) == 100
    for prior, row in zip(previous["host"], fresh["host"], strict=True):
        assert row == dict(prior, jobs=row["jobs"]) and row["samples"] == 1500
        assert len(row["filters"]) == 8 and set(row["xy_pair_sha256"]) == {"s", "ms"}
    mapping = {(item["case"], profile): pair[1] for item in fresh["host"] for profile, pair in item["jobs"].items()}
    assert len(mapping) == len(fresh["formulas"]) == 10
    for prior, formula in zip(previous["formulas"], fresh["formulas"], strict=True):
        assert formula["job_id"] == mapping.pop((formula["case"], formula["profile"]))
        assert formula == dict(prior, job_id=formula["job_id"]) and formula["formula_count"] == 10
    assert not mapping


def test_native_command_change_preserves_the_two_profile_force_inputs_and_all_exports():
    record = BASE / "host-d68.json"
    assert digest(record) == "36834e04d4cd98b617826ef611e4ecee4b1a7c9b45bccc9f920600380307df8c"
    latest = json.loads(record.read_bytes())
    fresh = json.loads((BASE / "host-d62.json").read_bytes())
    assert latest["actual_git_revision"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert latest["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert latest["source_snapshot_sha256"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    assert latest["source_count"] == 1333 and latest["fresh_native_execution"] is False
    assert latest.keys() == fresh.keys()
    assert {key for key in fresh if fresh[key] != latest[key]} == {
        "actual_git_revision", "capture_driver_sha256", "formulas", "host", "refreshed_modules",
        "review_driver_sha256", "source_count", "source_identity", "source_snapshot_sha256", "tree", "units_git_blobs",
    }
    assert latest["refreshed_modules"] == [*fresh["refreshed_modules"], "native/commands.py"]
    assert set(latest["units_git_blobs"].values()) == set(fresh["units_git_blobs"].values())
    before, after = fresh["source_identity"], latest["source_identity"]
    assert before.keys() == after.keys()
    assert {name for name in before if before[name] != after[name]} == {"src/ls_prepost_mcp/native/commands.py"}
    for name, expected in after.items():
        if name == "src/ls_prepost_mcp/compact_server.py":
            assert_compact_direct_extension(ROOT / name, expected)
        else:
            check_entry_source(ROOT / name, expected)
    _assert_fresh_exports(fresh, latest, ("host-d68.json",))


def test_new_compact_route_replays_both_profiles_on_all_five_real_inputs():
    record = BASE / "host-d69r.json"
    assert digest(record) == "b3ce5ef75690dbc9b1783a3e362dd617b7c0b26400bbeff6dde61d5bf446b8d3"
    latest = json.loads(record.read_bytes())
    previous = json.loads((BASE / "host-d68.json").read_bytes())
    assert latest["actual_git_revision"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert latest["tree"] == "a65b482710788d1c2250d84d62d5384235b52ff0"
    assert latest["source_snapshot_sha256"] == "bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496"
    assert latest["source_count"] == 1349 and latest["fresh_native_execution"] is False
    assert latest.keys() == previous.keys()
    assert {name for name in latest if previous[name] != latest[name]} == {
        "actual_git_revision", "tree", "source_snapshot_sha256", "source_count",
        "source_identity", "formulas", "host", "units_git_blobs",
    }
    assert set(latest["units_git_blobs"].values()) == set(previous["units_git_blobs"].values())
    before, after = previous["source_identity"], latest["source_identity"]
    assert before.keys() == after.keys()
    assert {key for key in before if before[key] != after[key]} == {"src/ls_prepost_mcp/compact_server.py"}
    for name, expected in after.items():
        check_entry_source(ROOT / name, expected)
    _assert_fresh_exports(previous, latest, ("host-d68.json", "host-d69r.json"))


def _assert_fresh_exports(fresh, latest, rounds):
    assert latest["matched_csv_files"] == 120
    ids = set()
    for name in ("observations.json", "host-d33.json", "host-d34.json", "host-d56.json", "host-d62.json", *rounds):
        for row in json.loads((BASE / name).read_bytes())["host"]:
            assert set(row["jobs"]) == {"full", "compact"}
            for jobs in row["jobs"].values():
                assert len(jobs) == 2 and ids.isdisjoint(jobs)
                ids.update(jobs)
    assert len(ids) == 100 + 20 * len(rounds)
    for prior, row in zip(fresh["host"], latest["host"], strict=True):
        assert row == dict(prior, jobs=row["jobs"]) and row["samples"] == 1500
        assert len(row["filters"]) == 8 and set(row["xy_pair_sha256"]) == {"s", "ms"}
    mapping = {(item["case"], profile): pair[1] for item in latest["host"] for profile, pair in item["jobs"].items()}
    assert len(mapping) == len(latest["formulas"]) == 10
    for prior, formula in zip(fresh["formulas"], latest["formulas"], strict=True):
        assert formula["job_id"] == mapping.pop((formula["case"], formula["profile"]))
        assert formula == dict(prior, job_id=formula["job_id"]) and formula["formula_count"] == 10
    assert not mapping
