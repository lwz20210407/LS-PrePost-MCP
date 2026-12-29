"""P09 host-only MCP captures for malformed corners and incomplete quality populations."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

from examples.workflows.solid_keyword_audit import PINS
from tests.quality_source_evidence import AFTER, BEFORE, QUALITY, check_after_d75

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/decisions/evidence/p09-coverage-audit/host-d75.json"
PROOF = json.loads(FILE.read_bytes())


def case(name, group="mixed"):
    return PROOF[group][name]["result"]


def test_each_call_is_bound_to_the_reviewed_revision_and_both_profiles():
    assert hashlib.sha256(FILE.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == "31f0ff8dbb1854ddb36ae1f3e257cf291eba55708de03933aa1a292bae19298a"
    assert PROOF["head"] == "a6dde2a55e0040b92b77af25596cbc47468134ff"
    assert PROOF["tree"] == "be2ab9229f102e3fc7f9c220a7ad6f9c835c8a5b"
    assert PROOF["snapshot"] == "29726996091591bd0f262cab244e1126d9ae3facea7c022f40c761a635c75734"
    assert PROOF["count"] == 1381 and PROOF["native"] is PROOF["solver"] is False
    assert PROOF["workflow_failure_check"] == "missing_node"
    assert len(PROOF["mixed"]) == 26 and len(PROOF["public"]) == 8
    requests = set()
    for rec in (*PROOF["mixed"].values(), *PROOF["public"].values()):
        assert rec["receipts"].keys() == {"full", "compact"}
        for pair in rec["receipts"].values():
            assert all(re.fullmatch("[0-9a-f]{64}", pair[k]) for k in ("request", "response"))
            requests.add(pair["request"])
    assert len(requests) == PROOF["requests"] == 68
    if subprocess.check_output(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT).strip() == b"true":
        pytest.skip("Historical source verification needs Git objects")
    for path, token in PROOF["sources"].items():
        raw = subprocess.check_output(["git", "show", f"{PROOF['head']}:{path}"], cwd=ROOT, timeout=30)
        assert hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() == token


@pytest.mark.parametrize("position", (1, 2, 3))
def test_undefined_required_corner_never_becomes_a_triangle(position):
    for prefix, uid, graded in (("", 501, None), ("mixed_", 502, 1)):
        row = case(f"{prefix}zero{position}")
        assert row["quality"] == row["limits"] == "missing"
        assert not row["ok"] and not row["complete"] and row["incomplete"] == ["area"]
        assert row["errors"] == {"shells_with_undefined_nodes": [uid]}
        assert row["excluded"] == [dict(keyword="*ELEMENT_SHELL", count=1, ids=[uid], ids_truncated=False,
                                        reason="undefined node references")]
        assert row["shells"] == graded and row["violations"] == 0
        assert row["absent"] == (["area"] if not graded else [])
    triangle = case("zero4")
    assert triangle["ok"] and triangle["complete"] and triangle["area"]["min"] == 0.5
    assert triangle["limits"] == "passed" and case("mixed_zero4")["shells"] == 2


def test_limits_require_an_explicit_threshold_and_report_what_could_be_graded():
    for name in ("clean_none", "clean_empty"):
        row = case(name)
        assert not row["thresholds"] and row["limits"] == "not_applicable" and not row["errors"]
        for metric, uid, value in (("area", 501, 1.0), ("volume", 601, 1 / 6)):
            assert row[metric]["worst"] == [{"id": uid, "value": value}]
            assert not {"threshold", "failing", "failing_ids"}.intersection(row[metric])
    assert case("clean_pass")["limits"] == "passed" and case("clean_pass")["violations"] == 0
    failed = case("clean_fail")
    assert failed["limits"] == "failed" and failed["violations"] == 2
    assert failed["area"]["failing_ids"] == [501] and failed["volume"]["failing_ids"] == [601]
    for name in ("invalid_key", "invalid_bool", "zero_with_node0"):
        assert case(name)["status"] == "failed" and case(name)["reason"]
    for name in ("absent_family", "ungraded_solid", "missing", "malformed", "duplicate_inblock", "duplicate_otherblock"):
        row = case(name)
        assert row["quality"] == row["limits"] == "missing" and not row["complete"]
    assert case("ungraded_solid")["incomplete"] == ["volume"]
    assert case("missing")["errors"] == {"shells_with_undefined_nodes": [502], "dangling_references": [399]}
    partial = case("missing_fail")
    assert partial["limits"] == "failed" and partial["area"]["failing_ids"] == [501]
    assert partial["quality"] == "missing" and partial["incomplete"] == ["area"]
    for name in ("mixed_repeated", "ungraded_beam"):
        assert case(name)["quality"] == "missing" and case(name)["limits"] == "passed"
    assert case("crossed_shell")["errors"] == {"zero_area_shells": [501]}
    assert case("duplicate_coord")["pairs"] == 1 and case("duplicate_coord")["limits"] == "not_applicable"


def test_public_solid_injections_preserve_ids_and_do_not_grade_missing_nodes():
    assert {n: case(n, "public")["input"] for n in PROOF["public"]} == PINS
    clean = case("clean", "public")
    assert clean["complete"] and not any(clean[k] for k in ("errors", "unused", "coincident", "failing"))
    assert case("unused", "public")["unused"] == [901]
    assert case("missing_material", "public")["errors"] == {"dangling_references": [902]}
    assert case("duplicate_material", "public")["errors"] == {"duplicate_ids": [1]}
    assert case("inverted", "public")["errors"] == {"inverted_or_degenerate_hexahedra": [1]}
    assert case("coincident", "public")["coincident"] == [dict(a=1, b=70, distance=0.0)]
    assert case("stretched", "public")["failing"] == [5]
    node = case("missing_node", "public")
    assert node["errors"] == {"dangling_references": [90], "solids_with_undefined_nodes": [1]}
    assert node["quality"] == node["limits"] == "missing" and not node["complete"]
    assert node["coverage"]["thresholds_incomplete"] == ["aspect_ratio"]
    assert node["coverage"]["not_evaluated"][0]["ids"] == [1]


def test_ungraded_solid_identifies_the_unmeasured_element_on_both_routes():
    raw = FILE.with_name("host-d78.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "0f4f8358e3755983abb6f051ff2c2f342a8cbecd59ffd34d4ba3d46f877260ec"
    current = json.loads(raw)
    assert current["previous"] == hashlib.sha256(FILE.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    assert current["head"] == "df820f907901b529fd4cf4df6551bf8c4270b45d"
    assert current["tree"] == "6dfd08b1753690d2f7552958d72b71220afc89f3"
    assert current["snapshot"] == "89c3c40a225c551ff9ece7662dd0c3e189e50ee67cdcedf0e3307c07b2257b88"
    assert current["count"] == 1391 and current["native"] is current["solver"] is False
    assert current["sources_before"] == PROOF["sources"]
    assert PROOF["sources"][QUALITY] == BEFORE
    assert current["sources"] == {**PROOF["sources"], QUALITY: AFTER}
    check_after_d75(QUALITY, BEFORE)
    requests = set()
    detail = dict(count=1, ids=[602], ids_truncated=False)
    for group in ("mixed", "public"):
        assert current[group].keys() == PROOF[group].keys()
        for name, rec in current[group].items():
            changed = group == "mixed" and name == "ungraded_solid"
            old = case(name, group)
            if changed:
                assert old["excluded"] == [] and old["incomplete"] == ["volume"]
                assert old["limits"] == old["quality"] == "missing" and old["violations"] == 0
                assert rec["detail"] == dict(detail, note="pentahedra/pyramids not graded")
                exclusion = dict(detail, keyword="*ELEMENT_SOLID", reason="unsupported solid connectivity")
                assert rec["result"] == dict(old, excluded=[exclusion])
            else:
                assert rec["result"] == old
            assert rec["receipts"].keys() == {"full", "compact"}
            for profile, row in rec["receipts"].items():
                assert all(re.fullmatch("[0-9a-f]{64}", token) for token in row.values())
                assert (row["quality"] != row["historical_quality"]) is changed
                assert row["request"] != PROOF[group][name]["receipts"][profile]["request"]
                assert row["response"]
                requests.add(row["request"])
            assert rec["receipts"]["full"]["quality"] == rec["receipts"]["compact"]["quality"]
    assert len(requests) == current["requests"] == 68
    if subprocess.check_output(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT).strip() == b"true":
        pytest.skip("Historical source verification needs Git objects")
    for path, token in current["sources"].items():
        raw = subprocess.check_output(["git", "show", f"{current['head']}:{path}"], cwd=ROOT, timeout=30)
        assert hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() == token
