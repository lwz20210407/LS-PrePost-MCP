"""Check the fixed external-index probes, keeping top-three failures distinct from diagnostics."""

import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
HERE = EVIDENCE / "a10-external-coverage"


def sha(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def capture():
    path = HERE / "evidence.json"
    assert sha(path) == "6e31d1d79e3052b6b075fdb8edd8f530a0df387f99e64c8c842d83a079c79305"
    return read(path)


def batch(name):
    summary = capture()["reports"][name]
    plan = HERE / f"{name}-requests.json"
    assert sha(plan) == summary["request_plan_sha256"]
    rows = read(HERE / f"{name}-results.json")
    canonical = json.dumps(rows, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    assert hashlib.sha256(canonical.encode()).hexdigest() == summary["profile_summary_sha256"]
    assert len(read(plan)) == len(rows) == summary["calls"]
    assert sum(r.get("count", 0) for r in rows) == summary["rows_checked"]
    assert sum(summary["by_category"].values()) == summary["rows_checked"]
    return list(zip(read(plan), rows, strict=True))


def test_external_index_binds_sources_without_redistributing_private_material():
    data = capture()
    assert sha(HERE / "report.md") == "4c8ff890f08c1acae61500738e4bb523671988c9421ba37dcfa91e35029e0764"
    assert data["task"] == "A10.1" and data["status"] == "partial" and data["verification"] == "L1"
    assert all(data[k] is False for k in ("accepted", "native", "solver", "ranking_changed", "independent_evaluation"))
    origin = EVIDENCE / "i05-official-references/evidence.json"
    public = EVIDENCE / "a10-boundary-sets/evidence.json"
    assert sha(origin) == data["origin_lf"] and sha(public) == data["public_lf"]
    sources = read(origin)["external_sources"]
    assert len(sources) == len(data["docs"]) == 8
    assert {s["id"]: s["source_sha256"] for s in sources} == {
        key: obj["source_sha256"] for key, obj in data["docs"].items()
    }
    archive = read(public)
    assert data["head"] == archive["actual_git_revision"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert len(archive["product_source_identity"]) == data["products"] == 33
    check_source_versions(data, archive)
    for path, checksum in data["source_lf"].items():
        assert sha(ROOT / path) == checksum, path
    public_counts = {f"{k}:public": v for k, v in archive["index"]["categories"].items()}
    assert data["groups"] == {**public_counts, "api:private": 193, "command:private": 16, "user_guide:private": 10}
    assert sum(data["groups"].values()) == 68604
    assert set(p.name for p in HERE.iterdir()) == {
        "report.md", "evidence.json", "queries.json", "calls01-requests.json", "calls01-results.json",
        "calls02-requests.json", "calls02-results.json",
    }
    for path in HERE.glob("*.json"):
        assert not re.search(rb'(?i)pythonwoking|appdata|[a-z]:[/\\]|local://|"snippet"|"text"', path.read_bytes())


def test_six_source_categories_are_retrievable_and_each_target_has_a_locator():
    data, first = capture(), batch("calls01")
    assert sha(HERE / "queries.json") == data["plan_sha256"]
    questions = read(HERE / "queries.json")
    assert len(questions) == len(data["probes"]) == 20
    hits = Counter()
    for question, row in zip(questions, data["probes"], strict=True):
        label, category, query, source, detail = question
        request, response = first[row["position"]]
        args = request["arguments"]
        assert request["type"] == "target" and request["expected"] == [category, source, detail]
        assert request["label"] == row["label"] == label == response["label"]
        assert request["operation"] == row["operation"]
        assert args.get("query", args.get("keyword", args.get("command"))) == query
        assert args.get("include_private", False) == (source in data["docs"])
        assert args["limit"] == row["limit"] == 3
        assert response["rank"] == row["rank"] and response["count"] == row["rows"]
        loc = row["location"]
        if row["rank"] is None:
            assert label == "python-data" and loc is None
            continue
        assert 1 <= row["rank"] <= row["rows"] <= 3
        hits[category] += 1
        assert loc["source"] == source and loc["category"] == category and loc["version"]
        assert loc["evidence"] in {"documented", "source_example", "native_verified"}
        assert all(re.fullmatch("[0-9a-f]{64}", loc[k]) for k in ("content_sha256", "snippet_sha256"))
        assert 0 < loc["snippet_chars"] <= 600 and loc["offset"] >= 0
        if category == "keyword":
            assert loc["field"] == dict(entity_key=query, field=detail.lower(), card=0, offset=10, width=10)
        elif source == "native-command-builders":
            assert loc["builder"] == "src/ls_prepost_mcp/native/commands.py" and loc["lines"] == [57, 62]
        else:
            begin, end = loc["lines"]
            a, b = loc["snippet_lines"]
            assert 1 <= begin <= a <= b <= end
            if source in data["docs"]:
                assert end <= data["docs"][source]["lines"] and loc["evidence"] == "documented"
                if category == "api":
                    assert loc["page"] == detail
            else:
                lines = (ROOT / source).read_text(encoding="utf8").splitlines()
                segment = "\n".join(lines[begin - 1:end]).strip()
                assert hashlib.sha256(segment.encode()).hexdigest() == loc["content_sha256"]
                piece = segment[loc["offset"]:][:loc["snippet_chars"]]
                assert hashlib.sha256(piece.encode()).hexdigest() == loc["snippet_sha256"]
    assert hits == dict(api=9, user_guide=5, command=2, keyword=1, recipe=1, known_issue=1)


def test_retrieval_boundaries_rejections_and_visibility():
    data, first = capture(), batch("calls01")
    report = data["reports"]["calls01"]
    assert len(first) == 48 and report["rows_checked"] == 67 and report["hidden_checks"] == 17
    assert Counter(q["type"] for q, _ in first) == dict(target=20, default=17, reject=4, empty=3, extra=1, card=3)
    assert {q["label"] for q, _ in first if q["type"] == "reject"} == set(data["controls"]) == {
        "off-category", "too-many", "too-long", "empty-query",
    }
    assert set(report["empty"]) == {"missing", "wrong-field", "wrong-source"}
    assert {q["label"] for q, _ in first if q["type"] == "card"} == {
        "*MAT_ELASTIC_FLUID", "*PART_COMPOSITE", "*CONSTRAINED_JOINT_GEARS",
    }
    for q, r in first:
        assert (q["label"], q["type"]) == (r["label"], r["type"])
        args = q["arguments"]
        if q["type"] == "reject":
            assert r["rejected"] is True and "payload" not in r
            continue
        if not args.get("include_private"):
            assert r["private"] == 0
        if q["type"] == "empty":
            assert q["label"] in report["empty"] and r["count"] == 0
        if q["type"] == "extra":
            assert args["include_private"] is True and r["private"] == 2
        if q["type"] == "card":
            assert q["label"] == args["keyword"] and r["count"] == 3


def test_get_data_missed_page_180_and_remains_outside_the_top_three():
    data = capture()
    original, = [(q, r) for q, r in batch("calls01") if q["label"] == "python-data" and q["type"] == "target"]
    retry, (expanded, result) = batch("calls02")
    assert original == retry and retry[1]["rank"] is None
    assert retry[0]["arguments"] == dict(query="get_data", category="api", include_private=True, limit=3)
    assert expanded == {**retry[0], "arguments": {**retry[0]["arguments"], "limit": 50}}
    row = data["broader"]
    assert result["rank"] == row["rank"] == 7 and result["count"] == row["rows"] == 21
    assert row["location"]["page"] == 180 and row["location"]["snippet_lines"] == [15065, 15072]
    assert len(data["preceding"]) == 6
    for entry in data["preceding"]:
        assert entry["evidence"] == "source_example"
        assert entry["path"].startswith("src/ls_prepost_mcp/")
        begin, end = entry["lines"]
        assert 1 <= begin <= end <= len((ROOT / entry["path"]).read_text(encoding="utf8").splitlines())


CURRENT = EVIDENCE / "a10-external-identifiers"


def current_capture():
    path = CURRENT / "evidence.json"
    assert sha(path) == "b949707ddb4cce27804dfda7dff5961ac90683324dbab5d6a267a19c2a3e6bf1"
    return read(path)


def validation_capture():
    path = EVIDENCE / "a10-external-validation/evidence.json"
    assert sha(path) == "9f1ac33f60944d0eaa406c85c7561c078e5eabcc84af0cd52fb1ce707e323ef9"
    assert not re.search(rb'(?i)pythonwoking|appdata|[a-z]:[\/]|local://|private.json|"snippet"|"text"', path.read_bytes())
    return read(path)


def test_external_validation_replays_both_profiles_and_keeps_prior_rankings():
    old, new = current_capture(), validation_capture()
    assert new["schema"] == 3 and new["previous_lf"] == sha(CURRENT / "evidence.json")
    assert new["changed_target"] is None and new["ranking_changed"] is False
    assert new["snapshot"] == "29726996091591bd0f262cab244e1126d9ae3facea7c022f40c761a635c75734"
    assert new["source_files"] == 1381 and new["files"] == 130
    for key in ("task", "status", "verification", "native", "solver", "accepted", "independent_evaluation",
                "inputs", "products", "origin_lf", "docs", "plan_sha256", "groups", "controls", "source_lf",
                "probes", "broader", "preceding", "same_diagnostic_rows", "files"):
        assert new[key] == old[key], key
    for key in ("importer", "verifier", "index_sha256", "inventory_sha256"):
        assert re.fullmatch("[a-f0-9]{64}", new[key]) and new[key] != old[key]
    compared = new["raw_comparisons"]
    assert len(compared) == len({row["sha256"] for row in compared.values()}) == 4
    for batch_name, count, rows in (("calls01", 48, 67), ("calls02", 2, 24)):
        report = new["reports"][batch_name]
        prior = old["reports"][batch_name]
        assert report["calls"] == count and report["rows_checked"] == rows
        assert report == dict(prior, producer=report["producer"]) and report["producer"] != prior["producer"]
        for profile in ("full", "compact"):
            receipts = compared[batch_name + "-" + profile]
            assert receipts["count"] == count and re.fullmatch("[a-f0-9]{64}", receipts["sha256"])


def selection_capture():
    path = EVIDENCE / "a10-external-selection/evidence.json"
    assert sha(path) == "bfb38dc6b1deb4972e2e7af502331bac0274b28930a6c036e5588074926b92f5"
    assert not re.search(rb'(?i)pythonwoking|appdata|[a-z]:[\/]|local://|private.json|"snippet"|"text"', path.read_bytes())
    return read(path)


def segments_capture():
    path = EVIDENCE / "a10-external-segments/evidence.json"
    assert sha(path) == "58984424d8d69b0916a320a14875c2366dbb8a89724b55bb25a972cca2d4341d"
    assert not re.search(rb'(?i)pythonwoking|appdata|[a-z]:[\\/]|local://|private.json|"snippet"|"text"', path.read_bytes())
    return read(path)


def test_external_selection_replay_keeps_all_response_hashes_on_both_profiles():
    old, new = validation_capture(), selection_capture()
    assert new["previous_lf"] == sha(EVIDENCE / "a10-external-validation/evidence.json")
    assert new["snapshot"] == "3e04c8da4e7e6fe5f10268387ee2007a600004e847fa8d65664a8868dc4dacf1"
    assert new["source_files"] == 1407
    check_selection_replay(old, new)


def test_external_shell_segment_replay_keeps_all_response_hashes_on_both_profiles():
    old, new = selection_capture(), segments_capture()
    assert new["previous_lf"] == sha(EVIDENCE / "a10-external-selection/evidence.json")
    assert new["snapshot"] == "b61f3dfbb2c0321bacc78f42577568bffd13661bd5d1119ccbca2e2c19f3bb2d"
    assert new["source_files"] == 1444
    check_selection_replay(old, new)


def check_selection_replay(old, new):
    assert new["schema"] == 3 and new["files"] == 130
    assert new["changed_target"] is None and new["ranking_changed"] is False
    for key in ("task", "status", "verification", "native", "solver", "accepted", "independent_evaluation",
                "inputs", "products", "origin_lf", "docs", "plan_sha256", "groups", "controls", "source_lf",
                "probes", "broader", "preceding", "same_diagnostic_rows", "files"):
        assert new[key] == old[key], key
    for key in ("importer", "verifier", "index_sha256", "inventory_sha256"):
        assert re.fullmatch("[a-f0-9]{64}", new[key]) and new[key] != old[key]
    compared = new["raw_comparisons"]
    assert compared == old["raw_comparisons"]
    assert len(compared) == len({row["sha256"] for row in compared.values()}) == 4
    for batch_name, count, rows in (("calls01", 48, 67), ("calls02", 2, 24)):
        report = new["reports"][batch_name]
        prior = old["reports"][batch_name]
        assert report["calls"] == count and report["rows_checked"] == rows
        assert report == dict(prior, producer=report["producer"]) and report["producer"] != prior["producer"]
        for profile in ("full", "compact"):
            receipts = compared[batch_name + "-" + profile]
            assert receipts["count"] == count and re.fullmatch("[a-f0-9]{64}", receipts["sha256"])


def material_capture():
    path = EVIDENCE / "a10-external-material/evidence.json"
    assert sha(path) == "98ad6c4ba6228e74f8843d67ec234951be62c5c79767747afde84d5ee1c9e527"
    assert not re.search(rb'(?i)pythonwoking|appdata|[a-z]:[\\/]|local://|private.json|"snippet"|"text"|"help"|"license"',
                         path.read_bytes())
    return read(path)


def test_external_material_and_embedded_replay_checks_exact_score_and_location_deltas():
    old, new = segments_capture(), material_capture()
    assert new["schema"] == 4 and new["files"] == 130
    assert new["previous_lf"] == sha(EVIDENCE / "a10-external-segments/evidence.json")
    assert new["snapshot"] == "aced5324aa7f8d0decead298d4051ae912a17180c60c296e2dbcfe1d499621c4"
    assert new["source_files"] == 1497 and new["products"] == 33 and new["inputs"] == 93
    for key in ("task", "status", "verification", "native", "solver", "accepted", "independent_evaluation",
                "inputs", "products", "origin_lf", "docs", "plan_sha256", "groups", "controls", "source_lf",
                "preceding", "same_diagnostic_rows", "files", "ranking_changed", "changed_target"):
        assert new[key] == old[key], key
    for key in ("importer", "verifier", "index_sha256", "inventory_sha256"):
        assert re.fullmatch("[a-f0-9]{64}", new[key]) and new[key] != old[key]
    assert new["changed_documents"] == {"api": 6, "known_issue": 33, "recipe": 16}
    assert len(new["probes"]) == 20 and all(1 <= item["rank"] <= 3 for item in new["probes"])
    assert new["probes"][9]["rank"] == new["broader"]["rank"] == 2
    changed = [0, 1, 2, 3, 5, 7, 9, 11, 13, 14, 15, 16, 17, 18, 19, 21, 23, 25, 27, 29, 30, 31, 32, 34, 35, 43, 44]
    assert new["comparison"] == {
        "calls01": dict(changed_calls=changed, changed_anchor_rows=[[16, 0], [16, 1], [17, 0], [17, 2]]),
        "calls02": dict(changed_calls=[0, 1], changed_anchor_rows=[]),
    }
    # Keep exact target rank, ordered label, source, location, snippet digest and request limits.
    for a, b in zip(old["probes"] + [old["broader"]], new["probes"] + [new["broader"]], strict=True):
        assert dict(a, result_sha256=b["result_sha256"]) == b
        assert (a["result_sha256"] != b["result_sha256"]) == (b["limit"] == 50 or b["position"] in changed)
    control = new["score_control"]
    assert control["trigger"] == "KI-048" and control["matching_terms_after"] == sum(new["groups"].values()) == 68604
    assert re.fullmatch("[a-f0-9]{64}", control["driver"])
    assert len(new["raw_comparisons"]) == len({r["sha256"] for r in new["raw_comparisons"].values()}) == 4
    for batch_name, count, rows, changed_scores in (("calls01", 48, 67, 55), ("calls02", 2, 24, 24)):
        report, prior = new["reports"][batch_name], old["reports"][batch_name]
        assert report["calls"] == count and report["rows_checked"] == rows
        for key in ("producer", "profile_summary_sha256"):
            assert re.fullmatch("[a-f0-9]{64}", report[key]) and report[key] != prior[key]
        assert report == dict(prior, producer=report["producer"], profile_summary_sha256=report["profile_summary_sha256"])
        measured = control["modes"][batch_name]
        assert measured["rows"] == rows and measured["changed_scores"] == changed_scores
        assert measured["reject"] == len(report["rejected"])
        # All results retain their positions. A copy with only KI-048's old tokens restores every old BM25 score.
        scores = measured["score_vectors"]
        assert scores["trial"] == scores["old"] != scores["new"]
        assert all(re.fullmatch("[a-f0-9]{64}", value) for value in scores.values())
        for profile in ("full", "compact"):
            key = batch_name + "-" + profile
            item = new["raw_comparisons"][key]
            assert item["count"] == count and re.fullmatch("[a-f0-9]{64}", item["sha256"])
            assert item != old["raw_comparisons"][key]


def test_six_embedded_examples_recompute_both_ids_with_the_same_excerpt():
    from dataclasses import asdict

    from ls_prepost_mcp import knowledge_api
    from ls_prepost_mcp.knowledge_index import Document

    def identifier(fields):
        return hashlib.sha256(json.dumps(fields, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    old_hash = "bf8b03e605128a874c46c9afe1834b2e788440e2066dc5044fb1582c675b9512"
    new_hash = "3b8a47fef3975a0ad35f1de8abfabdb1d6b6c847b8b94af1bca75bf35701a179"
    assert knowledge_api.SOURCES[knowledge_api.EMBEDDED] == new_hash
    examples = [item for item in knowledge_api.documents(ROOT, Document)
                if item.locator == "repo://" + knowledge_api.EMBEDDED]
    assert len(examples) == 6
    for item, saved in zip(examples, material_capture()["api_examples"], strict=True):
        assert [item.line_start, item.line_end] == saved["new"]
        assert [a - b for a, b in zip(saved["new"], saved["old"], strict=True)] == [25 if item.line_start < 600 else 29] * 2
        assert hashlib.sha256(item.text.encode()).hexdigest() == saved["content_sha256"]
        assert item.version == "sha256:" + new_hash
        body = asdict(item)
        assert identifier(body) == saved["after_id"]
        earlier = dict(body, version="sha256:" + old_hash, line_start=saved["old"][0], line_end=saved["old"][1])
        assert identifier(earlier) == saved["before_id"] != saved["after_id"]


def check_material_sources(before):
    new = material_capture()
    path = EVIDENCE / "a10-material-visibility/evidence.json"
    assert sha(path) == new["public_lf"]
    after = read(path)
    assert after["actual_git_revision"] == new["head"] == "6cbe9745386fc71ff5f40dfc85f983bf87920988"
    assert after["index"]["sha256"] == new["public_index_sha256"]
    assert {k + ":public": v for k, v in after["index"]["categories"].items()} == {
        k: v for k, v in new["groups"].items() if k.endswith(":public")}
    card = "src/ls_prepost_mcp/domain/model/cards.py"
    api = "src/ls_prepost_mcp/knowledge_api.py"
    embedded = "src/ls_prepost_mcp/embedded.py"
    for key, get_rows, changed in (
        ("inputs", lambda data: data["index"]["build"]["input_source_identity"], {card, embedded, "docs/KNOWN_ISSUES.md"}),
        ("products", lambda data: data["product_source_identity"], {card, api}),
    ):
        previous, current = ({r["path"]: r["sha256_lf"] for r in get_rows(data)} for data in (before, after))
        assert len(current) == new[key] and current.keys() == previous.keys()
        assert {name for name in current if previous[name] != current[name]} == changed
        digest = hashlib.sha256(json.dumps(current, sort_keys=True).encode()).hexdigest()
        assert new["source_checks"][key] == dict(changed=sorted(changed), sha256=digest)
        for name in changed:
            raw = subprocess.check_output(["git", "show", before["actual_git_revision"] + ":" + name], cwd=ROOT, timeout=30)
            assert hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() == previous[name]
        assert all(sha(ROOT / name) == expected for name, expected in current.items())
    return {row["path"]: row["sha256_lf"] for row in after["product_source_identity"]}


def check_source_versions(old, prior):
    new = current_capture()
    public = EVIDENCE / "a10-api-identifiers/evidence.json"
    assert sha(public) == new["public_lf"]
    archive = read(public)
    assert new["head"] == archive["actual_git_revision"] == "5e3412a86e86a682b83b30334c798104d2e32ad5"
    originals = {r["path"]: r["sha256_lf"] for r in prior["product_source_identity"]}
    sources = {r["path"]: r["sha256_lf"] for r in archive["product_source_identity"]}
    assert sources.keys() == originals.keys() and len(sources) == new["products"] == 33
    changed = {path for path in originals if originals[path] != sources[path]}
    assert changed == {"src/ls_prepost_mcp/" + name + ".py"
                       for name in ("knowledge_index", "model_recipes", "model_target_tools")}
    latest = validation_capture()
    active = EVIDENCE / "a10-recipe-validation/evidence.json"
    assert sha(active) == latest["public_lf"]
    refreshed = read(active)
    assert refreshed["actual_git_revision"] == latest["head"] == "a6dde2a55e0040b92b77af25596cbc47468134ff"
    current = {r["path"]: r["sha256_lf"] for r in refreshed["product_source_identity"]}
    assert current.keys() == sources.keys() and latest["products"] == len(current)
    affected = {p for p, checksum in current.items() if checksum != sources[p]}
    assert affected == {"src/ls_prepost_mcp/automation/recipes.py", "src/ls_prepost_mcp/domain/model/persist.py"}
    selection = selection_capture()
    selected = EVIDENCE / "a10-selection-validation/evidence.json"
    assert sha(selected) == selection["public_lf"]
    rebuilt = read(selected)
    assert selection["head"] == rebuilt["actual_git_revision"] == "3b497c6068c2c70b976ac9592892546dedab384b"
    updated = {r["path"]: r["sha256_lf"] for r in rebuilt["product_source_identity"]}
    assert updated.keys() == current.keys() and selection["products"] == len(updated)
    operation = "src/ls_prepost_mcp/domain/model/operations.py"
    assert [name for name, checksum in current.items() if updated[name] != checksum] == [operation]
    archived = subprocess.check_output(
        ["git", "--no-optional-locks", "show", latest["head"] + ":" + operation], cwd=ROOT, timeout=30,
    )
    assert hashlib.sha256(archived.replace(b"\r\n", b"\n")).hexdigest() == current[operation]
    segments = segments_capture()
    selected = EVIDENCE / "a10-segment-validation/evidence.json"
    assert sha(selected) == segments["public_lf"]
    replay = read(selected)
    assert segments["head"] == replay["actual_git_revision"] == "95f7e356d56f1896468b786e1fdaf83bcbaf603b"
    active = {r["path"]: r["sha256_lf"] for r in replay["product_source_identity"]}
    assert active.keys() == updated.keys() and segments["products"] == len(active)
    assert [name for name, checksum in updated.items() if active[name] != checksum] == [operation]
    archived = subprocess.check_output(
        ["git", "--no-optional-locks", "show", selection["head"] + ":" + operation], cwd=ROOT, timeout=30,
    )
    assert hashlib.sha256(archived.replace(b"\r\n", b"\n")).hexdigest() == updated[operation]
    active = check_material_sources(replay)
    for name, checksum in sources.items():
        assert sha(ROOT / name) == active[name], name
        if name in affected:
            original = subprocess.check_output(
                ["git", "--no-optional-locks", "show", new["head"] + ":" + name], cwd=ROOT, timeout=30,
            )
            assert hashlib.sha256(original.replace(b"\r\n", b"\n")).hexdigest() == checksum, name
        else:
            assert current[name] == checksum
        if name in changed:
            original = subprocess.check_output(
                ["git", "--no-optional-locks", "show", old["head"] + ":" + name], cwd=ROOT, timeout=30,
            )
            assert hashlib.sha256(original.replace(b"\r\n", b"\n")).hexdigest() == originals[name]
        else:
            assert checksum == originals[name]


def test_rebuilt_external_index_promotes_intact_api_names_without_rewriting_old_results():
    old, new = capture(), current_capture()
    assert new["previous_lf"] == sha(HERE / "evidence.json")
    assert new["ranking_changed"] is True and new["changed_target"] == "python-data"
    for key in ("task", "status", "verification", "native", "solver", "accepted", "independent_evaluation",
                "inputs", "products", "origin_lf", "docs", "plan_sha256", "groups", "controls", "source_lf"):
        assert new[key] == old[key], key
    assert old["index_sha256"] != new["index_sha256"] and new["files"] == old["files"] == 130
    assert old["probes"][9]["rank"] is None and old["broader"]["rank"] == 7
    assert new["probes"][9]["rank"] == new["broader"]["rank"] == 2
    assert new["probes"][9]["location"] == new["broader"]["location"] == old["broader"]["location"]
    assert new["preceding"] == old["preceding"][:1] and new["same_diagnostic_rows"] == 21
    assert [row["label"] for row, prev in zip(new["probes"], old["probes"], strict=True)
            if row != prev] == ["python-data"]
    assert all(1 <= row["rank"] <= row["limit"] == 3 for row in new["probes"])
    changes = read(CURRENT / "changes.json")
    assert set(changes) == {"calls01", "calls02"}
    for name, positions in (("calls01", [19]), ("calls02", [0, 1])):
        report, prior = new["reports"][name], old["reports"][name]
        for key in ("calls", "rows_checked", "by_category", "hidden_checks", "rejected", "empty", "request_plan_sha256"):
            assert report[key] == prior[key]
        requests, responses = zip(*batch(name), strict=True)
        rows = list(responses)
        assert [change["position"] for change in changes[name]] == positions
        for change in changes[name]:
            index, result = change["position"], change["result"]
            assert result["label"] == requests[index]["label"] == "python-data"
            assert result["type"] == "target" and result["rank"] == 2 and rows[index] != result
            rows[index] = result
        encoded = json.dumps(rows, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        assert hashlib.sha256(encoded.encode()).hexdigest() == report["profile_summary_sha256"]
    assert changes["calls01"][0]["result"] == changes["calls02"][0]["result"]
    assert changes["calls02"][1]["result"]["count"] == 21


def test_development_probe_overlap_is_retained():
    probes = {label: (query, detail) for label, _, query, _, detail in read(HERE / "queries.json")}
    profiles = read(EVIDENCE / "a10-api-identifiers/evidence.json")["sets"]
    assert not any(p["independent_holdout"] for p in profiles.values())
    records = {case["id"]: case for p in profiles.values() for case in read(ROOT / p["questions"]["path"])}
    for label, key in (("python-data", "A06"), ("scl-data", "A07"), ("scl-state", "DA06")):
        assert probes[label][0] == records[key]["text"]
    keyword, field = probes["keyword-public"]
    assert records["HK01"]["locator"] == keyword and records["HK01"]["field"] == field.lower()
    assert all(keyword in records[k]["query"] for k in ("K09", "K10"))
    assert probes["guide-cfile"][0].casefold().rstrip("s") == records["G14"]["query"].casefold()
