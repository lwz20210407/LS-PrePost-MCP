"""Real full/compact G03 selectors supplied directly to Q03 and Q05."""

import hashlib
import json
import re
from itertools import product
from pathlib import Path

from tests.part_endpoint_evidence import check_endpoint_source
from tests.save_schema_evidence import assert_save_schema_extension

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
BASE = EV / "g03-feature-predicate/direct.json"
PATH = EV / "g03-direct-results/observations.json"
DATA = json.loads(PATH.read_bytes())
SCENARIOS = {
    "bolt": (102, "sxx", 2, 24, 102),
    "tight": (102, "sxx", 2, 1, 102),
    "empty": (102, "sxx", 2, 0, 102),
    "tri": (102, "syy", 1, 42, 102),
    "air": (1, "sxy", 3, 9, 1),
    "hat": (3, "szz", 10, 1, 3),
}


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_selector_handoff_binds_readers_and_real_stdio_methods():
    assert digest(PATH) == "d111f98bbf1cd4ba925fb165aca628d20cad4cbe1172f630e61ffd420c7b8859"
    assert DATA["schema"] == 1 and DATA["task"] == "G03.4"
    assert DATA["head"] == "455b0de94d1d8b710aef1577393015beb697bf86"
    assert DATA["tree"] == "d019fd7fe8262453c89342056f47cd15ad5cab8b"
    assert DATA["snapshot"] == "c9a6b6f4de43fd7fbea1c81c4049471a59d369533c34d4936c09a2b40ef5d277"
    assert DATA["source_file_count"] == 1187 and DATA["diff"] == hashlib.sha256(b"").hexdigest()
    assert DATA["source_before_after_equal"] and DATA["input_preserved"]
    assert DATA["dirty"] is DATA["native_executed"] is DATA["solver_executed"] is False
    assert DATA["baseline_sha256_lf"] == digest(BASE)
    assert DATA["previous_sha256_lf"] == "68323d4e6c5526a3e1af41f800baf400f1d4031be1a60b27603c3f2fff8f483a"
    assert len(DATA["sources_lf"]) == 19
    assert {f"src/ls_prepost_mcp/{n}.py" for n in (
        "field_metrics_tools", "tensor_field", "post_tools", "history_tools", "result_selector", "result_entities"
    )} <= DATA["sources_lf"].keys()
    active = PATH.with_name("observations-45.json")
    assert digest(active) == "a6f46fefe28862acb0b65c901376aa4f5dcd45e0293bb9a6abef626152df3c86"
    measured = json.loads(active.read_bytes())
    assert measured["head"] == "565bf203fb9d52a31c2a74469a995b75749d2b52" and measured["tree"] == "1b8766b823bb8d0c540e29963d7f20186c2da3e8"
    assert measured["snapshot"] == "1c7846ba41f1a3025375a80cb9d035d254c9bf37e3156708bb9abc7cdcbbeaf4" and measured["source_file_count"] == 1226
    changed = {"head", "tree", "snapshot", "source_file_count", "sources_lf", "rows", "probe_sha256_lf"}
    assert measured.keys() == DATA.keys()
    assert all(measured[name] == DATA[name] for name in DATA.keys() - changed)
    before, after = DATA["sources_lf"], measured["sources_lf"]
    assert before.keys() == after.keys()
    assert {name for name in before if before[name] != after[name]} == {
        "src/ls_prepost_mcp/entity_query.py", "src/ls_prepost_mcp/model_target_tools.py",
    }
    latest_path = PATH.with_name("observations-49b.json")
    assert digest(latest_path) == "03d499f08a558ba4570d8232903ff0fe7a1511f4c4306bcba1aaf6c597beadf8"
    latest = json.loads(latest_path.read_bytes())
    assert latest["head"] == "e2d2d955d80acf9cccbd96d9871aa30ef209c9cc"
    assert latest["tree"] == "576dbf519536ddabd1978c8104509c5c2a1095e9"
    assert latest["snapshot"] == "161e6cceee604cae07299cf59851a2c5bffb7addd3d077eb8d6e87eafa89b5a8"
    assert latest["source_file_count"] == 1240
    assert latest.keys() == measured.keys()
    assert all(latest[k] == measured[k] for k in measured.keys() - changed)
    assert latest["probe_sha256_lf"] == measured["probe_sha256_lf"]
    live = latest["sources_lf"]
    assert live.keys() == after.keys()
    assert {name for name in after if after[name] != live[name]} == {
        "src/ls_prepost_mcp/domain/model/selectors.py",
    }
    latest_file = PATH.with_name("observations-58.json")
    assert digest(latest_file) == "969a80e3ae2ea9996e6711f37ef4a94e0ce6c9808f5ee427bbc0efb4dc16bc41"
    observed = json.loads(latest_file.read_bytes())
    assert observed["head"] == "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd"
    assert observed["tree"] == "44c2ceabddab922de1da85e5093cf109f612443e"
    assert observed["snapshot"] == "c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e"
    assert observed["source_file_count"] == 1282
    assert observed.keys() == latest.keys()
    assert all(observed[k] == latest[k] for k in latest.keys() - changed)
    assert observed["probe_sha256_lf"] == latest["probe_sha256_lf"]
    checked = observed["sources_lf"]
    assert set(checked) == set(live) | {f"src/ls_prepost_mcp/{k}.py" for k in (
        "domain/results/physical", "field_publication", "result_validity", "server", "compact_server",
    )}
    assert {k for k in live if live[k] != checked[k]} == {f"src/ls_prepost_mcp/{k}.py" for k in (
        "domain/results/lasso_backend", "domain/model/geometry", "history_tools",
        "field_metrics_tools", "tensor_field", "model_target_tools",
    )}
    active = PATH.with_name("observations-62.json")
    assert digest(active) == "37a6a216be111357dfddba74763cc1ff6a9c4fccc01635f1c43e9275bd6d426c"
    current = json.loads(active.read_bytes())
    assert current["head"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
    assert current["tree"] == "84fa9528b71db30271b98daa337c49fe61ac10dc"
    assert current["snapshot"] == "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7"
    assert current["source_file_count"] == 1295
    assert current.keys() == observed.keys()
    assert {k for k in current if current[k] != observed[k]} == {
        "head", "tree", "snapshot", "sources_lf", "source_file_count", "rows",
    }
    sources = current["sources_lf"]
    assert sources.keys() == checked.keys()
    assert {name for name in sources if sources[name] != checked[name]} == {
        "src/ls_prepost_mcp/" + x + ".py" for x in ("domain/model/geometry", "model_target_tools", "server")
    }
    history, jobs = _compare_handoffs(observed, current)
    for filename in ("observations.json", "observations-45.json", "observations-49b.json"):
        other = json.loads(PATH.with_name(filename).read_bytes())
        history.update(e["job"] for row in other["rows"] for e in row["entries"].values() if e["job"])
    assert len(history) == 184 and history.isdisjoint(jobs)
    full_precision = PATH.with_name("observations-68.json")
    assert digest(full_precision) == "0dd536d7bbe853567d84283b8d8ca5c33f26837384ac45537b3e504b4af16308"
    last = json.loads(full_precision.read_bytes())
    assert last["head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert last["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert last["snapshot"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    assert last["source_file_count"] == 1333
    assert last.keys() == current.keys()
    assert {k for k in last if last[k] != current[k]} == {
        "head", "tree", "snapshot", "sources_lf", "source_file_count", "rows", "probe_sha256_lf",
    }
    assert re.fullmatch("[a-f0-9]{64}", last["probe_sha256_lf"])
    actual = last["sources_lf"]
    assert actual.keys() == sources.keys()
    assert {name for name in actual if actual[name] != sources[name]} == {
        "tests/test_result_selector_handoff.py", "src/ls_prepost_mcp/domain/results/export.py",
        "src/ls_prepost_mcp/domain/results/lasso_backend.py", "src/ls_prepost_mcp/field_metrics_tools.py",
        "src/ls_prepost_mcp/post_tools.py", "src/ls_prepost_mcp/tensor_field.py", "src/ls_prepost_mcp/result_selector.py",
        "src/ls_prepost_mcp/field_publication.py",
    }
    _verify_precision(current, last, history | jobs)
    path = PATH.with_name("observations-69r.json")
    assert digest(path) == "2b28117999e4a83fc45a060876fc85802185e6d73dece7e823548c3d7440849e"
    latest = json.loads(path.read_bytes())
    assert latest["head"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert latest["tree"] == "a65b482710788d1c2250d84d62d5384235b52ff0"
    assert latest["snapshot"] == "bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496"
    assert latest["source_file_count"] == 1349
    assert latest.keys() == last.keys()
    assert {k for k in latest if latest[k] != last[k]} == {
        "head", "tree", "snapshot", "source_file_count", "sources_lf", "rows",
    }
    modules = latest["sources_lf"]
    assert modules.keys() == actual.keys()
    assert {name for name in modules if modules[name] != actual[name]} == {
        "src/ls_prepost_mcp/domain/model/geometry.py", "src/ls_prepost_mcp/compact_server.py",
    }
    preceding, renewed = _compare_handoffs(last, latest)
    assert len(history | jobs | preceding | renewed) == 322
    path = PATH.with_name("observations-72.json")
    assert digest(path) == "c89ba051fe7ea64b0d0c0bce34d549cbb381fb6eb5596549ea95af2e4c6d51d5"
    observed = json.loads(path.read_bytes())
    assert observed["head"] == "2d5d432e0bab94fb94d7b771a25aef5d08738874"
    assert observed["tree"] == "256242729c50f184b4c1bdc64b631ebfb2a61b85"
    assert observed["snapshot"] == "d80d00a2951fc179ad88442faa4878a2594b1b4d1c5c97dd47a239badc6c11d5"
    assert observed["source_file_count"] == 1353
    assert observed.keys() == latest.keys()
    assert {k for k in observed if observed[k] != latest[k]} == {
        "head", "tree", "snapshot", "source_file_count", "sources_lf", "rows",
    }
    sources = observed["sources_lf"]
    assert sources.keys() == modules.keys()
    assert {name for name in sources if sources[name] != modules[name]} == {
        "src/ls_prepost_mcp/model_target_tools.py",
    }
    for name, token in sources.items():
        if name == "src/ls_prepost_mcp/model_target_tools.py":
            assert_save_schema_extension(ROOT / name, token)
        else:
            check_endpoint_source(name, token)
    same, fresh = _compare_handoffs(latest, observed)
    assert same == renewed and len(history | jobs | preceding | renewed | fresh) == 368


def _verify_precision(before, last, history):
    """The two export formats were regenerated. Query IDs and all history files must still match."""
    previous = {(r["profile"], r["tag"]): r for r in before["rows"]}
    jobs = set()
    changed = 0
    assert len(previous) == len(last["rows"]) == 12 and len(history) == 230
    for row in last["rows"]:
        prior = previous.pop((row["profile"], row["tag"]))
        assert row == dict(prior, entries=row["entries"])
        assert row["entries"].keys() == prior["entries"].keys()
        for name, entry in row["entries"].items():
            old = prior["entries"][name]
            if old["job"] is None:
                assert row["tag"] == "empty" and name == "history" and entry == old
                continue
            assert re.fullmatch("[0-9a-f]{32}", entry["job"]) and entry["job"] not in history | jobs
            jobs.add(entry["job"])
            replacement = {k: entry[k] for k in ("job", "receipt", "reply")}
            for k in ("receipt", "reply"):
                assert re.fullmatch("[0-9a-f]{64}", entry[k]) and entry[k] != old[k]
            if row["count"] and name in ("scalar", "tensor"):
                files = replacement["files"] = entry["files"]
                assert len(files) == len(old["files"]) == 2
                for new, earlier in zip(files, old["files"], strict=True):
                    assert re.fullmatch("[0-9a-f]{64}", new) and new != earlier
                if name == "scalar":
                    assert old["scalar_csv_changed_rows"] == row["count"] and old["scalar_csv_max_abs_delta"] > 0
                    changed += row["count"]
                    replacement.update(scalar_csv_changed_rows=0, scalar_csv_max_abs_delta=0.0)
            assert entry == dict(old, **replacement)
    assert not previous and changed == 154 and len(jobs) == 46


def test_both_profiles_apply_the_same_geometric_selector_before_exports():
    rows = {(r["tag"], r["profile"]): r for r in DATA["rows"]}
    reference = {(r["scenario"], r["profile"]): r for r in json.loads(BASE.read_bytes())["rows"]
                 if r["frame"] == "deformed"}
    assert len(rows) == len(DATA["rows"]) == len(reference) == 12
    assert rows.keys() == reference.keys() == set(product(SCENARIOS, ["full", "compact"]))
    jobs, prior = set(), {r["source_job"] for r in rows.values()}
    outputs = scalars = history = calls = 0
    for key, row in rows.items():
        tag, _ = key
        before, full = reference[key], rows[tag, "full"]
        state, quantity, point, count, frames = SCENARIOS[tag]
        assert row["count"] == count == before["count"]
        assert row["state"] == state == before["state"] and row["frames"] == frames
        assert row["samples"] == frames * count
        assert row["quantity"] == quantity and row["stored_point"] == point
        assert row["selector"] == dict(entity_type="shell", configuration="deformed", validity="all", state=state,
                                       predicate=before["predicate"])
        assert '"kind": "ids"' not in json.dumps(row["selector"])
        assert row["ids_sha256"] == before["ids_sha256"] and row["inputs_sha256"] == before["inputs_sha256"]
        for field in ("scalar_sha256", "tensor_sha256", "history_sha256"):
            assert re.fullmatch(r"[0-9a-f]{64}", row[field]) and row[field] == full[field]
        assert set(row["entries"]) == {"query", "scalar", "tensor", "history"}
        for name, receipt in row["entries"].items():
            calls += 1
            assert re.fullmatch("[a-f0-9]{64}", receipt["reply"])
            if not count and name == "history":
                assert receipt["status"] == "rejected" and receipt["empty"] and receipt["job"] is None
                continue
            uid = receipt["job"]
            assert re.fullmatch("[a-f0-9]{32}", uid) and uid not in prior | jobs
            jobs.add(uid)
            assert re.fullmatch("[a-f0-9]{64}", receipt["receipt"])
            assert receipt["status"] == ("partial" if name == "query" else "succeeded" if count else "failed")
            files = receipt.get("files", [])
            assert files == full["entries"][name].get("files", [])
            assert len(files) == (0 if name == "query" or not count else count if name == "history" else 2)
            assert all(re.fullmatch("[a-f0-9]{64}", token) for token in files)
            outputs += len(files)
        if count:
            scalar = row["entries"]["scalar"]
            assert scalar["scalar_csv_changed_rows"] == count
            assert scalar["scalar_csv_max_abs_delta"] == full["entries"]["scalar"]["scalar_csv_max_abs_delta"]
        scalars += count
        history += row["samples"]
    assert calls == DATA["calls"] == 48 and outputs == DATA["outputs"] == 194
    assert len(jobs) == DATA["jobs"] == 46 and len(prior) == 12 and DATA["old_direct_jobs"] == 180
    assert scalars == 154 and scalars * 6 == 924 and history == 13_692


def test_scalar_csv_bitwise_counterexample_is_preserved_with_both_artifacts():
    bad = DATA["failed_comparison"]
    assert bad["quantity"] == "sxx" and (bad["shell"], bad["state"], bad["point"]) == (200000, 102, 2)
    assert bad["full_precision"] == 0.30373892188072205
    assert bad["scalar_csv"] == float(format(bad["full_precision"], ".9g")) != bad["full_precision"]
    assert bad["job"] not in {e["job"] for r in DATA["rows"] for e in r["entries"].values()}
    for row in DATA["rows"]:
        if row["tag"] == "tight":
            assert row["entries"]["scalar"]["files"] == [bad["scalar_csv_sha256"], bad["npz_sha256"]]


def test_current_handoff_keeps_the_same_selectors_fields_histories_and_failures():
    current = json.loads(PATH.with_name("observations-45.json").read_bytes())
    _compare_handoffs(DATA, current)


def test_pid_selector_change_preserves_the_two_profile_results_and_no_job_rejections():
    recent = json.loads(PATH.with_name("observations-45.json").read_bytes())
    current = json.loads(PATH.with_name("observations-49b.json").read_bytes())
    archived, jobs = _compare_handoffs(recent, current)
    first = {x["job"] for row in DATA["rows"] for x in row["entries"].values() if x["job"]}
    assert len(first) == 46 and first.isdisjoint(jobs | archived)


def _compare_handoffs(previous, current):
    old = {(x["profile"], x["tag"]): x for x in previous["rows"]}
    new = {(x["profile"], x["tag"]): x for x in current["rows"]}
    assert old.keys() == new.keys() and len(new) == len(current["rows"]) == 12
    archived, jobs = set(), set()
    for key, actual in new.items():
        before = old[key]
        assert actual == dict(before, entries=actual["entries"])
        assert actual["entries"].keys() == before["entries"].keys()
        for name, entry in actual["entries"].items():
            prior = before["entries"][name]
            if prior["job"] is None:
                assert actual["tag"] == "empty" and name == "history" and entry == prior
                continue
            assert entry == dict(prior, job=entry["job"], reply=entry["reply"], receipt=entry["receipt"])
            assert re.fullmatch("[0-9a-f]{32}", entry["job"]) and entry["job"] not in jobs
            for label in ("reply", "receipt"):
                assert re.fullmatch("[0-9a-f]{64}", entry[label]) and entry[label] != prior[label]
            jobs.add(entry["job"])
            archived.add(prior["job"])
    assert len(jobs) == len(archived) == 46 and jobs.isdisjoint(archived)
    return archived, jobs


def test_changed_readers_keep_all_forty_eight_requests_and_earlier_empty_selections():
    earlier = json.loads(PATH.with_name("observations-49b.json").read_bytes())
    observed = json.loads(PATH.with_name("observations-58.json").read_bytes())
    prior, fresh = _compare_handoffs(earlier, observed)
    for name in ("observations.json", "observations-45.json"):
        other = json.loads(PATH.with_name(name).read_bytes())
        ids = {x["job"] for row in other["rows"] for x in row["entries"].values() if x["job"]}
        assert len(ids) == 46 and not ids & (prior | fresh)
        prior.update(ids)
    assert len(prior | fresh) == 184
