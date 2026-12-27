"""Host stdio evidence for P05.3 and an independent persistence guard for partial edits."""

import hashlib
import json
import re
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import pytest

from ls_prepost_mcp.domain.model.operations import KeywordDeck, check_deck, edit_deck

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "docs/decisions/evidence/p05-cid-pid-guards/evidence.json"
RECORD = json.loads(ARCHIVE.read_bytes())
GUARDS = {
    "local-part": "Part ID 1 is already used",
    "include-part": "Part ID 4 is already used",
    "include-body": "Part ID 7 is already used",
    "batch-body": "Part ID 8 is already used",
    "zero-pid": "Nodal rigid-body PID must be positive",
    "negative-pid": "Nodal rigid-body PID must be positive",
    "oversize-pid": "Nodal rigid-body PID must be positive",
    "negative-cid": "SPC CID must be zero",
    "text-negative-cid": "SPC CID must be zero",
    "batch-negative-cid": "SPC CID must be zero",
    "unknown-cid": "Coordinate system CID 44 is not defined",
    "bad-units": "Declare the unit system",
    "bad-dofs": "SPC dofs must be degree-of-freedom names",
    "absent-curve": "Curve 6 is not defined",
}
CHECKS = {"input", "collision", "unresolved", "readback"}


# Named CNRB and coordinate fields are supplied by the optional pydyna extra.
# An installed but broken parser must still fail the full replay.
try:
    version("ansys-dyna-core")
except PackageNotFoundError:
    NAMED_FIELDS = False
else:
    NAMED_FIELDS = True

UNREADABLE = "FieldError: Cannot verify PID availability in unreadable parts or nodal rigid bodies"
REQUIRES_PID = {
    "local-part", "include-part", "include-body", "batch-body", "zero-pid", "negative-pid",
    "oversize-pid", "batch-negative-cid", "bad-units",
}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def test_two_separate_stdio_profiles_and_source_provenance():
    assert digest(ARCHIVE.read_bytes().replace(b"\r\n", b"\n")) == (
        "2eb11efa0f082e27b3c98a2e369ffa1b951244b456e8d5643d3d837abee2a0be"
    )
    assert RECORD["schema"] == 1 and RECORD["transport"] == "stdio" and RECORD["native"] is False
    assert RECORD["backend"] == "keyword-engine" and RECORD["source_count"] == 1181
    assert RECORD["head"] == "b946e7b515ffe656b47f4b25f36d8f148b241640"
    assert RECORD["tree"] == "f3fdeb79e4812d94d75025cc13fa8c25a0e22401"
    assert RECORD["snapshot"] == "56e84cec7e53f2d1d6753b0d173b2165d2ae8b1bf536475063dc1daefbe1212b"
    assert RECORD["precursor"] == "93218b8cfc4753a68d0b9e75ce1c3e53f45fe0e5"
    files = RECORD["source_files"]
    delta = {src for src, value in RECORD["precursor_files"].items() if files[src] != value}
    assert delta == {"src/ls_prepost_mcp/domain/model/operations.py"}
    # The stdio transport and entry points are the historical capture. Replay the engine below.
    for name in ("loads", "references", "operations", "deck"):
        path = f"src/ls_prepost_mcp/domain/model/{name}.py"
        assert digest((ROOT / path).read_bytes().replace(b"\r\n", b"\n")) == files[path]
    assert set(RECORD["requests"]) == set(GUARDS) | {"valid"}
    assert set(RECORD["profiles"]) == {"full", "compact"}
    ids, jobs, responses = set(), set(), set()
    for run in RECORD["profiles"].values():
        assert set(run["calls"]) == set(RECORD["requests"]) | CHECKS
        for label, record in run["calls"].items():
            for key in ("request_sha256", "reply_sha256"):
                assert re.fullmatch(r"[0-9a-f]{64}", record[key])
            responses.add(record["request_sha256"])
            if label in CHECKS:
                assert record["operation"] == "check_model" and record["status"] == "succeeded"
                assert "job_id" not in record
                assert record["ok"] is (label in {"input", "readback"})
                assert record["check_status"] == ("passed" if record["ok"] else "failed")
                continue
            assert record["operation"] == "create_entities" and re.fullmatch("[0-9a-f]{32}", record["job_id"])
            assert re.fullmatch("[0-9a-f]{64}", record["job_sha256"])
            ids.add(record["job_id"])
            jobs.add(record["job_sha256"])
    assert len(ids) == len(jobs) == 30 and len(responses) == 38


def source(tmp_path, extra=""):
    base = RECORD["fixture"]
    main = tmp_path / "main.k"
    main.write_bytes(base["main"].replace("*INCLUDE", extra + "*INCLUDE").encode("ascii"))
    (tmp_path / "child.k").write_bytes(base["include"].encode("ascii"))
    return main


def hashes(folder):
    return {f.name: digest(f.read_bytes()) for f in folder.iterdir()}


@pytest.mark.parametrize("label", GUARDS)
def test_each_bad_batch_fails_before_either_save(tmp_path, monkeypatch, label):
    def forbidden(*args, **kwargs):
        pytest.fail("Invalid entity batch reached persistence")

    main = source(tmp_path)
    before = hashes(tmp_path)
    monkeypatch.setattr(KeywordDeck, "save_as", forbidden)
    monkeypatch.setattr(KeywordDeck, "save_in_place", forbidden)
    edits = RECORD["requests"][label]
    result = edit_deck(str(main), edits, output_dir=str(tmp_path / "should-not-exist"))
    assert result["status"] == "failed" and result["written"] is False
    index = int(label in {"batch-body", "batch-negative-cid", "bad-units"})
    assert index == len(edits) - 1
    unavailable = not NAMED_FIELDS and label in REQUIRES_PID
    if unavailable:
        assert result["error"] == UNREADABLE
        assert result["failed_edit"] == result["applied_before_failure"] == 0
    else:
        assert result["error"].startswith("FieldError: " + GUARDS[label])
        assert result["failed_edit"] == index
        assert result["applied_before_failure"] == 2 * index
    assert hashes(tmp_path) == before
    for run in RECORD["profiles"].values():
        record = run["calls"][label]
        assert before == run["sources"]["base"]
        assert record["persistence_attempted"] is False and record["artifacts"] == 0
        assert record["job_files"] == ["job.json"] and record["check_status"] == "not_reported"
        assert record["error"].startswith("FieldError: " + GUARDS[label])
        assert record["failed_edit"] == index and record["applied_before_failure"] == 2 * index
        assert record["status"] == "failed"
        if not unavailable:
            for key in ("status", "failed_edit", "applied_before_failure", "error"):
                assert result[key] == record[key]


@pytest.mark.parametrize("label,variant,extra", [
    ("input", "base", ""),
    ("collision", "duplicate", "*CONSTRAINED_NODAL_RIGID_BODY\n7,0,1\n"),
    ("unresolved", "dangling", "*SET_PART_LIST\n12\n7\n"),
])
def test_shared_pid_namespace_does_not_make_a_body_a_mesh_part(tmp_path, label, variant, extra):
    result = check_deck(str(source(tmp_path, extra)), include_mesh=False)
    if not NAMED_FIELDS:
        refs = result["references"]
        assert result["complete"] is False and result["read_only"] is True
        assert refs["unverified_kinds"] == ["cnrb", "coordinate", "material", "section", "segment_set"]
        assert refs["unverified_dangling"] == 4
        assert refs["unchecked_blocks"] == {
            "*CONSTRAINED_NODAL_RIGID_BODY": 1 + int(label == "collision"), "*SECTION_SOLID": 1,
            "*MAT_ELASTIC": 1, "*SET_SEGMENT": 1, "*DEFINE_COORDINATE_SYSTEM": 2,
        }
        assert refs["dangling"] == int(label == "unresolved")
        assert refs["defined"]["part"] == 2 and "cnrb" not in refs["defined"]
        if label == "unresolved":
            assert result["ok"] is False and result["errors"][0]["sample"][0]["id"] == 7
        for run in RECORD["profiles"].values():
            assert hashes(tmp_path) == run["sources"][variant]
            archived = run["calls"][label]["references"]
            assert archived["duplicates"] == int(label == "collision")
            assert archived["dangling"] == int(label == "unresolved")
        return
    assert result["ok"] is (label == "input")
    for error in result["errors"]:
        for row in error["sample"]:
            for location in row.get("sites", [row]):
                location["file"] = Path(location["file"]).name
    for run in RECORD["profiles"].values():
        assert hashes(tmp_path) == run["sources"][variant]
        record = run["calls"][label]
        assert record["errors"] == result["errors"]
        for key, value in record["references"].items():
            assert result["references"][key] == value
    assert result["references"]["duplicates"] == int(label == "collision")
    assert result["references"]["dangling"] == int(label == "unresolved")


def test_valid_batch_preserves_input_and_writes_only_the_expected_cards(tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    main = source(base)
    before = hashes(base)
    output = tmp_path / "deck"
    result = edit_deck(str(main), RECORD["requests"]["valid"], output_dir=str(output))
    if not NAMED_FIELDS:
        assert result["status"] == "failed" and result["written"] is False and not output.exists()
        assert result["error"] == UNREADABLE
        assert result["failed_edit"] == result["applied_before_failure"] == 0
        assert hashes(base) == before
        return
    assert result["status"] == "succeeded" and result["written"] and not result["new_dangling"]
    assert before == hashes(base)
    assert (output / "child.k").read_bytes() == (base / "child.k").read_bytes()
    added = RECORD["fixture"]["added"]
    lines = [line.split() for line in added.splitlines() if not line.startswith("$")]
    assert lines == [
        ["*SET_NODE_LIST"], ["2"], ["3", "4"], ["*CONSTRAINED_NODAL_RIGID_BODY"], ["8", "0", "2"],
        ["*SET_NODE_LIST"], ["3"], ["5", "6"], ["*CONSTRAINED_NODAL_RIGID_BODY"], ["9", "0", "3"],
        ["*SET_NODE_LIST"], ["4"], ["7"], ["*BOUNDARY_SPC_SET"], ["4", "0", "1", "1", "1", "1", "1", "1"],
        ["*SET_NODE_LIST"], ["5"], ["8"], ["*BOUNDARY_SPC_SET"], ["5", "4", "1", "0", "0", "0", "1", "0"],
        ["*SET_NODE_LIST"], ["6"], ["8"], ["*LOAD_NODE_SET"], ["6", "3", "1", "-3.25"],
    ]
    assert (output / "main.k").read_bytes() == main.read_bytes().replace(b"*END", added.encode() + b"*END")
    result = check_deck(str(output / "main.k"), include_mesh=False)
    assert result["ok"] and not result["errors"]
    for run in RECORD["profiles"].values():
        assert run["outputs"] == hashes(output) and run["sources"]["base"] == before
        record = run["calls"]["valid"]
        assert record["status"] == "succeeded" and record["check_status"] == "passed"
        assert record["checks"] == ["edits_applied", "no_new_dangling_references", "saved_deck_reloads"]
        assert record["artifacts"] == 2 and record["job_files"] == ["deck/child.k", "deck/main.k", "job.json"]
        for key, value in run["calls"]["readback"]["references"].items():
            assert result["references"][key] == value
