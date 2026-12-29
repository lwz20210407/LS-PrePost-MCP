"""Check the fixed external-index probes, keeping top-three failures distinct from diagnostics."""

import hashlib
import json
import re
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
    for record in archive["product_source_identity"]:
        assert sha(ROOT / record["path"]) == record["sha256_lf"], record["path"]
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
