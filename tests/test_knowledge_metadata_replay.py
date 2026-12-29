"""Reconstruct the metadata-only adapter without changing the frozen scorer or the sealed cases."""

import argparse
import hashlib
import importlib.util
import json
import re
import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
FIRST = EVIDENCE / "a10-frozen-20"
REPLAY = EVIDENCE / "a10-frozen-validation"
EVALUATOR = ROOT / "tools/evaluate_knowledge_profiles.py"
ADAPTER = '''    if source and source["version"] in {"catalog", "unspecified"}:
        require(
            row.get("version_scope") == "Indexed text only. Software version not asserted."
            and row["version"] == "sha256:" + hashlib.sha256(source["text"].encode()).hexdigest(),
            "Missing indexed-text version or scope",
        )
    else:
        require(source and row["version"] == source["version"], "Incorrect explicit source version")
'''


def digest(data):
    return hashlib.sha256(data).hexdigest()


def lf(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def evidence():
    raw = lf(REPLAY / "audit.json")
    assert digest(raw) == "9f761ebcc9ac6fe7766072516f84c9487fa35896d7e807202d34741032829721"
    assert not re.search(rb'(?i)pythonwoking|appdata|[a-z]:[\\/]|local://|"snippet"|"text"|"title"|"query"|"expected"|"id"|"basis"', raw)
    return json.loads(raw)


def write_adapter(path):
    original = lf(EVALUATOR)
    if digest(original) != "64b38f05f732e19a07ee82b464659cd0bf9f641277751e9154602650c5057b4d":
        raise ValueError("Frozen evaluator source changed")
    marker = b'    require(\n        source\n        and row["category"] == category'
    version = b'                "version",\n'
    updated = original.replace(marker, ADAPTER.encode() + marker).replace(version, b"")
    if digest(updated) != "0506fda37635b3904ae1c52527295c7eea03e39590679e5d19f208e2fe345727":
        raise ValueError("Unexpected adapter")
    with path.open("xb") as stream:
        stream.write(updated)


def test_metadata_validation_rejects_wrong_hash_scope_location_private_and_explicit_version(tmp_path):
    adapter = tmp_path / "replay.py"
    write_adapter(adapter)
    with pytest.raises(FileExistsError):
        write_adapter(adapter)
    assert digest(adapter.read_bytes()) == evidence()["metadata_evaluator"]
    spec = importlib.util.spec_from_file_location("attributed_replay", adapter)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    from tools import evaluate_knowledge_profiles as original

    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE documents(id,source_id,category,title,locator,license,visibility,version,text,sha256,"
               "line_start,line_end)")
    db.execute("CREATE TABLE keyword_fields(document_id,field,entity_key)")
    text = "sample text"
    checksum = digest(text.encode())
    db.execute("INSERT INTO documents VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
               (1, "demo", "command", "Demo", "repo://x", "MIT", "public", "catalog", text, checksum, 3, 7))
    public = dict(id=1, source_id="demo", category="command", title="Demo", locator="repo://x", license="MIT",
                  visibility="public", version="sha256:" + checksum, sha256=checksum, line_start=3, line_end=7,
                  status="reference_unverified", executable=False, private=False, evidence_level="documented",
                  version_scope="Indexed text only. Software version not asserted.", snippet=text)
    with pytest.raises(ValueError, match="pinned index"):
        original.check_reference(db, public, "command", False)
    for version in ("catalog", "unspecified"):
        db.execute("UPDATE documents SET version=?", (version,))
        module.check_reference(db, public, "command", False)
        for bad in (
            dict(version=version), dict(version="sha256:" + "0" * 64), dict(version_scope="software"),
            dict(line_end=8), dict(sha256="1" * 64), dict(private=True), dict(executable=True),
            dict(snippet="unseen line"), dict(visibility="private"),
        ):
            with pytest.raises(ValueError):
                module.check_reference(db, {**public, **bad}, "command", False)
    db.execute("UPDATE documents SET version='v1'")
    with pytest.raises(ValueError, match="explicit source version"):
        module.check_reference(db, public, "command", False)
    module.check_reference(db, dict(public, version="v1"), "command", False)
    db.close()


def test_frozen_sources_and_rejection_retained():
    observed = evidence()
    assert observed["task"] == "A10.4" and observed["level"] == "L1"
    assert not any(observed[k] for k in ("accepted", "independent_retest", "native", "solver"))
    initial = json.loads(lf(FIRST / "summary.json"))
    assert digest(lf(FIRST / "summary.json")) == observed["original"]
    assert observed["cases_sha256"] == initial["cases_sha256"]
    assert observed["original_evaluator"] == initial["evaluator_sha256"] == digest(lf(EVALUATOR).replace(b"\n", b"\r\n"))
    assert observed["matcher_sha256"] == initial["matcher_sha256"]
    assert observed["profiles"] == initial["profiles"] == ["full", "compact"]
    assert observed["calls_per_profile"] == 40 and observed["limit"] == 3
    first, failure, eight, full = (observed["runs"][k] for k in ("first", "rejected", "eight", "forty_five"))
    assert first["rankings_sha256"] == json.loads(lf(FIRST / "audit.json"))["rankings_sha256"]
    assert failure["exit_code"] == 1 and failure["error"] == "Reference does not match the pinned index"
    assert "modes" not in failure and re.fullmatch("[a-f0-9]{64}", failure["error_sha256"])
    assert full["exit_code"] == eight["exit_code"] == 0
    external = json.loads(lf(EVIDENCE / "a10-external-validation/evidence.json"))
    assert observed["head"] == external["head"] and observed["snapshot"] == external["snapshot"]
    assert observed["source_files"] == external["source_files"] == 1381
    assert failure["index_sha256"] == eight["index_sha256"] == external["index_sha256"]
    assert len(external["docs"]) == 8 and external["groups"]["user_guide:private"] == 10
    catalog = observed["catalog"]
    assert catalog["old_index"] == observed["old_index"] == initial["index_sha256"]
    assert full["index_sha256"] == catalog["index"] and catalog["external"]["count"] == 45
    assert len({eight["index_sha256"], full["index_sha256"], catalog["old_index"]}) == 3
    assert catalog["count"] == 1002 and catalog["groups"] == {"api": 193, "command": 16, "user_guide": 793}
    assert observed["public_documents"] == 68385
    for mode in ("public", "with_external"):
        assert {k: v for k, v in first["modes"][mode].items() if k != "language"} == initial["modes"][mode]


def test_preserve_denominators_category_misses_and_transitions():
    runs = evidence()["runs"]
    sizes = dict(command=3, api=4, keyword=4, user_guide=3, recipe=3, known_issue=3)
    for label in ("first", "eight", "forty_five"):
        record = runs[label]
        assert record["rankings_sha256"]["full"] == record["rankings_sha256"]["compact"]
        for mode in ("public", "with_external"):
            public = mode == "public"
            narrow = label == "eight"
            info = record["modes"][mode]
            groups = info["categories"]
            assert {name: row["queries"] for name, row in groups.items()} == sizes
            assert {k: v["hits_at_3"] for k, v in groups.items()} == dict(
                command=int(public), api=1 if public else 2, keyword=2, known_issue=2, recipe=2,
                user_guide=0 if public or narrow else 2,
            )
            assert info["queries"] == 20 and info["hits_at_3"] == (8 if public or narrow else 10)
            assert info["references"] == (32 if public else 43 if narrow else 46)
            assert info["private_references"] == (0 if public else 20 if narrow else 23)
            assert info["no_results"] == (8 if public else 5 if narrow else 4) and info["unsearched"] == 0
            language = info["language"]
            assert language["zh"]["queries"] == language["en"]["queries"] == 10
            assert language["en"]["hits_at_3"] == (0 if public else 1 if narrow else 2)
            for totals in (groups, language):
                for key in next(iter(totals.values())):
                    assert info[key] == sum(row[key] for row in totals.values())
                for row in totals.values():
                    assert row["hits_at_1"] + row["first_at_2"] + row["first_at_3"] == row["hits_at_3"]
            if label == "first":
                continue
            for key, earlier in (("vs_initial", "first"), ("vs_eight", "eight")):
                if key == "vs_eight" and narrow:
                    continue
                for cat, row in record[key][mode].items():
                    assert sum(row.values()) == sizes[cat]
                    assert row["retained"] + row["lost"] == runs[earlier]["modes"][mode]["categories"][cat]["hits_at_3"]
                    assert row["retained"] + row["gained"] == groups[cat]["hits_at_3"]
                    if label == "forty_five" and key == "vs_initial":
                        assert row["lost"] == row["gained"] == 0
        if label != "first":
            for cat, change in record["opt_in"].items():
                assert sum(change.values()) == sizes[cat]
                assert change["lost"] == int(cat == "command")
                assert change["gained"] == int(cat == "api") + 2 * int(cat == "user_guide" and label == "forty_five")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Prepare a pinned evaluator in a new local file")
    parser.add_argument("--write-adapter", type=Path, required=True)
    write_adapter(parser.parse_args().write_adapter)
