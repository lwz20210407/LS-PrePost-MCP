"""Compare the same user-ID selections before and after the endpoint ownership repair."""
import hashlib
import io
import json
import re
import subprocess

import pytest

from tests.part_endpoint_evidence import OWNERSHIP, OWNERSHIP_HASH, ROOT, SOURCE_PAIRS, check_endpoint_source
from tests.test_entity_endpoint_owners import SOURCE
from tests.test_part_endpoint_handoff import candidates

EVIDENCE = ROOT / "docs/decisions/evidence/g03-part-endpoints/observations.json"
RECORD = json.loads(EVIDENCE.read_bytes())
TAGS = ("beam", "member", "shared", "exclude", "mixed", "beamset", "nodeset")
OLD, NEW = (RECORD["replays"][name] for name in ("d78x", "d79"))
FIELDS = ("query_entities", "create_entities", "mesh_ops")


def test_endpoint_sources_match_the_two_measured_revisions():
    raw = EVIDENCE.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "afc0f4abb82d7950e969ad0a9dd77fa19326561916a15385fc1615cd08a3cf9a"
    assert RECORD["native"] is RECORD["solver"] is False
    assert OLD["unchanged"] is NEW["unchanged"] is True
    assert OLD["pin"] == dict(
        head="e6d2221886e81b4b27db5124bc78af86e46e5f1a", tree="e6d54b322a8e2dd80aebfa013cc45d14103d2e72",
        snapshot="12646c9cf18c8da41d2a03a4e5287a1b620343f8db003c21e76cd6fc1c0e884c",
        count=1397, name="cont27-captureD78x",
    )
    assert NEW["pin"] == dict(
        head="ecfc14c6f4c1d07c3f37e2a2da76cbe507d22858", tree="92be993ce0bc340f26b38b9f4c44f9d261f8fe74",
        snapshot="7b8ed58792a1c93395e10d96bca548143c7dab713da67a0e654182cceb66b039",
        count=1401, name="cont27-captureD79",
    )
    before, after = OLD["modules"], NEW["modules"]
    assert after.keys() - before.keys() == {OWNERSHIP, "tests/test_part_endpoint_handoff.py"}
    assert after[OWNERSHIP] == OWNERSHIP_HASH
    assert {path: (token, after[path]) for path, token in before.items() if token != after[path]} == SOURCE_PAIRS
    for path, pair in SOURCE_PAIRS.items():
        check_endpoint_source(path, pair[0])
    if subprocess.check_output(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT).strip() == b"true":
        pytest.skip("Historical source verification needs Git objects")
    for capture in (OLD, NEW):
        pin = capture["pin"]
        tree = subprocess.check_output(["git", "rev-parse", pin["head"] + "^{tree}"], cwd=ROOT)
        assert tree.strip().decode() == pin["tree"]
        queries = "".join(f"{pin['head']}:{path}\n" for path in capture["modules"]).encode()
        blobs = io.BytesIO(subprocess.check_output(["git", "cat-file", "--batch"], input=queries, cwd=ROOT, timeout=30))
        for token in capture["modules"].values():
            _, kind, size = blobs.readline().split()
            assert kind == b"blob"
            assert hashlib.sha256(blobs.read(int(size)).replace(b"\r\n", b"\n")).hexdigest() == token
            assert blobs.read(1) == b"\n"
        assert not blobs.read()


def test_same_queries_preserve_the_counterexamples_and_fix_both_edit_routes():
    model = SOURCE.replace("*END", "*SET_BEAM_LIST\n99\n61\n*SET_NODE_LIST\n99\n55\n*END").encode()
    assert hashlib.sha256(model).hexdigest() == RECORD["model"]
    assert OLD["runs"].keys() == NEW["runs"].keys() == {"full", "compact"}
    jobs = set()
    errors = 0
    for profile in ("full", "compact"):
        for tag, (predicate, expected) in zip(TAGS, candidates(), strict=True):
            selector = dict(entity_type="node", predicate=predicate)
            assert RECORD["variants"][tag] == dict(selector=selector, ids=expected)
            earlier = OLD["runs"][profile][tag]
            fixed = NEW["runs"][profile][tag]
            assert set(earlier) == set(FIELDS)
            assert set(fixed) == set(FIELDS) | ({"prepare_native_program"} if tag == "shared" else set())
            for group in (earlier, fixed):
                for operation, row in group.items():
                    assert all(re.fullmatch("[a-f0-9]{64}", row[key]) for key in ("request", "response"))
                    jobs.add(row["macro"] if operation == "prepare_native_program" else row["job"])
                assert group["query_entities"]["ids"] == expected
                assert group["query_entities"]["status"] == "succeeded"
            for op in ("create_entities", "mesh_ops"):
                prior, current = earlier[op], fixed[op]
                assert current["status"] == "succeeded" and current["ids"] == expected
                assert re.fullmatch("[a-f0-9]{64}", current["output"])
                assert current["output"] == NEW["runs"]["full"][tag][op]["output"]
                if tag in TAGS[:4] and op == "create_entities":
                    assert prior["status"] == "failed" and "output" not in prior and prior["ids"] is None
                    assert prior["error"] == "FieldError: The selection is empty; no set created"
                elif tag in TAGS[:4]:
                    assert prior["status"] == "succeeded" and prior["ids"] == []
                    assert prior["output"] == RECORD["model"]
                elif tag == "mixed":
                    assert prior["status"] == "succeeded" and prior["ids"] == [44]
                    assert prior["output"] != current["output"]
                else:
                    assert prior["status"] == "succeeded" and prior["ids"] == expected
                    assert prior["output"] == current["output"]
                errors += prior["ids"] != expected
            if tag == "shared":
                query = fixed["query_entities"]
                assert query["owner"] == earlier["query_entities"]["owner"] == dict(
                    entity_type="node", entity_id=22, part_ids=[7, 8, 9, 10],
                    material_ids=[17, 18, 19, 20], coordinates=[1.0, 0.0, 0.0],
                )
                preview = fixed["prepare_native_program"]
                assert preview["query"] == query["job"]
                assert preview["bound"] == dict(job_id=query["job"], entity_type="node", entity_id=22)
                assert preview["program"] == NEW["runs"]["full"][tag]["prepare_native_program"]["program"]
    assert errors == 20 and len(jobs) == 86
    assert all(re.fullmatch("[a-f0-9]{32}", job) for job in jobs)
