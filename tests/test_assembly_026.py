"""Offline tests of the source-specific instance oracle and negative controls."""

import hashlib
import struct
from copy import deepcopy
from pathlib import Path

import pytest

from examples.workflows import assembly_026 as assembly


def fixture():
    nodes = {i: {"candidate_xyz": [0.01 * i, 0.0, 1.0]} for i in range(1, 13)}
    rows = [[i, *v["candidate_xyz"]] for i, v in nodes.items()]
    elements = {
        ("shell", 1): dict(family="shell", user_id=1, part_id=3, node_ids=[1, 2, 3, 4]),
        ("shell", 1001): dict(family="shell", user_id=1001, part_id=4, node_ids=[9, 10, 11, 12]),
        ("solid", 1): dict(family="solid", user_id=1, part_id=1001, node_ids=list(range(1, 9))),
    }
    return nodes, elements, rows, {"shell": 2, "solid": 3}, [3, 4, 1001]


def test_same_number_requires_an_explicit_family():
    _, elements, *_ = fixture()
    assert assembly._lookup(elements, 1, "shell")["part_id"] == 3
    assert assembly._lookup(elements, 1, "solid")["part_id"] == 1001
    assert assembly._lookup(elements, 1001, None)["part_id"] == 4
    for eid in [1, 77]:
        with pytest.raises(ValueError, match="ambiguous"):
            assembly._lookup(elements, eid, None)


def test_independent_typed_membership_packing():
    digests, residual = assembly._digests(*fixture())
    payload = struct.pack("!12q", 2, 3, 1, 1, 2, 4, 1, 1001, 3, 1001, 1, 1)
    assert digests["part_membership"] == hashlib.sha256(payload).hexdigest() and residual == 0


@pytest.mark.parametrize("fault,field", [
    ("swapped_parts", "part_membership"), ("wrong_domain", "part_membership"),
    ("flipped_shell", "connectivity"), ("coordinate_below_tolerance", "coordinates"),
])
def test_each_changed_assignment_invalidates_the_full_digest(fault, field):
    original, _ = assembly._digests(*fixture())
    args = fixture()
    _, elements, rows, types, _ = args
    if fault == "swapped_parts":
        elements["shell", 1]["part_id"], elements["shell", 1001]["part_id"] = 4, 3
    if fault == "wrong_domain":
        types["shell"], types["solid"] = types["solid"], types["shell"]
    if fault == "flipped_shell":
        elements["shell", 1]["node_ids"].reverse()
    if fault == "coordinate_below_tolerance":
        rows[0][1] += 1e-8
    changed, _ = assembly._digests(*args)
    assert {k for k in original if original[k] != changed[k]} == {field}


@pytest.mark.parametrize("fault", ["duplicates", "missing", "invalid_conn", "domain", "coords", "missing_type", "parts"])
def test_invalid_registry_is_rejected(fault):
    args = fixture()
    _, elements, rows, types, parts = args
    if fault == "duplicates":
        rows[1] = rows[0]
    if fault == "missing":
        rows.pop()
    if fault == "invalid_conn":
        elements["solid", 1]["node_ids"][0] = 99
    if fault == "domain":
        elements["shell", 1]["family"] = "solid"
    if fault == "coords":
        rows[0][1] += 0.1
    if fault == "missing_type":
        types.pop("solid")
    if fault == "parts":
        parts.remove(4)
    with pytest.raises(ValueError):
        assembly._digests(*args)


@pytest.mark.parametrize("fault", ["exe", "version", "config", "unverified", "wrong_status", "wrong_response"])
def test_native_receipts_cannot_be_mixed(fault):
    process = {"argv": ["same.exe"], "configuration": {"source_sha256": "a"},
               "capabilities": {"file_version": "4.10.0.1"}}
    receipt = {"file_version": "4.10.0.1", "source_config_sha256": "a",
               "status": "succeeded", "check_status": "passed", "response_ok": True}
    other = deepcopy(process)
    assert assembly._match_version(process, other, [receipt]) == receipt
    if fault == "exe":
        other["argv"][0] = "different.exe"
    if fault == "version":
        other["capabilities"]["file_version"] = "4.13.0.1"
    if fault == "config":
        other["configuration"]["source_sha256"] = "other"
    if fault == "unverified":
        receipt["status"] = "unverified"
    if fault == "wrong_status":
        receipt["check_status"] = "failed"
    if fault == "wrong_response":
        receipt["response_ok"] = False
    with pytest.raises(ValueError):
        assembly._match_version(process, other, [receipt])


def test_pinned_direct_reference_and_wrong_source_rejection(tmp_path):
    data, receipts = assembly._reference()
    assert data["counts"] == {"nodes": 797, "elements": 690, "states": 1}
    assert {r["version"] for r in receipts} == {"4.10", "4.11", "4.12", "4.13"}
    main = tmp_path / "main.k"
    main.write_bytes(b"*KEYWORD\n*NODE\n1,0,0,0\n*END\n")
    with pytest.raises(ValueError, match="exact reviewed"):
        assembly._source(Path(main), data)
