"""Audit new G03 pairs without relabeling earlier measurements as current runs."""

import hashlib
import json
import re
from pathlib import Path

from tests.embedded_registry_evidence import BRIDGE, before_registry_guards
from tests.part_endpoint_evidence import check_endpoint_source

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


SEGMENT = EV / "g03-segment-scope"
SEGMENT_TREE = "f3fdeb79e4812d94d75025cc13fa8c25a0e22401"
SEGMENT_SOURCE = dict(
    actual_git_head="b946e7b515ffe656b47f4b25f36d8f148b241640", working_tree_dirty=False,
    git_diff_sha256=hashlib.sha256(b"").hexdigest(),
    source_snapshot_sha256="56e84cec7e53f2d1d6753b0d173b2165d2ae8b1bf536475063dc1daefbe1212b",
)
SEGMENT_SHA = {
    "states": "6e26aa2a8e511b2edb0f1dc27227385f273a96c5a8a39eae6c7156fd8b906b99",
    "surface": "f273182d06fd515cf3db2e3f06adde4bdf70f46da056f4d5484ed01f900903dc",
}


PAIRED = EV / "g03-paired-replay"
PAIRED_TREE = "1b8766b823bb8d0c540e29963d7f20186c2da3e8"
PAIRED_SOURCE = dict(
    actual_git_head="565bf203fb9d52a31c2a74469a995b75749d2b52", working_tree_dirty=False,
    git_diff_sha256=hashlib.sha256(b"").hexdigest(),
    source_snapshot_sha256="1c7846ba41f1a3025375a80cb9d035d254c9bf37e3156708bb9abc7cdcbbeaf4",
)
PAIRED_SHA = {
    "states": "51b879bf04e78768f47e5008b5b5b880677cbfccf88a5d67e083f87d35015367",
    "surface": "eccb00ee73ff3b59ed5c9cac341f4afee19207b5cfdd77411b30ac5594e85489",
}


PID = EV / "g03-pid-scope"
PID_TREE = "576dbf519536ddabd1978c8104509c5c2a1095e9"
PID_SOURCE = dict(
    actual_git_head="e2d2d955d80acf9cccbd96d9871aa30ef209c9cc", working_tree_dirty=False,
    git_diff_sha256=hashlib.sha256(b"").hexdigest(),
    source_snapshot_sha256="161e6cceee604cae07299cf59851a2c5bffb7addd3d077eb8d6e87eafa89b5a8",
)
PID_SHA = {
    "states": "7df0c5e009f129a4903a99e63e4f5b291fa1a8f13e30fa28b0e1c6ab4f87de3d",
    "surface": "dd156e640a77c392af5f7f974642b7faa4884032bf613968ff5b7f3fdbb39f33",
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


def check_feature_pairs(kind):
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
    jobs = check_jobs(kind, data, fresh)
    assert jobs.isdisjoint(previous_jobs)
    return fresh, jobs


def check_segment_pairs(kind):
    prior, prior_jobs = check_feature_pairs(kind)
    path = SEGMENT / f"{kind}.json"
    assert digest(path) == SEGMENT_SHA[kind]
    data = json.loads(path.read_bytes())
    assert data["schema"] == 4 and data["source_file_count"] == 1181
    assert data["tree"] == SEGMENT_TREE and data["measured_source"] == SEGMENT_SOURCE
    assert data["previous_sha256_lf"] == FEATURE_SHA[kind]
    varied = {"schema", "source_file_count", "previous_sha256_lf", "tree", "measured_source",
              "modules_sha256_lf", "cases"}
    assert {k: v for k, v in data.items() if k not in varied} == {k: v for k, v in prior.items() if k not in varied}
    new, old = data["modules_sha256_lf"], prior["modules_sha256_lf"]
    assert new.keys() == old.keys()
    assert {k for k in old if old[k] != new[k]} == {SELECTORS, "examples/workflows/selector_states.py"}
    jobs = check_jobs(kind, prior, data)
    assert jobs.isdisjoint(prior_jobs)
    return data, jobs


def check_paired(kind):
    prior, prior_jobs = check_segment_pairs(kind)
    path = PAIRED / f"{kind}.json"
    assert digest(path) == PAIRED_SHA[kind]
    data = json.loads(path.read_bytes())
    assert data["schema"] == 5 and data["source_file_count"] == 1226
    assert data["tree"] == PAIRED_TREE and data["measured_source"] == PAIRED_SOURCE
    assert data["previous_sha256_lf"] == SEGMENT_SHA[kind]
    varied = {"schema", "source_file_count", "previous_sha256_lf", "tree", "measured_source",
              "modules_sha256_lf", "cases"}
    assert {k: v for k, v in data.items() if k not in varied} == {k: v for k, v in prior.items() if k not in varied}
    new, old = data["modules_sha256_lf"], prior["modules_sha256_lf"]
    assert new.keys() == old.keys()
    assert {k for k in old if old[k] != new[k]} == {ENTITY}
    jobs = check_jobs(kind, prior, data)
    assert jobs.isdisjoint(prior_jobs)
    return data, jobs


def check_state_source(name, token):
    # This host-only state replay predates the two embedded array guards.
    if name == BRIDGE:
        assert hashlib.sha256(before_registry_guards(ROOT / name)).hexdigest() == token
    else:
        check_endpoint_source(name, token)


def check_pairs(kind):
    prior, prior_jobs = check_paired(kind)
    path = PID / f"{kind}.json"
    assert digest(path) == PID_SHA[kind]
    data = json.loads(path.read_bytes())
    assert data["schema"] == 6 and data["source_file_count"] == 1240
    assert data["tree"] == PID_TREE and data["measured_source"] == PID_SOURCE
    assert data["previous_sha256_lf"] == PAIRED_SHA[kind]
    varied = {"schema", "source_file_count", "previous_sha256_lf", "tree", "measured_source",
              "modules_sha256_lf", "cases"}
    assert {k: v for k, v in data.items() if k not in varied} == {k: v for k, v in prior.items() if k not in varied}
    new, old = data["modules_sha256_lf"], prior["modules_sha256_lf"]
    assert new.keys() == old.keys()
    assert {k for k in old if old[k] != new[k]} == {SELECTORS}
    checked = check_state_replay(data)[0]["modules_sha256_lf"] if kind == "states" else new
    verify = check_state_source if kind == "states" else check_endpoint_source
    for name, token in checked.items():
        verify(name, token)
    jobs = check_jobs(kind, prior, data)
    assert jobs.isdisjoint(prior_jobs)
    return data, jobs


def check_state_replay(prior):
    path = EV / "g03-scope-edit/states.json"
    assert digest(path) == "fb9f5073bd3307d9ff4f040b325a7a77c51a25399d0df1a49c6b2babae5e638c"
    data = json.loads(path.read_bytes())
    assert data["schema"] == 7 and data["source_file_count"] == 1333
    assert data["previous_sha256_lf"] == PID_SHA["states"]
    assert data["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert data["measured_source"] == dict(
        PID_SOURCE, actual_git_head="ee5d35c810e1eec60c47a9795940f082dfe33741",
        source_snapshot_sha256="ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1",
    )
    assert data.keys() == prior.keys()
    assert {k for k in data if data[k] != prior[k]} == {
        "schema", "source_file_count", "previous_sha256_lf", "tree", "measured_source", "modules_sha256_lf", "cases",
    }
    new, old = data["modules_sha256_lf"], prior["modules_sha256_lf"]
    assert new.keys() == old.keys()
    assert {k for k in old if old[k] != new[k]} == {"src/ls_prepost_mcp/embedded.py"}
    return data, check_jobs("states", prior, data)
