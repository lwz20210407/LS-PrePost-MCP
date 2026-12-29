"""Cross-check actual contact references and every exported dense penetration vector."""

import hashlib
import json
import re
from pathlib import Path

import pytest

from tests.test_dense_correction_replay import dense_input, read

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"
RECEIPT = EVIDENCE / "p06-contact-creation/checks-d83.json"
SOURCE = EVIDENCE / "p06-contact-creation/evidence.json"


def digest(content):
    return hashlib.sha256(content).hexdigest()


def capture():
    raw = RECEIPT.read_bytes().replace(b"\r\n", b"\n")
    assert digest(raw) == "61bc5437ff38797ef49f3bae18e82721d28e77856860c9d73aaac456baf12f24"
    data = json.loads(raw)
    assert data["source"]["head"] == "6532411de3e17d30b90b076a23459323bff0e3fe"
    return data


def test_contact_side_reference_matrix():
    evidence = capture()["refs"]
    archive = json.loads(SOURCE.read_bytes())
    pending = dict(evidence["cases"])
    assert len(archive["cards"]) == 33 and len(pending) == 95
    for label, card in archive["cards"].items():
        assert pending.pop(label + "/ok") == [
            archive["runs"]["full"]["calls"][label]["saved_sha256"], None, None
        ]
        family, left, right = label.split("-")
        for side, kind in (("a", left), ("b", right)):
            if kind in ("none", "all"):
                continue
            sha, declared, field = pending.pop(label + "/" + side)
            assert re.fullmatch("[a-f0-9]{64}", sha) and declared == kind
            assert field == ("ssid" if family == "automatic_single_surface" else "surf" + side)
            assert card["fixed_rows"][0] == "*CONTACT_" + family.upper() + "_ID"
    assert not pending
    traces = set()
    for phase, failures in (("initial", 2), ("recheck", 0)):
        profiles = evidence[phase]["profiles"]
        assert set(profiles) == {"full", "compact"}
        for result in profiles.values():
            assert result["calls"] == 190 and result["failed_field_assertions"] == failures
            traces.add(result["receipts"])
    assert len(traces) == 4


def test_dangling_side_ids_are_detected_on_the_captured_decks(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    from examples.workflows.fixture_roundtrip import fixture
    from ls_prepost_mcp.config import Settings
    from ls_prepost_mcp.domain.model.operations import edit_deck
    from ls_prepost_mcp.service import Service

    source = json.loads(SOURCE.read_bytes())
    service = Service(Settings(tmp_path / "jobs", allowed_roots=(tmp_path,)))
    path = tmp_path / "input.k"
    path.write_bytes(fixture())
    for stage in ("renumber", "setup"):
        target = tmp_path / stage
        assert edit_deck(str(path), source[stage], output_dir=str(target))["written"]
        path = target / "input.k"
    for key, (expected, kind, field) in capture()["refs"]["cases"].items():
        label, side = key.split("/")
        canonical = tmp_path / label / "input.k"
        if not canonical.exists():
            edits = [source["requests"][label]]
            assert edit_deck(str(path), edits, output_dir=str(canonical.parent))["written"]
        raw = canonical.read_bytes()
        if kind:
            line = source["cards"][label]["fixed_rows"][2].encode("ascii") + b"\n"
            pos = {"a": 0, "b": 10}[side]
            raw = raw.replace(line, line[:pos] + b"    987654" + line[pos + 10:])
        assert digest(raw) == expected
        check = tmp_path / "probe.k"
        check.write_bytes(raw)
        compatible = service.validate_model_references(str(check))["data"]
        current = service.check_model(str(check), include_mesh=False)["data"]
        assert compatible["valid_within_scope"] is current["ok"] is (kind is None)
        assert current["complete"] and compatible["contact_references"]["complete"]
        assert current["references"]["dangling"] == int(kind is not None)
        if kind:
            error, = compatible["errors"]
            assert (error["field"], error["target"], error["ids"]) == (field, kind, [987654])
            target, = current["errors"][0]["sample"]
            assert (target["field"], target["kind"], target["id"]) == (field, kind, 987654)
        assert check.read_bytes() == raw


def test_every_dense_node_is_checked_even_beyond_the_inline_preview():
    rows = read()["vectors"]
    a = {29001 + 11 * i for i in range(144)}
    b = {8001 + 7 * (169 + 13 * j + i) for j in range(1, 12) for i in range(1, 12)}
    assert len(rows) == len(a | b) == 265 and {row["node"] for row in rows} == a | b
    vectors = []
    for row in rows:
        x, y, z = row["vector"]
        assert x == y == 0 and z == (-.12499 if row["node"] in a else .12499)
        vectors.append(f"{row['node']:10d}{x:16.6f}{y:16.6f}{z:16.6f}\r\n")
    overlap = dense_input()
    gap = overlap.replace(b"    -0.125000000", b"     0.125000000").replace(b"     0.875000000", b"     1.125000000")
    assert sum(x != y for x, y in zip(overlap.splitlines(), gap.splitlines(), strict=True)) == 288
    runs = capture()["dense"]
    assert set(runs) == {"410", "411", "412", "413", "414"}
    jobs = set()
    for version, row in runs.items():
        assert row["overlap"]["vectors"] == digest("".join(vectors).encode("ascii"))
        for name, deck, n, peak in (("overlap", overlap, 265, .12499), ("gap", gap, 0, 0)):
            result = row[name]
            assert result["input"] == digest(deck)
            assert result["sides"] == ({"A": 144, "B": 121} if n else {"A": 0, "B": 0})
            assert result["preview"] == min(n, 100)
            assert result["host_complete"] is result["reverse_complete"] is (not n)
            assert len(result["passes"]) == (2 if n else 1)
            for run in result["passes"]:
                assert run["file_version"] == f"4.{version[1:]}.0.1"
                assert run["max_depth"] == peak and run["count"] == n
                assert run["exit"] == 0 and run["engine"] == "unverified"
                assert re.fullmatch("[a-f0-9]{32}", run["job_id"]) and run["job_id"] not in jobs
                jobs.add(run["job_id"])
    assert len(jobs) == 15
