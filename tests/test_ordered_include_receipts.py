"""P04.4. Independently audited ordinary INCLUDE captures of a nonascending node LIST."""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OBS = ROOT / "docs/decisions/evidence/p04-include-order/observations.json"


def digest(file):
    return hashlib.sha256(file.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_ordinary_include_public_profiles_match_and_retain_original_wrapper_failure():
    assert digest(OBS) == "fc2c2e2c8dda227649ef4bbc694f46bfa3d78d3eb48a4638ebca8a46a044eae2"
    data = json.loads(OBS.read_bytes())
    assert data["measured_source"]["head"] == "6532411de3e17d30b90b076a23459323bff0e3fe"
    assert data["measured_source"]["snapshot"] == "1393d1750c35617d66e92f61ae9dafca262246d905a074e42438c7035c5f693f"
    assert not data["solver_executed"]
    full, compact = data["cases"]
    assert full["inputs"] == compact["inputs"] and full["outputs"] == compact["outputs"]
    assert full["offline_sha256"] == compact["offline_sha256"]
    assert full["launcher_sha256"] != compact["launcher_sha256"]
    assert len(full["inputs"]) == len(full["outputs"]) == 4
    changed = [key for key, token in full["inputs"].items() if full["outputs"][key] != token]
    assert changed == ["mainboltaexpl.k"]
    assert full["outputs"][changed[0]] == "409e2754a3ee7ef3925f1ec825948295f395f084b141c3bf56473868c215038e"
    ids = set()
    for profile, case in zip(("full", "compact"), data["cases"], strict=True):
        assert case["profile"] == profile and case["version"] == "4.13"
        assert case["original_launcher_completed"] is (profile == "compact")
        assert case["totals"] == [1946, 1341, 3] and not case["native_internal_order_checked"]
        assert case["sid"] == 602 and case["sids"] == [120, 110, 20, 10]
        assert case["operand_sizes"] == [21, 49, 17, 45]
        assert sum(case["operand_sizes"]) == case["members"] == 132
        proof = case["proof"]
        assert proof["members_sha256"] == "0f4a1345a514118a7ebf1ba5e821472e2c3ee13ff8981de2bc2abe3bd0479964"
        for name, token in case["source_sha256_lf"].items():
            assert digest(ROOT / name) == token
        assert len(proof["jobs"]) == len(case["host_jobs"]) == len(case["native_sha256"]) == 2
        for uid in proof["jobs"] + case["host_jobs"]:
            assert re.fullmatch("[0-9a-f]{32}", uid) and uid not in ids
            ids.add(uid)
    assert len(ids) == 8
