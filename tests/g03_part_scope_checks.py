"""Audit new G03 pairs without relabeling earlier measurements as current runs."""

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
CURRENT = EV / "g03-part-scope"
SOURCE = dict(
    actual_git_head="612b716bdc6fc79ab7f228a440b8d74fa89a3c64", working_tree_dirty=False,
    git_diff_sha256=hashlib.sha256(b"").hexdigest(),
    source_snapshot_sha256="85f36d1c03402f719fd277fe48f967d5066e4ff84140e69efca63fed4d9668bb",
)
SHA = {
    "surface": "9df4f5a2d0ada1f14ce026bc7eabb321cbae0e2c22baffa16629eb93e465a5df",
    "states": "51bbad5ff04abf73a79bc7d9e93e0a2351793b26d114832b71ed291e30f8f9de",
}
ENTITY = "src/ls_prepost_mcp/entity_query.py"
SELECTORS = "src/ls_prepost_mcp/domain/model/selectors.py"
FEATURE = EV / "g03-feature-predicate"
FEATURE_TREE = "1ef73e38d2ba8f022492ed380d505181f08f9c09"
FEATURE_SOURCE = dict(
    actual_git_head="8efc07c5290709cfabffbe11b0b29e7fccf75ac0", working_tree_dirty=False,
    git_diff_sha256=hashlib.sha256(b"").hexdigest(),
    source_snapshot_sha256="1669a0fcb2cbe0920f6168fcc19581925b271e0d70bd0d6f9d7e634be4d6423a",
)
FEATURE_SHA = {
    "states": "a88d27655ec22fc09750e8fb09ee9e36ac5c1d21a3eabfb152087b491ad35148",
    "surface": "fa58cba3486d9a3b2f6bff2879fcb063875388f130a10136b1600ff30e93d78d",
}


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def check_part_pairs(kind):
    latest = CURRENT / f"{kind}.json"
    previous = EV / f"g03-endpoint-replay/{kind}.json"
    assert digest(latest) == SHA[kind]
    prior = json.loads(previous.read_bytes())
    data = json.loads(latest.read_bytes())
    assert data["previous_sha256_lf"] == digest(previous)
    assert data["schema"] == 2 and data["source_file_count"] == 1116
    assert data["tree"] == "24f9fc978db50c05fc3b10eb8f87cb1d0ee93e12" and data["measured_source"] == SOURCE
    assert data["native_executed"] is False and data["task"] == "G03"
    changed = {"schema", "source_file_count", "previous_sha256_lf", "tree", "measured_source",
               "modules_sha256_lf", "cases"}
    assert {k: v for k, v in data.items() if k not in changed} == {k: v for k, v in prior.items() if k not in changed}
    new, old = data["modules_sha256_lf"], prior["modules_sha256_lf"]
    assert set(new) == set(old) | {SELECTORS}
    assert {k for k in old if old[k] != new[k]} == {ENTITY}
    return data, check_jobs(kind, prior, data)


def check_jobs(kind, prior, data):
    jobs = set()
    for previous_row, row in zip(prior["cases"], data["cases"], strict=True):
        assert row == dict(previous_row, runs=row["runs"])
        assert set(row["runs"]) == {"full", "compact"}
        for profile, run in row["runs"].items():
            assert run.keys() == previous_row["runs"][profile].keys()
            for uid in run.values():
                assert re.fullmatch(r"[0-9a-f]{32}", uid) and uid not in jobs
                jobs.add(uid)
    assert len(jobs) == {"states": 56, "surface": 62}[kind]
    return jobs


def check_pairs(kind):
    data, previous_jobs = check_part_pairs(kind)
    path = FEATURE / f"{kind}.json"
    assert digest(path) == FEATURE_SHA[kind]
    fresh = json.loads(path.read_bytes())
    assert fresh["previous_sha256_lf"] == SHA[kind]
    assert fresh["schema"] == 3 and fresh["source_file_count"] == 1143
    assert fresh["tree"] == FEATURE_TREE and fresh["measured_source"] == FEATURE_SOURCE
    changed = {"schema", "source_file_count", "previous_sha256_lf", "tree", "measured_source",
               "modules_sha256_lf", "cases"}
    assert {k: v for k, v in fresh.items() if k not in changed} == {k: v for k, v in data.items() if k not in changed}
    new, old = fresh["modules_sha256_lf"], data["modules_sha256_lf"]
    assert new.keys() == old.keys()
    assert {k for k in old if old[k] != new[k]} == {SELECTORS, "src/ls_prepost_mcp/result_entities.py"}
    for name, sha in new.items():
        assert sha == digest(ROOT / name)
    jobs = check_jobs(kind, data, fresh)
    assert jobs.isdisjoint(previous_jobs)
    return fresh, jobs
