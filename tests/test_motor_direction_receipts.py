"""Read-only check_model receipts for the same eleven motor decks before and after the fix."""

import hashlib
import json
import re
from pathlib import Path

import pytest

from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.joint_checks import rigid_bodies
from ls_prepost_mcp.domain.model.operations import check_deck

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence/p12-motor-direction/observations.json"
MULTIPLE = "joint_node_multiple_bodies"
EXPECTED = {
    "A": None, "B": None, "merged": None, "duplicate": None, "collapsed": "joint_zero_axis",
    "free": "joint_node_not_on_rigid_body", "third": "joint_side_split",
    "n1third": MULTIPLE, "n2third": MULTIPLE, "n3third": MULTIPLE, "n3both": MULTIPLE,
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def decks(lines):
    original = "\n".join(lines) + "\n"
    blank = original.replace("       210       211\n*CONSTRAINED_EXTRA", "       210\n*CONSTRAINED_EXTRA")
    left = blank.replace("       209\n*CONSTRAINED_EXTRA", "       209       211\n*CONSTRAINED_EXTRA")
    yield "B", original
    yield "A", left
    yield "free", blank
    yield "collapsed", original.replace(f"{210:8}{0.:16}{0.:16}{0.:16}", f"{210:8}{0.:16}{40.:16}{0.:16}")
    for case, pid, node in (
        ("third", 3, 211), ("n3third", 3, 211), ("n3both", 2, 211), ("duplicate", 1, 211),
        ("n1third", 3, 209), ("n2third", 3, 210), ("merged", 3, 211),
    ):
        extra = f"*CONSTRAINED_EXTRA_NODES_NODE\n{pid:10}{node:10}{0:10}\n"
        if case == "merged":
            extra += f"*CONSTRAINED_RIGID_BODIES\n{1:10}{3:10}\n"
        base = blank if case == "third" else left
        yield case, base.replace("*DEFINE_CURVE\n", extra + "*DEFINE_CURVE\n")


@pytest.fixture(scope="module")
def runs():
    raw = EVIDENCE.read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == "8cd41d24d7f6cb4c983d5cf9587bb41df670f3a70e0a9ddc823458f771cd60ef"
    data = json.loads(raw)
    assert not data["native"] and not data["solver"] and data["operation"] == "check_model"
    old, new = data["versions"]
    assert old["head"] == "d694781810934979c9b577628a641c2eea14635c" and old["source_count"] == 1496
    assert new["head"] == "051925d6df46bd9e68cbbd1d01eea7fdf98a7c0d" and new["source_count"] == 1500
    key = "src/ls_prepost_mcp/domain/model/joint_checks.py"
    assert old["sources"][key] == "22a398625ad7fa11e31e5b6998bbf03166305dee3341379da6df0a68f8a42956"
    assert new["sources"][key] == "50f2a61a3d75d7b7efb8f31c6ebbb182fc9c253b681943c701b9db73570cccfa"
    assert dict(old["sources"], **{key: new["sources"][key]}) == new["sources"]
    seen = set()
    for version in (old, new):
        assert len(version["cases"]) == 22
        for case in version["cases"]:
            assert case["job_id"] is None
            for identity in ("request", "reply"):
                assert re.fullmatch("[0-9a-f]{64}", case[identity])
                seen.add(case[identity])
    assert len(seen) == 88
    return data


@pytest.mark.parametrize("case", EXPECTED)
def test_replay_both_profiles_against_each_motor_deck(tmp_path, runs, case):
    variants = dict(decks(runs["fixture"]))
    assert variants.keys() == EXPECTED.keys() and len(set(variants.values())) == len(EXPECTED)
    model = tmp_path / "drive.k"
    raw = variants[case].encode("ascii")
    model.write_bytes(raw)
    # Independently resolve the two named sets, possible extra node and one explicit merge.
    lines = raw.decode("ascii").splitlines()
    owners = [set(), set(), set()]
    for i, line in enumerate(lines):
        if line == "*CONSTRAINED_EXTRA_NODES_SET":
            part, sid, unused = map(int, lines[i + 1].split())
            assert unused == 0 and part == sid == int(lines[i - 2])
            for node in map(int, lines[i - 1].split()):
                owners[node - 209].add(part)
        elif line == "*CONSTRAINED_EXTRA_NODES_NODE":
            part, node, unused = map(int, lines[i + 1].split())
            assert unused == 0
            owners[node - 209].add(part)
        elif line == "*CONSTRAINED_RIGID_BODIES":
            primary, secondary = map(int, lines[i + 1].split())
            for group in owners:
                if secondary in group:
                    group.remove(secondary)
                    group.add(primary)
    observed = list(map(sorted, owners))
    before, after = runs["versions"]
    old_error = "joint_nodes_not_coincident" if case == "collapsed" else None
    for version, error in ((before, old_error), (after, EXPECTED[case])):
        pair = [r for r in version["cases"] if r["kind"] == case]
        assert [r["profile"] for r in pair] == ["full", "compact"]
        for row in pair:
            assert row["model"] == sha(raw) and row["owner"] == observed
            assert row["error"] == error and row["checked"] == int(error is None)
            if error == MULTIPLE:
                node, = row["nodes"]
                assert node == 208 + int(case[1]) and len(observed[node - 209]) == 2
    assert model.read_bytes() == raw


@pytest.mark.parametrize("case", EXPECTED)
def test_current_joint_check_on_the_exact_motor_fixture(tmp_path, runs, case):
    pytest.importorskip("ansys.dyna.core")
    raw = dict(decks(runs["fixture"]))[case].encode("ascii")
    model = tmp_path / "drive.k"
    model.write_bytes(raw)
    pair = [r for r in runs["versions"][1]["cases"] if r["kind"] == case]
    bodies = rigid_bodies(KeywordDeck.load(model), read_only=True)
    assert not bodies.unverified
    for node, owners in enumerate(pair[0]["owner"], 209):
        assert bodies.of(node) == {("part", part) for part in owners}
    report = check_deck(str(model), include_mesh=True)
    assert not report["joints"]["not_checked"] and model.read_bytes() == raw
    assert report["joints"]["checked"] == int(EXPECTED[case] is None)
    assert [e["kind"] for e in report["errors"]] == ([EXPECTED[case]] if EXPECTED[case] else [])
    if EXPECTED[case] == MULTIPLE:
        detail, = report["errors"][0]["sample"]
        assert detail["nodes"] == pair[0]["nodes"] and detail["jid"] == 1
