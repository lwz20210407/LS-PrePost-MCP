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


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def check_pairs(kind):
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
    for path, sha in new.items():
        assert sha == digest(ROOT / path)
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
    return data, jobs
