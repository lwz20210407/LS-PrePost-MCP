"""Real stdio observations at both sides of the compatibility-argument change and the integration build."""
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from ls_prepost_mcp.operation_registry import OPERATIONS
from tests.server_policy_evidence import AFTER, BEFORE, GUARDED, MEASURED, SERVER, assert_server_extension

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / SERVER
BASE = ROOT / "docs/decisions/evidence"


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


def test_exact_alias_only_change_keeps_canonical_and_compact_registration():
    assert_server_extension(SOURCE, MEASURED)
    with pytest.raises(AssertionError):
        assert_server_extension(SOURCE, GUARDED)
    with pytest.raises(AssertionError):
        assert_server_extension(SOURCE.with_name("compact_server.py"), MEASURED)


def test_unsupported_legacy_contact_flag_was_dropped_and_is_now_rejected_via_stdio():
    body = (BASE / "i08-legacy-argument-check/stdio.json").read_bytes().replace(b"\r\n", b"\n")
    assert fingerprint(body) == "4367bee53c8533a63b9947f87eb919cc3c1028f9f99665f107275104ab9957b7"
    facts = json.loads(body)
    assert facts["schema"] == 1 and facts["type"] == "stdio" and facts["engine_started"] is False
    assert facts["canonical"] == sorted(op.name for op in OPERATIONS if op.name == op.target)
    assert facts["aliases"] == sorted(op.name for op in OPERATIONS if op.name != op.target)
    assert len(facts["canonical"]) == 25 and len(facts["aliases"]) == 142
    current = facts["source"]
    assert current["head"] == "426616d8770b2c9db0ccd2f9e13104891230b436" and current["count"] == 1295
    assert current["snapshot"] == "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7"
    heads = dict(prior=BEFORE, guard=AFTER, current=current["head"])
    history = json.loads((BASE / "q05-native-mpp/observations-d56.json").read_bytes())
    binary = json.loads((BASE / "q06-native-binout-refresh/binary-56.json").read_bytes())
    outputs = {
        "extract_history": history["runs"][0]["requests"][0]["history_csv_sha256"],
        "extract_database": [binary["runs"][0]["observations"][0]["reader_sha256"]],
    }
    assert len(facts["profiles"]) == 6
    expected = {(role, profile) for role in heads for profile in ("full", "compact")}
    names, schemas, inputs, known, job_ids = {}, {}, {}, set(), set()
    for session in facts["profiles"]:
        role = session["role"]
        source = session["source"]
        profile = session["profile"]
        expected.remove((role, profile))
        assert source["head"] == heads[role] and source["files"] == 340
        tree = subprocess.check_output(["git", "rev-parse", source["head"] + ":src"], cwd=ROOT)
        assert tree.decode().strip() == source["src"]
        assert source["server"] == (MEASURED if role == "prior" else GUARDED)
        assert session["native_executable"] is False
        assert session["listed"] == (167 if profile == "full" else 3)
        assert session["functions"] == names.setdefault(profile, session["functions"])
        assert session["schemas"] == schemas.setdefault(profile, session["schemas"])
        assert session["model"] == "c39fe5d5ab1da55f59dd242ac1575cc49e2d95c9b907e8e53d7512c17101a0ba"
        assert len(session["checked"]) == 6
        calls = {row["key"]: row for row in session["checked"]}
        for key, row in calls.items():
            assert row["arguments"] == inputs.setdefault(key, row["arguments"])
            assert row["tool"] == (row["operation"] if profile == "full" else "lspp_run_operation")
        clean, fault = calls["known"], calls["unsupported"]
        assert clean["operation"] == fault["operation"] == "validate_model_references"
        assert not clean["jobs"] and not fault["jobs"] and clean["rejected"] is False
        known.add(clean["response"])
        if role == "prior" and profile == "full":
            assert not fault["rejected"] and fault["response"] == clean["response"]
        else:
            assert fault["rejected"] and fault["field"] == "native_contact"
        for operation, digests in outputs.items():
            invalid, valid = calls[operation + "-unknown"], calls[operation]
            assert invalid["rejected"] and invalid["field"] == "not_a_parameter" and not invalid["jobs"]
            assert valid["csv"] == digests and not valid["rejected"]
            job, = valid["jobs"]
            assert job not in job_ids and len(job) == 32
            job_ids.add(job)
    assert not expected and len(known) == 1 and len(job_ids) == 12
