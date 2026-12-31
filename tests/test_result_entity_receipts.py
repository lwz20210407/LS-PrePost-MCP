"""Link G04 result queries to existing public input manifests and matched Q03 jobs."""

import hashlib
import json
import subprocess
from pathlib import Path

from tests.mixed_pick_evidence import before_mixed_picks

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
FILE = EV / "g04-result-selectors/observations.json"
DATA = json.loads(FILE.read_bytes())
CASES = {row["case"]: row for row in DATA["cases"]}


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def feature_replay():
    path = EV / "g04-feature-predicate/geometry-replay.json"
    assert digest(path) == "9a5c909b4b2712f34ea3bfa8b8f112e62e3e135c62c4f42e237db990e9fc3ca8"
    replay = json.loads(path.read_bytes())
    assert replay["previous_sha256_lf"] == digest(EV / "g04-part-selector-replay/geometry-replay.json")
    latest_path = EV / "g04-segment-scope/geometry-replay.json"
    assert digest(latest_path) == "2175c87c6367c24e6fac046d49955a70e8e409956d988e71f5e8d2d6c8665731"
    latest = json.loads(latest_path.read_bytes())
    assert latest["previous_sha256_lf"] == digest(path)
    now, old = latest["modules_sha256_lf"], replay["modules_sha256_lf"]
    assert now.keys() == old.keys()
    assert sorted(k for k in old if old[k] != now[k]) == latest["changed_sources"] == [
        "domain/results/lasso_backend.py", "model_target_tools.py",
    ]
    current_path = EV / "g04-paired-replay/geometry-replay.json"
    assert digest(current_path) == "8e1f45300f11df100885d57866c178ad3ab79e08e24ce046b0ca21ad2c1899dc"
    paired = json.loads(current_path.read_bytes())
    assert paired["previous_sha256_lf"] == digest(latest_path)
    assert paired["tree"] == "1b8766b823bb8d0c540e29963d7f20186c2da3e8" and paired["source_file_count"] == 1226
    assert paired["measured_source"] == dict(
        actual_git_head="565bf203fb9d52a31c2a74469a995b75749d2b52", working_tree_dirty=False,
        source_snapshot_sha256="1c7846ba41f1a3025375a80cb9d035d254c9bf37e3156708bb9abc7cdcbbeaf4", git_diff_sha256=hashlib.sha256(b"").hexdigest(),
    )
    assert paired["source_before_after_equal"] and paired["history_unique_jobs"] == 416
    same = ("task", "reader", "sources", "totals", "baseline_sha256_lf", "native_executed", "solver_executed")
    assert all(paired[key] == latest[key] for key in same)
    assert not paired["solver_executed"] and not paired["native_executed"]
    current = paired["modules_sha256_lf"]
    assert current.keys() == now.keys()
    assert sorted(k for k in now if current[k] != now[k]) == paired["changed_sources"] == [
        "entity_query.py", "model_target_tools.py",
    ]
    archived, jobs = set(), set()
    for earlier, row in zip(latest["cases"], paired["cases"], strict=True):
        assert row == dict(earlier, runs=row["runs"])
        assert row["runs"].keys() == earlier["runs"].keys() == {"full", "compact"}
        for profile, ids in row["runs"].items():
            before = earlier["runs"][profile]
            assert before.keys() == ids.keys()
            archived.update(before.values())
            for uid in ids.values():
                assert len(uid) == 32 and int(uid, 16) >= 0 and uid not in jobs
                jobs.add(uid)
    assert len(jobs) == len(archived) == 52 and jobs.isdisjoint(archived)
    fresh_path = EV / "g04-geometry-reader/geometry-replay.json"
    assert digest(fresh_path) == "d3ab0a29f913517febae8797557fb5ebdf7b6c14f2caaa24a66b155d6e58cf11"
    fresh = json.loads(fresh_path.read_bytes())
    assert fresh["previous_sha256_lf"] == digest(current_path)
    assert fresh["tree"] == "44c2ceabddab922de1da85e5093cf109f612443e" and fresh["source_file_count"] == 1282
    assert fresh["measured_source"] == dict(
        actual_git_head="a443cb2110d84ec6e51b8ea3cbd551f17d9368cd", working_tree_dirty=False,
        source_snapshot_sha256="c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e",
        git_diff_sha256=hashlib.sha256(b"").hexdigest(),
    )
    assert fresh["source_before_after_equal"] and fresh["history_unique_jobs"] == 468
    assert all(fresh[key] == paired[key] for key in same)
    observed = fresh["modules_sha256_lf"]
    assert observed.keys() == current.keys()
    assert sorted(k for k in current if current[k] != observed[k]) == fresh["changed_sources"] == [
        "domain/results/lasso_backend.py", "model_target_tools.py",
    ]
    for name, token in current.items():
        if token != observed[name]:
            source = paired["measured_source"]["actual_git_head"] + ":src/ls_prepost_mcp/" + name
            blob = subprocess.check_output(["git", "show", source], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == token
    live_path = EV / "g04-contact-geometry-recheck/geometry-replay.json"
    assert digest(live_path) == "22fca70267000e8ac56bc5707732ac02cf5857950f04cbf3d95cd89f9744250a"
    live = json.loads(live_path.read_bytes())
    assert live["previous_sha256_lf"] == digest(fresh_path)
    assert live["tree"] == "84fa9528b71db30271b98daa337c49fe61ac10dc" and live["source_file_count"] == 1295
    assert live["measured_source"] == dict(
        actual_git_head="426616d8770b2c9db0ccd2f9e13104891230b436", working_tree_dirty=False,
        source_snapshot_sha256="fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7",
        git_diff_sha256=hashlib.sha256(b"").hexdigest(),
    )
    assert live["source_before_after_equal"] and live["history_unique_jobs"] == 520
    assert all(live[k] == fresh[k] for k in same)
    sources = live["modules_sha256_lf"]
    assert sources.keys() == observed.keys()
    assert [k for k in observed if sources[k] != observed[k]] == live["changed_sources"] == ["model_target_tools.py"]
    for name, token in sources.items():
        if observed[name] != token:
            old_blob = fresh["tree"] + ":src/ls_prepost_mcp/" + name
            blob = subprocess.check_output(["git", "show", old_blob], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == observed[name]
    reader_path = EV / "g04-field-precision/geometry-replay.json"
    assert digest(reader_path) == "7b16ef94255238d1530f979291759a6cd4eada8b5f3a36cc6cd1c402166a0106"
    reader = json.loads(reader_path.read_bytes())
    assert reader["previous_sha256_lf"] == digest(live_path)
    assert reader["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4" and reader["source_file_count"] == 1333
    assert reader["measured_source"] == dict(
        actual_git_head="ee5d35c810e1eec60c47a9795940f082dfe33741", working_tree_dirty=False,
        source_snapshot_sha256="ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1",
        git_diff_sha256=hashlib.sha256(b"").hexdigest(),
    )
    assert reader["source_before_after_equal"] and reader["history_unique_jobs"] == 572
    assert all(reader[k] == live[k] for k in same)
    modules = reader["modules_sha256_lf"]
    assert modules.keys() == sources.keys()
    assert [k for k in sources if modules[k] != sources[k]] == reader["changed_sources"] == [
        "domain/results/lasso_backend.py"
    ]
    for name, token in modules.items():
        if sources[name] != token:
            old_blob = live["tree"] + ":src/ls_prepost_mcp/" + name
            blob = subprocess.check_output(["git", "show", old_blob], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == sources[name]
    current_path = EV / "g04-save-schema/geometry-replay.json"
    assert digest(current_path) == "814feae80c22552b17a7cc3cb14f4b4f9b39728ae6800e97bd90cb8c2b3de792"
    current_run = json.loads(current_path.read_bytes())
    assert current_run["previous_sha256_lf"] == digest(reader_path)
    assert current_run["tree"] == "75dc6a763e2188c69f6e2e7442d1053b79d3720c" and current_run["source_file_count"] == 1367
    assert current_run["measured_source"] == dict(
        actual_git_head="5e3412a86e86a682b83b30334c798104d2e32ad5", working_tree_dirty=False,
        source_snapshot_sha256="d052d1b8054efedda0d7fae17d925ae77aa2d01fc28a3ccb81575c962405ae82",
        git_diff_sha256=hashlib.sha256(b"").hexdigest(),
    )
    assert current_run["source_before_after_equal"] and current_run["history_unique_jobs"] == 624
    assert all(current_run[k] == reader[k] for k in same)
    bound = current_run["modules_sha256_lf"]
    assert bound.keys() == modules.keys()
    assert [k for k in bound if bound[k] != modules[k]] == current_run["changed_sources"] == ["model_target_tools.py"]
    for name, token in bound.items():
        if modules[name] != token:
            old_blob = reader["tree"] + ":src/ls_prepost_mcp/" + name
            blob = subprocess.check_output(["git", "show", old_blob], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == modules[name]
    endpoint_path = EV / "g04-endpoint-geometry/geometry-replay.json"
    assert digest(endpoint_path) == "7ebfd3192908fdb50734ffa9a5fc6ed543e5e7a224b4ee14d6d1764ce4ed8e01"
    endpoint = json.loads(endpoint_path.read_bytes())
    assert endpoint["previous_sha256_lf"] == digest(current_path)
    assert endpoint["tree"] == "b24aa2a8a5b1b4373bc6ec1ecfc644e084ff6417" and endpoint["source_file_count"] == 1407
    assert endpoint["measured_source"] == dict(
        actual_git_head="3b497c6068c2c70b976ac9592892546dedab384b", working_tree_dirty=False,
        source_snapshot_sha256="3e04c8da4e7e6fe5f10268387ee2007a600004e847fa8d65664a8868dc4dacf1",
        git_diff_sha256=hashlib.sha256(b"").hexdigest(),
    )
    assert endpoint["source_before_after_equal"] and all(endpoint[k] == current_run[k] for k in same)
    latest_modules = endpoint["modules_sha256_lf"]
    added = {"domain/model/endpoint_ownership.py", "domain/model/selectors.py"}
    assert latest_modules.keys() == bound.keys() | added
    changed = sorted(name for name, token in latest_modules.items() if bound.get(name) != token)
    assert changed == endpoint["changed_sources"] == sorted(added | {"entity_query.py"})
    old_blob = current_run["tree"] + ":src/ls_prepost_mcp/entity_query.py"
    blob = subprocess.check_output(["git", "show", old_blob], cwd=ROOT)
    assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == bound["entity_query.py"]
    for name, token in latest_modules.items():
        assert hashlib.sha256(before_mixed_picks(ROOT / "src/ls_prepost_mcp" / name)).hexdigest() == token
    all_jobs = set()
    baseline = 0
    for report in [DATA, *(json.loads((EV / folder / "geometry-replay.json").read_bytes()) for folder in (
            "g04-result-selectors", "g03-result-surface", "g04-endpoint-replay", "g04-target-replay",
            "g04-part-selector-replay", "g04-feature-predicate", "g04-segment-scope", "g04-paired-replay"))]:
        for row in report["cases"]:
            if report is DATA:
                all_jobs.update(row["jobs"].values())
                all_jobs.update(row.get("q03", {}).get("jobs", {}).values())
            else:
                for ids in row["runs"].values():
                    all_jobs.update(ids.values())
        baseline += 52
        assert len(all_jobs) == baseline
    assert baseline == fresh["history_unique_jobs"]
    checked = set()
    for row, previous in zip(fresh["cases"], paired["cases"], strict=True):
        assert row == dict(previous, runs=row["runs"])
        assert row["runs"].keys() == previous["runs"].keys()
        for profile, entries in row["runs"].items():
            assert entries.keys() == previous["runs"][profile].keys()
            for uid in entries.values():
                assert len(uid) == 32 and int(uid, 16) >= 0 and uid not in checked
                checked.add(uid)
    assert len(checked) == 52 and checked.isdisjoint(all_jobs)
    new = set()
    for row, prior in zip(live["cases"], fresh["cases"], strict=True):
        assert row == dict(prior, runs=row["runs"]) and row["runs"].keys() == prior["runs"].keys()
        for profile, entries in row["runs"].items():
            assert entries.keys() == prior["runs"][profile].keys()
            for uid in entries.values():
                assert len(uid) == 32 and int(uid, 16) >= 0 and uid not in new
                new.add(uid)
    assert len(new) == 52 and new.isdisjoint(checked | all_jobs)
    history = checked | new | all_jobs
    assert len(history) == reader["history_unique_jobs"]
    measured = set()
    for row, prior in zip(reader["cases"], live["cases"], strict=True):
        assert row == dict(prior, runs=row["runs"]) and row["runs"].keys() == prior["runs"].keys()
        for profile, entries in row["runs"].items():
            assert entries.keys() == prior["runs"][profile].keys()
            for uid in entries.values():
                assert len(uid) == 32 and int(uid, 16) >= 0 and uid not in measured
                measured.add(uid)
    assert len(measured) == 52 and measured.isdisjoint(history)
    history |= measured
    assert len(history) == current_run["history_unique_jobs"]
    for row, prior in zip(current_run["cases"], reader["cases"], strict=True):
        assert row == dict(prior, runs=row["runs"]) and row["runs"].keys() == prior["runs"].keys()
        for profile, entries in row["runs"].items():
            assert entries.keys() == prior["runs"][profile].keys()
            for uid in entries.values():
                assert len(uid) == 32 and int(uid, 16) >= 0 and uid not in history
                history.add(uid)
    assert len(history) == endpoint["history_unique_jobs"] == 676
    for row, prior in zip(endpoint["cases"], current_run["cases"], strict=True):
        assert row == dict(prior, runs=row["runs"]) and row["runs"].keys() == prior["runs"].keys()
        for profile, entries in row["runs"].items():
            assert entries.keys() == prior["runs"][profile].keys()
            for uid in entries.values():
                assert len(uid) == 32 and int(uid, 16) >= 0 and uid not in history
                history.add(uid)
    assert len(history) == 728
    return replay


def test_joined_result_probe_uses_the_same_six_public_families():
    assert digest(FILE) == "03a612f03c45b4776c812bf90769aec88cb4cfcc8e3034b99343928f789f6670"
    assert DATA["tree"] == "c42dc609ff49973e1acf546cefd7aec4f41303e0"
    assert DATA["native_executed"] is False and DATA["reader"] == "lasso-python 2.0.4"
    sources = DATA["sources"]
    assert len(sources) == 6 and {row["key"] for row in CASES.values()} == set(sources)
    inputs = json.loads((EV / "q02-fringe-display/titles.json").read_bytes())["sources"]
    for key in ("bolt", "projectile", "uqpy", "solid-int"):
        assert sources[key] == dict(family_sha256=inputs[key]["family_sha256"], volumes=inputs[key]["files"])
    beams = json.loads((EV / "q05-beam-axial/evidence.json").read_bytes())["shared_backend_readback"]["cases"]
    for key, case in zip(("beam", "beamip"), beams, strict=True):
        hashes = sorted(case["family_sha256"].items())
        lines = "".join(f"{name}\t{sha}\n" for name, sha in hashes)
        assert sources[key] == dict(
            family_sha256=hashlib.sha256(lines.encode()).hexdigest(), volumes=len(hashes)
        )


def test_macro_pick_geometry_replay_matches_every_historical_observation():
    file = FILE.with_name("geometry-replay.json")
    assert digest(file) == "c6e1be328be7c98b5cfb660c1d9ccc21229fb140e97abf1b944893302692ff74"
    fresh = json.loads(file.read_bytes())
    assert fresh["tree"] == "ebfa90b6977e020b745367d062428095ebad7598"
    assert fresh["baseline_sha256_lf"] == digest(FILE)
    assert fresh["native_executed"] is False
    assert fresh["sources"] == DATA["sources"] and fresh["reader"] == DATA["reader"]
    assert fresh["modules_sha256_lf"]["entity_query.py"] == (
        "061f9e2c1693eccd0ed6896ae0f2d4177553a93d791e536e3f23568b22c27a52")
    assert fresh["modules_sha256_lf"]["result_entities.py"] == (
        "17bfe23365bbbcde05ac1d2a5f106e847c3be77ce26b4b9b996b815bf68a3686")
    actual, previous = set(), set()
    for new, row in zip(fresh["cases"], DATA["cases"], strict=True):
        case = json.loads(json.dumps(row))
        assert new["case"] == case["case"] and set(new["runs"]) == {"full", "compact"}
        previous.update(case.pop("jobs").values())
        if "q03" in case:
            previous.update(case["q03"].pop("jobs").values())
        payload = json.dumps(case, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        assert hashlib.sha256(payload).hexdigest() == new["observation_sha256"]
        for jobs in new["runs"].values():
            assert set(jobs) == ({"query", "field"} if "q03" in case else {"query"})
            actual.update(jobs.values())
    assert len(actual) == len(previous) == 52 and not actual.intersection(previous)


def test_direct_surface_support_replayed_every_g04_and_q03_job():
    path = EV / "g03-result-surface/geometry-replay.json"
    assert digest(path) == "7ca4272a021180fce9674ac2a824ed66484cdf580bf846ceaeee8dcffc2a2945"
    fresh = json.loads(path.read_bytes())
    assert fresh["tree"] == "b19d6a174a5bcec960a3558cdf66d4428c2e85cd"
    assert fresh["baseline_sha256_lf"] == digest(FILE)
    prior = FILE.with_name("geometry-replay.json")
    assert fresh["previous_sha256_lf"] == digest(prior)
    assert fresh["native_executed"] is False and fresh["sources"] == DATA["sources"]
    assert fresh["reader"] == DATA["reader"]
    assert fresh["modules_sha256_lf"]["entity_query.py"] == (
        "1867604abdb337bda87ce11779d72c18c6ff2084f9cb10150da2def45739f38f"
    )
    assert fresh["modules_sha256_lf"]["result_entities.py"] == (
        "9c266f41edeb7fcf96ef1785633d2c2ea5d6575cf066a0b782d617e047120ae7")
    assert feature_replay()["modules_sha256_lf"]["result_entities.py"] != fresh["modules_sha256_lf"]["result_entities.py"]
    historical, jobs = set(), set()
    for row, old, new in zip(DATA["cases"], json.loads(prior.read_bytes())["cases"], fresh["cases"], strict=True):
        assert set(new["runs"]) == {"full", "compact"}
        assert row["case"] == old["case"] == new["case"]
        assert old["observation_sha256"] == new["observation_sha256"]
        historical.update(row["jobs"].values())
        if "q03" in row:
            historical.update(row["q03"]["jobs"].values())
        for profile, run in new["runs"].items():
            assert set(run) == ({"query", "field"} if "q03" in row else {"query"})
            historical.update(old["runs"][profile].values())
            jobs.update(run.values())
    assert len(historical) == 104 and len(jobs) == 52 and not jobs.intersection(historical)


def test_keyword_endpoint_owners_preserve_all_g04_and_q03_result_observations():
    path = EV / "g04-endpoint-replay/geometry-replay.json"
    assert digest(path) == "dbd15c76f016baaa8d6a2bd3c247dcf7060ac73284edd4a7ec1ac77c9318e29e"
    replay = json.loads(path.read_bytes())
    last = EV / "g03-result-surface/geometry-replay.json"
    prior = json.loads(last.read_bytes())
    older = json.loads(FILE.with_name("geometry-replay.json").read_bytes())
    assert replay["task"] == "G04" and replay["tree"] == "adbb19e41120596e44ecde9ebf22973791783bca"
    assert replay["source_before_after_equal"] and replay["source_file_count"] == 1085
    assert replay["measured_source"] == dict(
        actual_git_head="76a39ca33175919c4687caa6ad59f5d7af8fdf6f", working_tree_dirty=False,
        git_diff_sha256=hashlib.sha256(b"").hexdigest(),
        source_snapshot_sha256="661546d1b1a26d7c31dd4fd0714c3be929608a397f340b525e379f302bf44638",
    )
    assert replay["native_executed"] is replay["solver_executed"] is False
    assert replay["baseline_sha256_lf"] == digest(FILE) and replay["previous_sha256_lf"] == digest(last)
    assert replay["sources"] == prior["sources"] == DATA["sources"]
    assert replay["reader"] == prior["reader"] == DATA["reader"]
    modules = replay["modules_sha256_lf"]
    assert set(modules) == set(prior["modules_sha256_lf"]) and len(modules) == 5
    changed = sorted(k for k, v in modules.items() if prior["modules_sha256_lf"][k] != v)
    assert changed == replay["changed_sources"] == ["entity_query.py"]
    current_source = json.loads((EV / "g04-part-selector-replay/geometry-replay.json").read_bytes())
    updated = feature_replay()["modules_sha256_lf"]
    for name in ("entity_query.py", "result_entities.py"):
        assert (updated[name] != current_source["modules_sha256_lf"][name]) == (name == "result_entities.py")
        assert (current_source["modules_sha256_lf"][name] != modules[name]) == (name == "entity_query.py")
    history, current = set(), set()
    for original, earlier, previous, fresh in zip(
        DATA["cases"], older["cases"], prior["cases"], replay["cases"], strict=True
    ):
        assert fresh["case"] == previous["case"] == earlier["case"] == original["case"]
        assert fresh["observation_sha256"] == previous["observation_sha256"] == earlier["observation_sha256"]
        history.update(original["jobs"].values())
        history.update(original.get("q03", {}).get("jobs", {}).values())
        assert set(fresh["runs"]) == {"full", "compact"}
        for profile, jobs in fresh["runs"].items():
            assert set(jobs) == ({"query", "field"} if "q03" in original else {"query"})
            history.update(earlier["runs"][profile].values())
            history.update(previous["runs"][profile].values())
            current.update(jobs.values())
    assert len(history) == replay["history_unique_jobs"] == 156
    assert len(current) == 52 and history.isdisjoint(current)
    assert replay["totals"] == dict(query=38, partial=28, rejected=10, rows=4238,
                                     scalars=4204, fields=14, comparisons=2854)


def test_target_tools_replay_is_disjoint_and_preserves_result_rows_and_fields():
    previous_path = EV / "g04-endpoint-replay/geometry-replay.json"
    path = EV / "g04-target-replay/geometry-replay.json"
    assert digest(path) == "43c314ca29f5e2f5ff34db1fd9c31ed67c4f1b6c5bcf5ba0e66202268b73cefd"
    previous = json.loads(previous_path.read_bytes())
    fresh = json.loads(path.read_bytes())
    assert fresh["previous_sha256_lf"] == digest(previous_path)
    assert fresh["tree"] == "e90a6ad1f8535cfe749e5d3370b72619a7e4952e"
    assert fresh["measured_source"] == dict(
        actual_git_head="6b5baf01ebd042d0d9962f0a6f2cb607f285869d", working_tree_dirty=False,
        git_diff_sha256=hashlib.sha256(b"").hexdigest(),
        source_snapshot_sha256="9dbae94e0fcf357a399e434f7f8f42916616eddd77be57ef7463f5b5c9434cbd",
    )
    assert fresh["source_file_count"] == 1096 and fresh["source_before_after_equal"]
    for key in ("task", "native_executed", "solver_executed", "reader", "sources", "totals", "baseline_sha256_lf"):
        assert fresh[key] == previous[key]
    new, old = fresh["modules_sha256_lf"], previous["modules_sha256_lf"]
    assert new.keys() == old.keys()
    assert [k for k in old if old[k] != new[k]] == fresh["changed_sources"] == ["model_target_tools.py"]
    scope = EV / "g04-part-selector-replay/geometry-replay.json"
    assert digest(scope) == "da72bf38fa732960ad3afbea5a6c2fed5f5136068ee1b4860721d42b5f8ef320"
    latest = json.loads(scope.read_bytes())
    assert latest["previous_sha256_lf"] == digest(path)
    assert latest["tree"] == "24f9fc978db50c05fc3b10eb8f87cb1d0ee93e12"
    assert latest["source_file_count"] == 1116 and latest["source_before_after_equal"]
    assert latest["measured_source"] == dict(
        actual_git_head="612b716bdc6fc79ab7f228a440b8d74fa89a3c64", working_tree_dirty=False,
        git_diff_sha256=hashlib.sha256(b"").hexdigest(),
        source_snapshot_sha256="85f36d1c03402f719fd277fe48f967d5066e4ff84140e69efca63fed4d9668bb",
    )
    for key in ("task", "native_executed", "solver_executed", "reader", "sources", "totals", "baseline_sha256_lf"):
        assert latest[key] == fresh[key]
    current = latest["modules_sha256_lf"]
    assert current.keys() == new.keys()
    assert [k for k in new if new[k] != current[k]] == latest["changed_sources"] == ["entity_query.py"]
    replayed = feature_replay()
    assert replayed["tree"] == "1ef73e38d2ba8f022492ed380d505181f08f9c09"
    assert replayed["source_before_after_equal"] and replayed["source_file_count"] == 1143
    assert replayed["measured_source"] == dict(
        actual_git_head="8efc07c5290709cfabffbe11b0b29e7fccf75ac0", working_tree_dirty=False,
        git_diff_sha256=hashlib.sha256(b"").hexdigest(),
        source_snapshot_sha256="1669a0fcb2cbe0920f6168fcc19581925b271e0d70bd0d6f9d7e634be4d6423a",
    )
    for key in ("task", "native_executed", "solver_executed", "reader", "sources", "totals", "baseline_sha256_lf"):
        assert replayed[key] == latest[key]
    active = replayed["modules_sha256_lf"]
    assert active.keys() == current.keys()
    assert [k for k in current if active[k] != current[k]] == replayed["changed_sources"] == ["result_entities.py"]
    historical = {uid for row in DATA["cases"] for uid in row["jobs"].values()}
    historical.update(uid for row in DATA["cases"] for uid in row.get("q03", {}).get("jobs", {}).values())
    for archive in (FILE.with_name("geometry-replay.json"), EV / "g03-result-surface/geometry-replay.json",
                    previous_path):
        replay = json.loads(archive.read_bytes())
        historical.update(uid for row in replay["cases"] for run in row["runs"].values() for uid in run.values())
    assert len(historical) == fresh["history_unique_jobs"] == 208
    seen = set()
    for row, prior in zip(fresh["cases"], previous["cases"], strict=True):
        assert row == dict(prior, runs=row["runs"]) and set(row["runs"]) == {"full", "compact"}
        for profile, jobs in row["runs"].items():
            assert jobs.keys() == prior["runs"][profile].keys()
            for uid in jobs.values():
                assert len(uid) == 32 and bytes.fromhex(uid).hex() == uid and uid not in seen
                seen.add(uid)
    assert len(seen) == 52 and seen.isdisjoint(historical)
    historical.update(seen)
    assert len(historical) == latest["history_unique_jobs"] == 260
    jobs = set()
    for row, prior in zip(latest["cases"], fresh["cases"], strict=True):
        assert row == dict(prior, runs=row["runs"]) and set(row["runs"]) == {"full", "compact"}
        for profile, run in row["runs"].items():
            assert run.keys() == prior["runs"][profile].keys()
            for uid in run.values():
                assert len(uid) == 32 and bytes.fromhex(uid).hex() == uid and uid not in jobs
                jobs.add(uid)
    assert len(jobs) == 52 and jobs.isdisjoint(historical)
    historical.update(jobs)
    assert len(historical) == replayed["history_unique_jobs"] == 312
    jobs = set()
    for row, prior in zip(replayed["cases"], latest["cases"], strict=True):
        assert row == dict(prior, runs=row["runs"]) and set(row["runs"]) == {"full", "compact"}
        for profile, run in row["runs"].items():
            assert run.keys() == prior["runs"][profile].keys()
            for uid in run.values():
                assert len(uid) == 32 and bytes.fromhex(uid).hex() == uid and uid not in jobs
                jobs.add(uid)
    assert len(jobs) == 52 and jobs.isdisjoint(historical)

    historical.update(jobs)
    segment = json.loads((EV / "g04-segment-scope/geometry-replay.json").read_bytes())
    assert len(historical) == segment["history_unique_jobs"] == 364
    assert segment["tree"] == "f3fdeb79e4812d94d75025cc13fa8c25a0e22401"
    assert segment["source_file_count"] == 1181 and segment["source_before_after_equal"]
    assert segment["measured_source"] == dict(
        actual_git_head="b946e7b515ffe656b47f4b25f36d8f148b241640", working_tree_dirty=False,
        git_diff_sha256=hashlib.sha256(b"").hexdigest(),
        source_snapshot_sha256="56e84cec7e53f2d1d6753b0d173b2165d2ae8b1bf536475063dc1daefbe1212b",
    )
    for key in ("task", "native_executed", "solver_executed", "reader", "sources", "totals", "baseline_sha256_lf"):
        assert segment[key] == replayed[key]
    jobs = set()
    for row, prior in zip(segment["cases"], replayed["cases"], strict=True):
        assert row == dict(prior, runs=row["runs"]) and set(row["runs"]) == {"full", "compact"}
        for profile, run in row["runs"].items():
            assert run.keys() == prior["runs"][profile].keys()
            for uid in run.values():
                assert len(uid) == 32 and bytes.fromhex(uid).hex() == uid and uid not in jobs
                jobs.add(uid)
    assert len(jobs) == 52 and jobs.isdisjoint(historical)


def test_actual_query_examples_and_q03_counts():
    blocks = FILE.with_name("report.md").read_text(encoding="utf8").split("~~~json")[1:]
    full, compact = (json.loads(b.split("~~~")[0]) for b in blocks)
    assert compact["operation"] == "query_entities" and compact["execution"] == "direct"
    for case, params in (("ansys-axial", full), ("uqpy-1", compact["arguments"])):
        assert params.pop("path") == CASES[case]["key"] + "/d3plot"
        assert params == CASES[case]["parameters"]
    assert len(CASES) == len(DATA["cases"]) == 19
    records = list(CASES.values())
    compared = [r["q03"] for r in records if "q03" in r]
    assert all(set(r["jobs"]) == {"full", "compact"} for r in records + compared)
    assert len({uid for r in records + compared for uid in r["jobs"].values()}) == 52
    partial = [r for r in records if r["status"] == "partial"]
    assert len(partial) == 14 and sum(r["count"] for r in partial) == 2119
    assert sum(r["scalar_count"] for r in partial) == 2102
    assert all(r["max_abs_error"] == 0 for r in partial if r["scalar_count"])
    assert len(compared) == 7 and sum(r["count"] for r in compared) == 1427
    for r in partial:
        if r["parameters"]["selector"]["entity_type"] in ("shell", "solid"):
            assert r["q03"]["count"] == r["count"] and r["q03"]["max_abs_error"] == 0


def test_unavailable_part_links_remain_unknown_and_unsafe_queries_refused():
    for name in ("ansys-axial", "lasso-axial", "uqpy-1", "uqpy-2", "uqpy-3", "projectile-deleted"):
        row = CASES[name]
        assert row["part_id_scope"] == "unconfirmed_title_ids" and row["unknown_part_count"] == row["count"]
    assert CASES["projectile-deleted"]["deleted"] == 614
    assert CASES["bolt-reference"]["count"] == 17 and CASES["bolt-deformed"]["count"] == 51
    assert CASES["bolt-sphere"]["count"] == 2 and CASES["bolt-parts"]["count"] == 7
    shell = [CASES[f"uqpy-{i}"] for i in range(1, 4)]
    assert len({r["ids_i64le_sha256"] for r in shell}) == 1
    assert len({r["values_f64le_sha256"] for r in shell}) == 3
    for name in ("no-ordinal-beam", "no-ordinal-shell", "no-average", "outside-stored", "no-truncation"):
        row = CASES[name]
        assert row["status"] == "failed" and row["error"] and "count" not in row
