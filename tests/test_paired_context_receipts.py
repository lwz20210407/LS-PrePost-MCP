"""The paired-state example must keep source identity, shared ownership and all scalar checks."""

import hashlib
import json
import math
import re
from pathlib import Path

from tests.export_notice_evidence import SERVICE_NAME, check_nonexport_service
from tests.history_columns_evidence import HISTORY, check_history_source
from tests.mixed_pick_evidence import before_mixed_picks
from tests.quality_source_evidence import check_after_d75
from tests.shell_segment_evidence import DISPATCH, before_shell_segments

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence/g04-paired-identify"
FILE = FOLDER / "context-38.json"
RECORD = json.loads(FILE.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_context_replay_source_and_prior_counterexamples():
    assert digest(FILE) == "99215894f822adea9180b340f635a1fc862b25796c870e4b093aec7972af8ff0"
    assert digest(FOLDER / "evidence.json") == RECORD["baseline_sha256_lf"]
    assert RECORD["revision"] == "9a9983a75954c9d258dae2ac924f8c8a5ee3e972"
    assert RECORD["tree"] == "7abb4a99d5288fc565b2e04d17c2054a13f9887c"
    assert RECORD["snapshot"] == "99cb9c8daa19fd984367108a9f46dfd099ca2a07c9f8cd2a74e7a9ebaee415af"
    assert RECORD["source_count"] == 1200 and RECORD["native"] is False
    assert set(RECORD["modules"]) == {
        "examples/workflows/engineering_request.py",
        "examples/workflows/macro_pick.py",
        "examples/workflows/paired_context.py",
        "examples/workflows/paired_identify.py",
        "examples/workflows/selector_states.py",
        "src/ls_prepost_mcp/domain/model/deck.py",
        "src/ls_prepost_mcp/domain/model/geometry.py",
        "src/ls_prepost_mcp/domain/model/operations.py",
        "src/ls_prepost_mcp/domain/model/quality.py",
        "src/ls_prepost_mcp/domain/results/family.py",
        "src/ls_prepost_mcp/domain/results/lasso_backend.py",
        "src/ls_prepost_mcp/entity_query.py",
        "src/ls_prepost_mcp/field_metrics_tools.py",
        "src/ls_prepost_mcp/history_tools.py",
        "src/ls_prepost_mcp/model_target_tools.py",
        "src/ls_prepost_mcp/post_backend.py",
        "src/ls_prepost_mcp/post_tools.py",
        "src/ls_prepost_mcp/result_entities.py",
    }
    path = FOLDER / "context-40.json"
    assert digest(path) == "d16c12063fb1df3d699a96cee852fe2896cf833f6062b630c3d7bd97a563972e"
    active = json.loads(path.read_bytes())
    assert active["revision"] == "b7f357e49ac83756a7352c510fcbaef76e18eb6d"
    assert active["tree"] == "3dfa2ba78fbb32966923dc8cb036a4a46ad2773f"
    assert active["snapshot"] == "9f2b8563c41e0bd9a9791ad0b64a78e23a5f737b38dcefc0e1490486b76f1819"
    assert active["source_count"] == 1193 and active["native"] is False
    assert active["baseline_sha256_lf"] == RECORD["baseline_sha256_lf"]
    prior, current = RECORD["modules"], active["modules"]
    assert {n for n, h in prior.items() if h != current[n]} == {
        "src/ls_prepost_mcp/" + n + ".py" for n in ("field_metrics_tools", "history_tools", "post_tools")
    }
    assert current.keys() - prior.keys() == {
        "src/ls_prepost_mcp/" + n + ".py"
        for n in ("core/contracts", "domain/results/export", "domain/results/invariants",
                  "tensor_field", "jobs", "service", "server")
    }
    extra_path = FOLDER / "context-38-bindings.json"
    assert digest(extra_path) == "1067e2b09a90883aeec9a81095fe676a26abaa7ecec4ed766a5b3dfbbce45529"
    supplement = json.loads(extra_path.read_bytes())
    assert supplement["includes_sha256_lf"] == digest(FILE)
    for key in ("revision", "tree", "snapshot", "source_count"):
        assert supplement[key] == RECORD[key]
    additions = supplement["modules_sha256_lf"]
    assert additions.keys() == current.keys() - prior.keys()
    restored = {**prior, **additions}
    assert {n for n, h in restored.items() if current[n] != h} == {
        "src/ls_prepost_mcp/" + n + ".py"
        for n in ("field_metrics_tools", "history_tools", "post_tools", "tensor_field")
    }
    recent_path = FOLDER / "context-45.json"
    assert digest(recent_path) == "3acee30a20d73a072c813ed9edce998ec2445579777ae5b78ceb9ccb3a4792cf"
    recent = json.loads(recent_path.read_bytes())
    assert recent["revision"] == "565bf203fb9d52a31c2a74469a995b75749d2b52"
    assert recent["tree"] == "1b8766b823bb8d0c540e29963d7f20186c2da3e8"
    assert recent["snapshot"] == "1c7846ba41f1a3025375a80cb9d035d254c9bf37e3156708bb9abc7cdcbbeaf4"
    assert recent["source_count"] == 1226 and recent["native"] is False
    for name in ("task", "profiles", "baseline_sha256_lf", "counterexamples"):
        assert recent[name] == active[name] == RECORD[name]
    bound = recent["modules"]
    assert bound.keys() == restored.keys()
    assert {k for k in bound if bound[k] != restored[k]} == {
        "src/ls_prepost_mcp/entity_query.py", "src/ls_prepost_mcp/model_target_tools.py",
    }
    latest_path = FOLDER / "context-49b.json"
    assert digest(latest_path) == "df42ef8d61b9fffbd23a33d0b0adbf36e73a67af6c1ca2180dac173c641206b3"
    latest = json.loads(latest_path.read_bytes())
    assert latest["revision"] == "e2d2d955d80acf9cccbd96d9871aa30ef209c9cc"
    assert latest["tree"] == "576dbf519536ddabd1978c8104509c5c2a1095e9"
    assert latest["snapshot"] == "161e6cceee604cae07299cf59851a2c5bffb7addd3d077eb8d6e87eafa89b5a8"
    assert latest["source_count"] == 1240 and latest["native"] is False
    for name in ("task", "profiles", "baseline_sha256_lf", "counterexamples"):
        assert latest[name] == recent[name]
    new = latest["modules"]
    # The keyword path uses model.selectors.resolve even for explicit ID predicates.
    assert new.keys() == bound.keys() | {"src/ls_prepost_mcp/domain/model/selectors.py"}
    assert {k for k in bound if bound[k] != new[k]} == {
        "src/ls_prepost_mcp/domain/model/operations.py", "src/ls_prepost_mcp/domain/model/quality.py",
    }
    candidate_path = FOLDER / "context-57.json"
    assert digest(candidate_path) == "1b3e32830f57b11c6ef78a6868ef617c3f12589abdb077af95bc11d68be399a2"
    candidate = json.loads(candidate_path.read_bytes())
    assert candidate["revision"] == "2b639fafde8049342b796d389fd52a68b3f0bb22"
    assert candidate["tree"] == "13c19bc59e7451af88adbbf41e32613264735bd2"
    assert candidate["snapshot"] == "0739c7e7ba92ab87e4c6d74f9044574826856cd4af6dec6ecbdaa9c10ce1c62d"
    assert candidate["source_count"] == 1277 and candidate["native"] is False
    for name in ("task", "profiles", "baseline_sha256_lf", "counterexamples"):
        assert candidate[name] == latest[name]
    modules = candidate["modules"]
    assert modules.keys() == new.keys() | {
        "src/ls_prepost_mcp/" + name + ".py"
        for name in ("domain/model/references", "domain/results/physical", "field_publication")
    }
    assert {k for k in new if new[k] != modules[k]} == {
        "src/ls_prepost_mcp/" + name + ".py"
        for name in ("tensor_field", "server", "model_target_tools", "field_metrics_tools", "history_tools",
                     "domain/results/lasso_backend", "domain/model/geometry", "domain/model/operations",
                     "domain/model/quality")
    }
    current_path = FOLDER / "context-58.json"
    assert digest(current_path) == "27422a758964c85941479cec0aa643443eca25d197e981b2c0389fb67fc58bae"
    current = json.loads(current_path.read_bytes())
    assert current["revision"] == "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd"
    assert current["tree"] == "44c2ceabddab922de1da85e5093cf109f612443e"
    assert current["snapshot"] == "c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e"
    assert current["source_count"] == 1282 and current["native"] is False
    for name in ("task", "profiles", "baseline_sha256_lf", "counterexamples"):
        assert current[name] == candidate[name]
    final = current["modules"]
    assert final.keys() == modules.keys()
    assert {k for k in modules if final[k] != modules[k]} == {
        "src/ls_prepost_mcp/model_target_tools.py", "src/ls_prepost_mcp/domain/model/quality.py"
    }
    recent_path = FOLDER / "context-62.json"
    assert digest(recent_path) == "b7470d8356e7012c23473b257206a512afeb79d45b2bf74d61ad08c3fd677387"
    contact = json.loads(recent_path.read_bytes())
    assert contact["revision"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
    assert contact["tree"] == "84fa9528b71db30271b98daa337c49fe61ac10dc"
    assert contact["snapshot"] == "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7"
    assert contact["source_count"] == 1295 and contact["native"] is False
    for name in ("task", "profiles", "baseline_sha256_lf", "counterexamples"):
        assert contact[name] == current[name]
    live = contact["modules"]
    assert live.keys() == final.keys()
    assert {k for k in final if final[k] != live[k]} == {
        "src/ls_prepost_mcp/" + name + ".py"
        for name in ("domain/model/geometry", "domain/model/operations", "model_target_tools", "server")
    }
    path = FOLDER / "context-68.json"
    assert digest(path) == "75a1726df895a7c9c1cb2759445ff8f7b3a3e0fb7432557ff4afe639ae9e4068"
    new = json.loads(path.read_bytes())
    assert new["revision"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert new["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert new["snapshot"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    assert new["source_count"] == 1333 and new["native"] is False
    assert new.keys() == contact.keys()
    assert {k for k in new if new[k] != contact[k]} == {"revision", "tree", "snapshot", "modules", "cases", "source_count"}
    checked = new["modules"]
    assert checked.keys() == live.keys() and len(checked) == 29
    assert {k for k in live if live[k] != checked[k]} == {
        "src/ls_prepost_mcp/" + name + ".py" for name in (
            "domain/model/deck", "domain/model/operations", "domain/model/quality", "domain/model/references",
            "domain/results/export", "domain/results/lasso_backend", "field_metrics_tools", "field_publication",
            "post_tools", "service", "tensor_field",
        )
    }
    path = FOLDER / "context-69r.json"
    assert digest(path) == "5c5850ca5b52b16fb5fad04bbe87299f23482f1c5a9c217fa4db04bd0aafac1b"
    refreshed = json.loads(path.read_bytes())
    assert refreshed["revision"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert refreshed["tree"] == "a65b482710788d1c2250d84d62d5384235b52ff0"
    assert refreshed["snapshot"] == "bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496"
    assert refreshed["source_count"] == 1349 and refreshed["native"] is False
    assert refreshed.keys() == new.keys()
    assert {k for k in new if refreshed[k] != new[k]} == {
        "revision", "tree", "snapshot", "modules", "cases", "source_count",
    }
    modules = refreshed["modules"]
    assert modules.keys() == checked.keys()
    assert {k for k in modules if modules[k] != checked[k]} == {
        "src/ls_prepost_mcp/domain/model/" + name + ".py" for name in ("geometry", "operations", "references")
    }
    path = FOLDER / "context-74.json"
    assert digest(path) == "268aaaae2069b260a76e37054df55f0bac5a565cc81f69016fd6ac7807b179af"
    saved = json.loads(path.read_bytes())
    assert saved["revision"] == "5e3412a86e86a682b83b30334c798104d2e32ad5"
    assert saved["tree"] == "75dc6a763e2188c69f6e2e7442d1053b79d3720c"
    assert saved["snapshot"] == "d052d1b8054efedda0d7fae17d925ae77aa2d01fc28a3ccb81575c962405ae82"
    assert saved["source_count"] == 1367 and saved["native"] is False
    assert saved.keys() == refreshed.keys()
    assert {k for k in refreshed if saved[k] != refreshed[k]} == {
        "revision", "tree", "snapshot", "modules", "cases", "source_count",
    }
    assert saved["modules"].keys() == modules.keys()
    assert {k for k in modules if modules[k] != saved["modules"][k]} == {"src/ls_prepost_mcp/model_target_tools.py"}
    for filename, sha in saved["modules"].items():
        if filename == HISTORY:
            check_history_source(filename, sha)
        else:
            check_after_d75(filename, sha)
    path = FOLDER / "context-79.json"
    assert digest(path) == "f919d0cbcb7b9da395f3db866abf35a0e8848b3a821b603f358e3d5394495624"
    endpoints = json.loads(path.read_bytes())
    assert endpoints["revision"] == "ecfc14c6f4c1d07c3f37e2a2da76cbe507d22858"
    assert endpoints["tree"] == "92be993ce0bc340f26b38b9f4c44f9d261f8fe74"
    assert endpoints["snapshot"] == "7b8ed58792a1c93395e10d96bca548143c7dab713da67a0e654182cceb66b039"
    assert endpoints["source_count"] == 1401 and endpoints["native"] is False
    assert endpoints.keys() == saved.keys()
    assert {k for k in saved if saved[k] != endpoints[k]} == {
        "revision", "tree", "snapshot", "modules", "cases", "source_count",
    }
    endpoint_modules = endpoints["modules"]
    assert endpoint_modules.keys() == saved["modules"].keys() | {"src/ls_prepost_mcp/domain/model/endpoint_ownership.py"}
    assert {n for n, token in saved["modules"].items() if endpoint_modules[n] != token} == {
        "src/ls_prepost_mcp/entity_query.py", "src/ls_prepost_mcp/domain/model/quality.py",
        "src/ls_prepost_mcp/domain/model/selectors.py",
    }
    for filename, sha in endpoint_modules.items():
        if filename == HISTORY:
            check_history_source(filename, sha)
        elif filename.endswith("/model/operations.py"):
            check_after_d75(filename, sha)
        elif filename == SERVICE_NAME:
            check_nonexport_service(ROOT / filename, sha)
        else:
            assert hashlib.sha256(before_mixed_picks(ROOT / filename)).hexdigest() == sha, filename
    ids = set()
    for before, after in zip(RECORD["cases"], active["cases"], strict=True):
        assert before.keys() == after.keys()
        for name in before.keys() - {"jobs"}:
            assert before[name] == after[name]
        for profile in ("full", "compact"):
            left, right = before["jobs"][profile], after["jobs"][profile]
            assert left.keys() == right.keys()
            for role in left:
                for key in ("warnings", "status", "csv"):
                    assert left[role][key] == right[role][key]
                for job in (left[role], right[role]):
                    assert job["job_id"] not in ids and re.fullmatch("[0-9a-f]{32}", job["job_id"])
                    assert re.fullmatch("[0-9a-f]{64}", job["manifest_sha256"])
                    ids.add(job["job_id"])
    assert len(ids) == 92
    _compare_replay(active, recent, ids)
    assert len(ids) == 138
    _compare_replay(recent, latest, ids)
    assert len(ids) == 184
    _compare_replay(latest, candidate, ids)
    assert len(ids) == 230
    _compare_replay(candidate, current, ids)
    assert len(ids) == 276
    _compare_replay(current, contact, ids)
    assert len(ids) == 322
    proof = FOLDER / "context-68-csv.json"
    assert digest(proof) == "cef4d2f88c60ba09499a0e5390f441b2ba5bf20e090e7734489bcecbc389f253"
    fields = json.loads(proof.read_bytes())
    assert sorted(x["count"] for x in fields.values()) == [46, 784, 3800]
    assert len(fields) == len({v["current"] for v in fields.values()}) == 3
    for row in fields.values():
        for name in ("metadata_sha256", "data_sha256", "current"):
            assert re.fullmatch("[0-9a-f]{64}", row[name])
    _compare_replay(contact, new, ids, fields=fields)
    assert len(ids) == 368
    _compare_replay(new, refreshed, ids)
    assert len(ids) == 414
    _compare_replay(refreshed, saved, ids)
    assert len(ids) == 460
    _compare_replay(saved, endpoints, ids)
    assert len(ids) == 506
    path = FOLDER / "context-81.json"
    assert digest(path) == "f7972247f214891f93f622d548da2766366503ab39b6c1ed5d4271c6e1633d19"
    replay = json.loads(path.read_bytes())
    assert replay["revision"] == "76d4aff0815fcca9292c0b0eeda88cc1c5389560"
    assert replay["tree"] == "51ad174a6f1248a015d1743a34d9b63bbb04b678"
    assert replay["snapshot"] == "61597f3e923a58ab6efbd2334ed4ba0672b389fb6824a7b3b53e0bdc37405ef4"
    assert replay["source_count"] == 1416 and replay["native"] is False
    assert replay.keys() == endpoints.keys()
    assert {k for k in replay if replay[k] != endpoints[k]} == {
        "revision", "tree", "snapshot", "modules", "cases", "source_count",
    }
    assert replay["modules"].keys() == endpoint_modules.keys()
    assert {k for k, v in replay["modules"].items() if endpoint_modules[k] != v} == {
        HISTORY, "src/ls_prepost_mcp/domain/model/operations.py",
    }
    for filename, sha in replay["modules"].items():
        if filename == DISPATCH:
            assert hashlib.sha256(before_shell_segments(filename)).hexdigest() == sha
        elif filename == SERVICE_NAME:
            check_nonexport_service(ROOT / filename, sha)
        else:
            assert hashlib.sha256(before_mixed_picks(ROOT / filename)).hexdigest() == sha, filename
    _compare_replay(endpoints, replay, ids)
    assert len(ids) == 552
    assert [(e["pid"], e["unrelated_card"]) for e in RECORD["counterexamples"]] == [
        (120, "*ELEMENT_BEAM"), (1, "*ELEMENT_MASS_PART")]
    for row in RECORD["counterexamples"]:
        assert row["error"] == f"Missing or duplicate pid {row['pid']}"
        assert row["previous_revision"] == "4c0127043e33faf7cd5dab0c10f45aeb9de580e9"


def test_all_jobs_are_independent_and_paired_values_match_archived_stress():
    jobs = set()
    previous = json.loads((FOLDER / "evidence.json").read_bytes())
    for case, prior in zip(RECORD["cases"], previous["cases"], strict=True):
        for key in ("source", "family", "element_id", "part_id"):
            assert case[key] == prior[key]
        assert case["stored_point"] == prior["sampling"]["index"]
        assert case["active_rows"] == prior["active_count"]
        assert case["scalar"]["operation"] == "query_entities"
        for val in (case["scalar"]["value"], case["from_principal_stress"]):
            assert math.isclose(val, prior["von_mises"], rel_tol=1e-12)
        expected = {"keyword", "d3plot", "field", "keyword_node", "keyword_part", "d3plot_node", "d3plot_part"}
        if case["stored_point"]:
            expected.add("history")
            assert case["history"]["value"] == case["scalar"]["value"]
        a, b = case["jobs"]["full"], case["jobs"]["compact"]
        assert a.keys() == b.keys() == expected
        for name in expected:
            for k in ("csv", "warnings", "status"):
                assert a[name][k] == b[name][k]
            for row in (a[name], b[name]):
                assert re.fullmatch("[0-9a-f]{32}", row["job_id"])
                assert re.fullmatch("[0-9a-f]{64}", row["manifest_sha256"])
                assert row["job_id"] not in jobs
                jobs.add(row["job_id"])
                if name.startswith("d3plot"):
                    assert row["status"] == "partial" and row["warnings"]
                if name in {"history", "field"}:
                    assert row["status"] == "succeeded" and len(row["csv"]) == 1
    assert len(jobs) == 46
    assert sum(c["active_rows"] * 12 for c in RECORD["cases"]) == 55560


def test_corner_nodes_retain_multiple_part_and_material_links():
    cases = RECORD["cases"]
    assert len(cases) == 3
    for c, count, energy in zip(cases, (1326, 57, 3939),
                                (3.8276619911193848, 6.568280220031738, 138.80674743652344), strict=True):
        ctx = c["context"]
        part, nodes = ctx["part"], ctx["corner_nodes"]
        assert part["part_id"] == c["part_id"] and part["node_count"] == count and part["internal_energy"] == energy
        assert len(nodes) == len({n["node_id"] for n in nodes}) == (8 if c["family"] == "solid" else 4)
        for n in nodes:
            assert part["part_id"] in n["part_ids"] and part["material_id"] in n["declared_material_ids"]
            assert [x-y for x, y in zip(n["current"], n["reference"], strict=True)] == n["displacement"]
            assert math.isclose(math.dist(n["current"], n["reference"]), n["displacement_magnitude"], rel_tol=1e-14)
    shared = cases[1]["context"]["corner_nodes"][0]
    assert shared["node_id"] == 1200000 and shared["part_ids"] == [100, 101, 120]
    assert shared["declared_material_ids"] == [100, 110, 310]


def _compare_replay(previous, current, ids, *, fields=None):
    used = []
    for baseline, fresh in zip(previous["cases"], current["cases"], strict=True):
        assert fresh == dict(baseline, jobs=fresh["jobs"])
        assert fresh["jobs"].keys() == baseline["jobs"].keys() == {"full", "compact"}
        for profile, rows in fresh["jobs"].items():
            assert rows.keys() == baseline["jobs"][profile].keys()
            for role, entry in rows.items():
                old = baseline["jobs"][profile][role]
                if fields is not None and role == "field":
                    prior, = old["csv"]
                    # Only header order changed. The old and new raw digests are retained.
                    assert fields[prior]["current"] != prior
                    used.append(prior)
                    old = dict(old, csv=[fields[prior]["current"]])
                assert entry == dict(old, job_id=entry["job_id"], manifest_sha256=entry["manifest_sha256"])
                assert re.fullmatch("[0-9a-f]{32}", entry["job_id"]) and entry["job_id"] not in ids
                assert re.fullmatch("[0-9a-f]{64}", entry["manifest_sha256"])
                assert entry["manifest_sha256"] != old["manifest_sha256"]
                ids.add(entry["job_id"])
    if fields is not None:
        assert sorted(used) == sorted(list(fields) * 2)
