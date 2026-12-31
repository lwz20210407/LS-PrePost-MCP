"""G03. Public paired geometries, direct predicates and guarded Q05 histories in both profiles."""

import hashlib
import json
import re
from pathlib import Path

from ls_prepost_mcp.core.contracts import Selector
from tests.g03_part_scope_checks import check_pairs
from tests.part_endpoint_evidence import check_endpoint_source

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
OLD = EV / "g03-selector-states"
NEW = EV / "g03-result-surface"
BEFORE = json.loads((NEW / "observations.json").read_bytes())
CURRENT = EV / "g03-endpoint-replay/surface.json"
DATA = json.loads(CURRENT.read_bytes())


def digest(file):
    return hashlib.sha256(file.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_paired_queries_bind_three_public_sources_and_same_result_geometry():
    assert digest(NEW / "observations.json") == "f5d0920750ce593c5305b8a280cd5525e20e5e700ddccf2cccee48bbbc9734fa"
    assert BEFORE["tree"] == "5423e1bcb0a65f936ce89e823dd099b25649ede7"
    assert digest(CURRENT) == "38e1c90cc30320af776a192a02a161b25a2655d020e33a31db136623d8fcd4c1"
    assert DATA["tree"] == "58a21f29a4443780a7f45c0491c5b4fffa0f8284"
    assert DATA["measured_source"] == dict(
        actual_git_head="fa0ee614dfb3688d7dcf522dc1dac0d32428ed07",
        source_snapshot_sha256="4cdaefd242b3f3c89e2182171d1cad866cc53d01d8a20284e910c633cf84dee9",
        git_diff_sha256=hashlib.sha256(b"").hexdigest(), working_tree_dirty=False,
    )
    assert DATA["task"] == "G03" and DATA["schema"] == 1 and DATA["native_executed"] is False
    assert DATA["source_manifest_sha256_lf"] == digest(OLD / "source-check.json")
    assert DATA["historical_data_sha256_lf"] == digest(OLD / "evidence.json")
    original = json.loads((OLD / "evidence.json").read_bytes())
    assert DATA["sources"] == original["sources"] and len(DATA["sources"]) == 3
    assert DATA["mismatches"] == original["mismatches"] and len(DATA["mismatches"]) == 2
    replay = json.loads((NEW / "geometry-replay.json").read_bytes())
    endpoint = json.loads((EV / "g04-endpoint-replay/geometry-replay.json").read_bytes())
    modules = DATA["modules_sha256_lf"]
    previous = BEFORE["modules_sha256_lf"]
    assert modules.keys() == previous.keys()
    assert {k for k in modules if modules[k] != previous[k]} == {"src/ls_prepost_mcp/entity_query.py"}
    surfaces, _ = check_pairs("surface")
    for name, binding in modules.items():
        check_endpoint_source(name, surfaces["modules_sha256_lf"][name])
        if name.startswith("src/"):
            assert previous[name] == replay["modules_sha256_lf"][Path(name).name]
            assert binding == endpoint["modules_sha256_lf"][Path(name).name]


def test_endpoint_ownership_removes_only_the_warning_for_supported_keyword_nodes():
    for key in set(BEFORE) - {"modules_sha256_lf", "tree", "measured_source", "cases"}:
        assert DATA[key] == BEFORE[key]
    old_jobs, new_jobs = set(), set()
    for prior, row in zip(BEFORE["cases"], DATA["cases"], strict=True):
        beams = {"Bolt_B_Explicit": 70, "PILLARS": 4, "HAT": 0}[prior["case"]]
        assert prior["warnings"]["keyword"] == ["Ownership/bounds omit unsupported element connectivity"]
        expected = dict(prior["warnings"], keyword=[] if beams else prior["warnings"]["keyword"])
        status = dict(keyword="succeeded" if beams else "partial", reference="partial", deformed="partial")
        assert row == dict(prior, beams=beams, warnings=expected, identification_status=status, runs=row["runs"])
        for profile in ("full", "compact"):
            old_jobs.update(prior["runs"][profile].values())
            new_jobs.update(row["runs"][profile].values())
    assert len(old_jobs) == len(new_jobs) == 62 and old_jobs.isdisjoint(new_jobs)


def test_node_selection_pairs_recheck_original_members_and_skip_empty_histories():
    rows = DATA["cases"]
    original = json.loads((OLD / "evidence.json").read_bytes())["runs"]
    jobs, curves, samples, compared = set(), 0, 0, 0
    assert len(rows) == 8 and len({(row["tag"], row["state"]) for row in rows}) == 8
    for row in rows:
        assert set(row["runs"]) == {"full", "compact"}
        tag, state = row["tag"], row["state"]
        selector = json.loads(((NEW if tag == "box" else OLD) / f"{tag}.json").read_bytes())
        expected = Selector.model_validate(selector).model_dump(mode="json")
        assert expected == row["keyword_selector"]
        reference, current = row["reference_ids"], row["deformed_ids"]
        assert sorted(set(reference)) == reference and sorted(set(current)) == current
        assert row["entered"] == sorted(set(current) - set(reference))
        assert row["left"] == sorted(set(reference) - set(current))
        if tag == "sets":
            assert row["node_sets"] == [20] and len(reference) == 17 and current == reference
            assert row["result_predicate"] == dict(kind="ids", ids=reference)
        else:
            assert row["node_sets"] == [] and row["result_predicate"] == expected["predicate"]
        assert set(row["warnings"]) == {"keyword", "reference", "deformed"}
        assert row["warnings"]["reference"] and row["warnings"]["deformed"]
        assert bool(row["warnings"]["keyword"]) == (tag == "hat")
        assert row["samples"] == len(current) * row["state_count"]
        if tag == "box":
            assert state == 102 and reference == [100284] and not current and row["csv_sha256"] is None
        else:
            previous = [r for r in original if (r["case"], r["selector"], r["state"], r["quantity"]) == (
                row["case"], expected["predicate"], state, row["quantity"])]
            assert previous
            for prior in previous:
                assert (len(reference), len(current), len(row["entered"]), len(row["left"])) == (
                    prior["reference"], prior["deformed"], prior["entered"], prior["left"])
                assert all(row[k] == prior[k] for k in ("samples", "state_count", "time", "csv_sha256"))
                compared += 1
            if tag == "surface":
                assert len(reference) == 87 and len(current) == 81 and state == 102
                assert row["left"] == [100284, 100285, 100291, 100296, 100300, 100354]
        for run in row["runs"].values():
            assert set(run) == {"keyword", "reference", "deformed"} | ({"history"} if current else set())
            for uid in run.values():
                assert re.fullmatch("[0-9a-f]{32}", uid) and uid not in jobs
                jobs.add(uid)
            samples += row["samples"]
            curves += len(current)
    assert len(jobs) == DATA["job_count"] == 62 and compared == 10
    assert curves == DATA["curves"] == 396 and samples == DATA["samples"] == 34416
