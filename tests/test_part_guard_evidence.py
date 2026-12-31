"""A failed native process cannot count as a clean refusal of an invalid part ID."""

import csv
import hashlib
import itertools
import json
from collections import Counter
from pathlib import Path

from ls_prepost_mcp.automation.recipes import ROOT, load_recipe

PROJECT = Path(__file__).resolve().parents[1]
EVIDENCE = PROJECT / "docs/decisions/evidence"
FOLDER = EVIDENCE / "a08-part-guards"
RECIPES = {"part_connectivity": 9, "part_node_valence": 9, "shell_edge_metrics": 7}
VERSIONS = {f"4.{n}.0.1" for n in range(10, 14)}
HISTORY = {
    "a08-measurements/observations.json": 8,
    "a08-geometry/observations.csv": 34,
    "a08-motion/jobs.csv": 44,
    "a08-interfaces/native.json": 32,
    "a08-part-sets/native.json": 48,
    "a08-part-sets/runs.csv": 8,
    "a08-part-sets/ordering.json": 4,
}


def sha_lf(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_historical_negative_outcomes_are_distinguished():
    native = json.loads((FOLDER / "native.json").read_bytes())
    path = FOLDER / "historical-negative.csv"
    assert sha_lf(path) == native["historical_audit_lf"]
    with path.open(encoding="utf8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == len({r["job_id"] for r in rows}) == native["historical_job_count"] == 178
    assert Counter(r["evidence"] for r in rows) == HISTORY
    assert Counter(int(r["returncode"]) for r in rows) == {0: 160, 3221225477: 16, 3221226505: 2}
    abnormal = Counter(r["recipe"] for r in rows if int(r["returncode"]) != 0)
    assert (
        abnormal
        == native["historical_abnormal"]
        == {"part_connectivity": 7, "part_node_valence": 5, "shell_edge_metrics": 6}
    )
    sources = {name: (EVIDENCE / name).read_text(encoding="utf8") for name in HISTORY}
    original = {r["job_id"] for r in rows}
    assert original.isdisjoint(r["job_id"] for r in native["jobs"])
    for row in rows:
        assert row["job_id"] in sources[row["evidence"]]
        assert len(row["process_manifest_sha256"]) == 64
        assert row["outcome"] == ("abnormal_exit" if int(row["returncode"]) else "clean_refusal")


def test_guarded_part_ids_bind_clean_native_jobs():
    record = json.loads((FOLDER / "native.json").read_bytes())
    assert record["fixture_lf"] == sha_lf(PROJECT / "examples/native/part_sets/panels.k")
    assert set(record["templates_lf"]) == set(record["previous_templates_lf"]) == set(RECIPES)
    for rid in RECIPES:
        assert record["templates_lf"][rid] == sha_lf(ROOT / rid / "template.scl")
        assert record["templates_lf"][rid] != record["previous_templates_lf"][rid]
    assert {r["version"] for r in record["captures"]} == VERSIONS
    assert len({r["source_snapshot"] for r in record["captures"]}) == 1
    matrix = set(itertools.product(RECIPES, VERSIONS, ("c", "runc"), ("passed", "clean_refusal")))
    assert len(record["jobs"]) == len({r["job_id"] for r in record["jobs"]}) == len(matrix) == 48
    templates = {rid: load_recipe(ROOT / rid / "recipe.yaml")[:2] for rid in RECIPES}
    hashes = {}
    for job in record["jobs"]:
        rid = job["recipe"]
        matrix.remove((rid, job["version"], job["mode"], job["status"]))
        assert job["returncode"] == 0 and job["diagnostics"] == 0
        assert job["graphics"] is False and job["timed_out"] is False
        assert len(job["job_sha256"]) == 64
        spec, template = templates[rid]
        code = template.replace("{{part_id}}", str(job["part_id"])).replace("\r\n", "\n")
        assert hashlib.sha256(code.encode()).hexdigest() == job["rendered_lf"]
        if job["status"] == "passed":
            assert job["part_id"] == RECIPES[rid] and job["rows"] == (4 if rid == "part_node_valence" else 1)
            assert len(job["sha256"]) == 64 and hashes.setdefault(rid, job["sha256"]) == job["sha256"]
        else:
            assert job["part_id"] == 999999 and "sha256" not in job
            assert job["error"] == "Missing or empty artifact: " + spec.outputs[0].name
    assert not matrix
