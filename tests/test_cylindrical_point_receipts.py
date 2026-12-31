"""P12. Rebuild the exact non-rigid point and rigid cylinder inputs for all 60 check_model calls."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

from ls_prepost_mcp.domain.model.operations import check_deck

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "docs/decisions/evidence/p12-cylindrical-point/observations.json"
AXIS = dict(n1=201, n2=209, n4=210)
POINT = dict(ok=True, complete=True, checked=1, nodes=AXIS, body_a=None, body_b=["part", 2],
             constrained_dof=2, free=["translation along the N2-N4 axis"])
ORDINARY = dict(ok=True, complete=True, checked=1, nodes=dict(AXIS, n3=205), body_a=["part", 1], body_b=["part", 2],
                constrained_dof=4, free=["rotation about the N1-N3 axis", "translation along it"])
FAIL = dict(ok=False, complete=True, checked=0)
EMPTY = dict(FAIL, error="joint_side_split", nodes=[], owners={})
STABLE = {
    "free2": dict(FAIL, error="joint_node_not_on_rigid_body", nodes=[209]),
    "free4": dict(FAIL, error="joint_node_not_on_rigid_body", nodes=[210]),
    "missing4": dict(FAIL, error="joint_nodes_missing"),
    "unknown4": dict(FAIL, complete=False, unverified="N4 missing", error="dangling_references", nodes=[299]),
    "ordinary": ORDINARY,
}
CURRENT = {
    **STABLE, "valid": POINT, "blank": POINT, "merged": POINT,
    "gap": dict(FAIL, error="joint_nodes_not_coincident", nodes=[201, 209], gap=1.0),
    "small_gap": dict(POINT, warning="joint_nodes_not_coincident"),
    "collapsed": dict(FAIL, error="joint_zero_axis"),
    "split": dict(FAIL, error="joint_side_split", nodes=[209, 210],
                  owners={"209": [["part", 2]], "210": [["part", 1]]}),
    "point_a": dict(ok=True, complete=False, checked=0, unverified="N1 rigid"),
    "point_b": dict(ok=True, complete=True, checked=0, warning="joint_same_body"),
    "multiple": dict(FAIL, error="joint_node_multiple_bodies", nodes=[209],
                     owners={"209": [["part", 1], ["part", 2]]}),
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def deck_bytes(data, name):
    base = data["fixture"]
    assert base["line_ending"] == "CRLF"
    return ("\r\n".join([*base["prefix"], *base["variants"][name]]) + "\r\n").encode("ascii")


@pytest.fixture(scope="module")
def measurements():
    raw = RECORD.read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == "277136f05fdc6c613aba18606c13bb9c8bfd4de051226bf2aeea37880401f231"
    data = json.loads(raw)
    assert data["operation"] == "check_model" and not data["native"] and not data["solver"]
    assert data["driver"] == "c0f6134dcec752b50a0cb0aeb5228b1f0783ff34f50d211c384b8208077afaef"
    assert set(data["fixture"]["variants"]) == set(CURRENT)
    old, new = data["versions"]
    assert old["head"] == "5701631a1d66aebdd7980012a422eeebccc0dfe4" and old["source_count"] == 1504
    assert old["receipts"] == "6f731524f44f90c785b2845b168ce983e2bc171f71c459196601e00be1f1bdea"
    assert new["head"] == "fa95be45cdcd25868549bc2e7f4ec1ce3fc82162" and new["source_count"] == 1513
    assert new["snapshot"] == "b4b262112a57f4af645666f0b5c98c359f731d9c2aee7654bf27df47124a5580"
    path = "src/ls_prepost_mcp/domain/model/joint_checks.py"
    assert old["sources"][path] == "50f2a61a3d75d7b7efb8f31c6ebbb182fc9c253b681943c701b9db73570cccfa"
    assert new["sources"][path] == "9fe1f2426beae438f43a25e6bbc3be767e00ac2145b51e72999fbdb823248c82"
    assert new["sources"] == {**old["sources"], path: new["sources"][path]}
    return data


def test_archived_check_sources_in_both_revisions(measurements):
    shallow = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT,
                             capture_output=True, text=True, timeout=15)
    if shallow.returncode or shallow.stdout.strip() == "true":
        pytest.skip("Source verification requires the two historical P12 revisions")
    for version in measurements["versions"]:
        for rel, token in version["sources"].items():
            assert token == sha(subprocess.check_output(["git", "show", version["head"] + ":" + rel],
                                                        cwd=ROOT, timeout=15))


def test_both_stdio_profiles_cover_the_same_fifteen_distinct_decks(measurements):
    seen = set()
    models = {name: sha(deck_bytes(measurements, name)) for name in CURRENT}
    assert len(set(models.values())) == 15
    for i, version in enumerate(measurements["versions"]):
        assert len(version["cases"]) == 30
        actual = set()
        for case in version["cases"]:
            key = case["name"]
            assert case["model"] == models[key]
            assert case["observed"] == (CURRENT[key] if i else STABLE.get(key, EMPTY)), key
            actual.add((case["profile"], key))
            for item in ("request", "reply"):
                assert re.fullmatch(r"[a-f0-9]{64}", case[item])
                if case[item] in seen:
                    assert i and item == "reply" and key == "point_a"
                    assert case[item] == "4ce4b792df8f966051982d3a1a601d798596d80abcb1af04639cd4fbf12080c9"
                seen.add(case[item])
        assert actual == {(profile, key) for profile in ("full", "compact") for key in CURRENT}
    assert len(seen) == 119


@pytest.mark.parametrize("name", CURRENT)
def test_current_static_results_on_each_archived_input(tmp_path, measurements, name):
    pytest.importorskip("ansys.dyna.core")
    model = tmp_path / "joint.k"
    raw = deck_bytes(measurements, name)
    model.write_bytes(raw)
    report = check_deck(str(model), include_mesh=True)
    assert raw == model.read_bytes()
    wanted = CURRENT[name]
    for key in ("complete", "ok"):
        assert report[key] is wanted[key]
    assert report["joints"]["checked"] == wanted["checked"] and not report["joints"]["not_checked"]
    assert [e["kind"] for e in report["errors"]] == ([wanted["error"]] if "error" in wanted else [])
    assert len(report["warnings"]) == int("warning" in wanted)
    if wanted["checked"]:
        joint, = report["joints"]["summary"]
        assert joint["jid"] == 7 and joint["kind"] == "CYLINDRICAL"
        for key in ("body_a", "body_b", "constrained_dof", "free", "nodes"):
            assert json.loads(json.dumps(joint[key])) == wanted[key]
    elif "owners" in wanted:
        detail, = report["errors"][0]["sample"]
        assert detail["nodes"] == wanted["nodes"] and json.loads(json.dumps(detail["owners"])) == wanted["owners"]
