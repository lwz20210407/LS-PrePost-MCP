"""P06 creation covers five keyword families. Native Contact Check has a narrower scope."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from examples.workflows.fixture_roundtrip import fixture
from ls_prepost_mcp.domain.model.operations import check_deck, edit_deck

PROJECT = Path(__file__).resolve().parents[1]
ARCHIVE = PROJECT / "docs/decisions/evidence/p06-contact-creation/evidence.json"
DATA = json.loads(ARCHIVE.read_bytes())
TWO_SIDED = {"automatic_surface_to_surface", "eroding_surface_to_surface", "tied_surface_to_surface_offset"}
A = {"part": [42, 3], "part_set": [71, 2], "segment_set": [72, 0]}
B = {"part": [21, 3], "part_set": [83, 2], "segment_set": [84, 0]}
SINGLE = {"all": [0, 5], "part": [42, 3], "part_set": [91, 2]}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def test_capture_is_host_only_and_every_source_response_and_job_is_pinned():
    assert sha(ARCHIVE.read_bytes().replace(b"\r\n", b"\n")) == (
        "01ad1cceaf20191887902b58564bfed5c543a173de71d4cefd5a43f3f031443c"
    )
    assert DATA["task"] == "P06" and DATA["native"] is False and DATA["transport"] == "stdio"
    assert DATA["endpoint"] == "create_entities" and sha(fixture()) == DATA["fixture_sha256"]
    src = DATA["source"]
    assert src["head"] == "65c6664aa31bd18ea0d82a476e1b49158b7da6cd"
    assert src["tree"] == "6361b011f11d0a5d4bbb301c132638fed6a5238c"
    assert src["snapshot"] == "4fe13d201ff17c7627394d750de59fbe4b58796e8fdab86a9abd84b515731937"
    assert src["count"] == 1188 and src["dirty"] is False
    for name in ("contacts", "references", "operations", "deck", "geometry", "sets"):
        path = f"src/ls_prepost_mcp/domain/model/{name}.py"
        assert sha((PROJECT / path).read_bytes().replace(b"\r\n", b"\n")) == src["files"][path]
    assert len(DATA["cards"]) == 33 and len(DATA["errors"]) == 16
    assert set(DATA["requests"]) == set(DATA["cards"]) | set(DATA["errors"])
    assert set(DATA["runs"]) == {"full", "compact"}
    ids, manifests, requests = set(), set(), set()
    for profile in DATA["runs"].values():
        calls = profile["calls"]
        assert set(calls) == (set(DATA["requests"]) | {"baseline", "renumber", "sets"}
                              | {tag + "-references" for tag in DATA["cards"]})
        for key, row in calls.items():
            for name in ("request_sha256", "response_sha256"):
                assert re.fullmatch("[0-9a-f]{64}", row[name])
            requests.add(row["request_sha256"])
            assert row["status"] == ("failed" if key in DATA["errors"] else "succeeded")
            assert row["check"] == ("not_reported" if key in DATA["errors"] else "passed")
            if key == "baseline" or key.endswith("-references"):
                assert "job_id" not in row
                continue
            assert re.fullmatch("[0-9a-f]{32}", row["job_id"])
            assert re.fullmatch("[0-9a-f]{64}", row["manifest_sha256"])
            ids.add(row["job_id"])
            manifests.add(row["manifest_sha256"])
            if key in DATA["errors"]:
                assert "saved_sha256" not in row and DATA["errors"][key].startswith("FieldError: ")
            else:
                assert row["saved_sha256"] == DATA["runs"]["full"]["calls"][key]["saved_sha256"]
    assert len(requests) == 170 and len(ids) == len(manifests) == 102


def test_card_columns_are_independent_of_keyword_reader_and_target_ordinals():
    expected = {(f, a, b) for f in TWO_SIDED for a in A for b in B}
    expected.update(("automatic_single_surface", a, "none") for a in SINGLE)
    expected.update(("automatic_nodes_to_surface", "node_set", b) for b in B)
    assert {"-".join(combo) for combo in expected} == set(DATA["cards"])
    for recipe, key_a, key_b in expected:
        label = "-".join((recipe, key_a, key_b))
        op, card = DATA["requests"][label], DATA["cards"][label]
        a = SINGLE[key_a] if recipe == "automatic_single_surface" else (
            [31, 4] if recipe == "automatic_nodes_to_surface" else A[key_a])
        b = B.get(key_b)
        assert card["sides"] == {"a": a, "b": b}
        assert op["a"] == ("all" if key_a == "all" else {key_a: a[0]})
        assert op.get("b") == ({key_b: b[0]} if b else None)
        rows = card["fixed_rows"]
        assert rows[0] == card["keyword"] == "*CONTACT_" + recipe.upper() + "_ID"
        assert int(rows[1][:10]) == op["cid"] and rows[1][10:] == op["title"]
        sides = [int(v) if (v := rows[2][i:i + 10].strip()) else None for i in range(0, 40, 10)]
        assert sides == [a[0], b[0] if b else None, a[1], b[1] if b else None]
        if recipe == "tied_surface_to_surface_offset":
            assert not rows[3][:20].strip() and not op["params"]
        else:
            assert float(rows[3][:10]) == op["params"]["fs"] == .15
            assert float(rows[3][10:20]) == op["params"]["fd"] == .12
        if recipe == "eroding_surface_to_surface":
            assert len(rows) == 6 and int(rows[5][10:20]) == op["params"]["erosop"] == 1
        else:
            assert len(rows) == 5


def verify_sets(raw):
    """Derive skin membership from axis-aligned brick bounds without the product face table."""
    text = raw.decode("ascii")

    def blocks(keyword):
        return [[[int(v) for v in line.split()] for line in section.split("*")[0].strip().splitlines()]
                for section in text.split("*" + keyword + "\n")[1:]]

    assert blocks("SET_PART_LIST") == [[[71], [42]], [[83], [21]], [[91], [21, 42]]]
    assert blocks("SET_NODE_LIST") == [[[31], list(range(101, 109)), [109]]]
    nodes = text.split("*NODE\n")[1].split("*")[0].splitlines()
    xyz = {int(v[0]): np.array(v[1:4], dtype=float) for line in nodes if (v := line.split())}
    cells, = blocks("ELEMENT_SOLID")
    assert len(cells) == 24 and len(xyz) == 77
    first, second = blocks("SET_SEGMENT")
    for part, segment, sid, count in ((42, first, 72, 24), (21, second, 84, 48)):
        assert DATA["segments"][str(sid)] == dict(part=part, count=count, outward=count)
        assert segment[0] == [sid] and len(segment[1:]) == count
        uses, owner = Counter(), {}
        for _, pid, *ids in cells:
            if pid != part:
                continue
            corners = np.array([xyz[n] for n in ids])
            for axis in range(3):
                for bound in (corners[:, axis].min(), corners[:, axis].max()):
                    face = tuple(sorted(n for n in ids if xyz[n][axis] == bound))
                    assert len(face) == 4
                    uses[face] += 1
                    owner[face] = corners.mean(axis=0)
        exterior = {face for face, incidence in uses.items() if incidence == 1}
        assert len(exterior) == count and {tuple(sorted(row)) for row in segment[1:]} == exterior
        for row in segment[1:]:
            points = np.array([xyz[n] for n in row])
            normal = np.cross(points[1] - points[0], points[2] - points[0])
            assert normal @ (points.mean(axis=0) - owner[tuple(sorted(row))]) > 0


def test_replay_all_complete_and_rejected_request_bodies(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    source = tmp_path / "input.k"
    source.write_bytes(fixture())
    current = source
    calls = DATA["runs"]["compact"]["calls"]
    for label in ("renumber", "sets"):
        target = tmp_path / label
        ops = DATA["renumber"] if label == "renumber" else DATA["setup"]
        result = edit_deck(str(current), ops, output_dir=str(target))
        assert result["written"] and not result["new_dangling"]
        current = target / "input.k"
        assert sha(current.read_bytes()) == calls[label]["saved_sha256"]
    base = current.read_bytes()
    verify_sets(base)
    for index, (label, request) in enumerate(DATA["requests"].items()):
        target = tmp_path / f"case-{index}"
        result = edit_deck(str(current), [request], output_dir=str(target))
        assert current.read_bytes() == base and source.read_bytes() == fixture()
        if label in DATA["errors"]:
            assert result["status"] == "failed" and result["error"] == DATA["errors"][label]
            assert result["failed_edit"] == result["applied_before_failure"] == 0
            assert not result["written"] and not target.exists()
            continue
        assert result["written"] and result["status"] == "succeeded" and not result["new_dangling"]
        saved = target / "input.k"
        raw = saved.read_bytes()
        assert sha(raw) == calls[label]["saved_sha256"]
        assert raw.startswith(base[:-5]) and raw.endswith(b"*END\n")
        rows = [r for r in raw[len(base) - 5:-5].decode("ascii").splitlines() if not r.startswith("$")]
        assert rows == DATA["cards"][label]["fixed_rows"]
        checked = check_deck(str(saved), include_mesh=False)
        assert checked["ok"] and checked["complete"] and not checked["errors"]
        assert checked["references"] == DATA["references"]
