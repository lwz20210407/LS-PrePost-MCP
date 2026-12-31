"""P04. Cross-check the 20-column edits and both stdio profiles without a native application."""

import hashlib
import itertools
import json
import re
from pathlib import Path

import pytest

LOG = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/p04-long-selectors/observations.json"
HEADERS = ("*KEYWORD_LONG", "*KEYWORD LONG=Y")


def row(*values):
    return "".join(f"{v:>20}" for v in values)


def deck(header):
    lines = [header, "$ long-format disconnected solids with shell overlays", "*NODE"]
    for start, shift in ((300, 0), (100, 5), (200, 8)):
        for z in (0, 1):
            for i, (x, y) in enumerate(((0, 0), (1, 0), (1, 1), (0, 1)), 1):
                lines.append(row(start + 4 * z + i, x + shift, y, z))
    lines += [
        "*ELEMENT_SOLID",
        row(950, 29, *range(301, 309)),
        row(140, 71, *range(101, 109)),
        row(600, 83, *range(201, 209)),
        "*ELEMENT_SHELL",
        row(867, 58, 301, 302, 303, 304),
        row(123, 68, 101, 102, 103, 104),
        row(543, 58, 201, 202, 203, 204),
    ]
    for pid in (83, 58, 71, 68, 29):
        lines.extend(("*PART", f"part {pid}", row(pid, 7 if pid in (58, 68) else 8, 9)))
    lines += [
        "*SECTION_SOLID",
        row(8, 1),
        "*SECTION_SHELL",
        row(7, 2),
        row(1, 1, 1, 1),
        "*MAT_ELASTIC",
        row(9, 1, 100, "0.3"),
        "*END",
    ]
    return ("\n".join(lines) + "\n").encode("ascii")


TOP = dict(kind="plane", origin=[0, 0, 1], normal=[0, 0, 1], tolerance=1e-9)
OUTER = dict(kind="surface", part_ids=[71, 29])
CATALOG = [
    ("part", dict(kind="ids", ids=[83, 29, 68]), [29, 68, 83]),
    ("shell", dict(kind="parts", ids=[58]), [543, 867]),
    ("node", dict(kind="box", minimum=[5, 0, 0], maximum=[9, 1, 1]), [*range(101, 109), *range(201, 209)]),
    ("solid", dict(kind="sphere", center=[7, 0.5, 0.5], radius=1.5), [140, 600]),
    ("node", TOP, [*range(105, 109), *range(205, 209), *range(305, 309)]),
    ("node", OUTER, [*range(101, 109), *range(301, 309)]),
    (
        "segment",
        dict(kind="boolean", operator="intersection", operands=[TOP, OUTER]),
        [*range(105, 109), *range(305, 309)],
    ),
]
KEYS = dict(
    node="*SET_NODE_LIST",
    part="*SET_PART_LIST",
    shell="*SET_SHELL_LIST",
    solid="*SET_SOLID",
    segment="*SET_SEGMENT",
)


def operations():
    for sid, (kind, predicate, ids) in enumerate(CATALOG, 3010):
        item = dict(
            op="create_set",
            kind=kind,
            sid=sid,
            selector=dict(entity_type="node" if kind == "segment" else kind, predicate=predicate),
        )
        if kind == "segment":
            item.update(direction=[0, 0, -1], angle=1)
        if sid % 2:
            item["title"] = "selected " + kind
        yield item


def expected(header):
    sets = []
    for op, (kind, _, ids) in zip(operations(), CATALOG, strict=True):
        sets.append(KEYS[kind] + ("_TITLE" if "title" in op else ""))
        if "title" in op:
            sets.append(op["title"])
        sets.append(row(op["sid"]))
        if kind == "segment":
            # Top faces at x=0 and x=5, in the order of their solids and pointing towards negative Z.
            sets.extend((row(305, 308, 307, 306), row(105, 108, 107, 106)))
        else:
            sets.extend(row(*ids[i : i + 8]) for i in range(0, len(ids), 8))
    return deck(header)[:-5] + ("\n".join(sets) + "\n*END\n").encode("ascii")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def test_recorded_queries_match_fixed_members_and_reopened_copies():
    raw = LOG.read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == "66c5cbd97d81ff85a08377e21a23a4bb47a533ebf3b608c082c021e2dd860813"
    data = json.loads(raw)
    assert data["actual_git_revision"] == "9e8f162e3f2ff48338015cde91cf2e191a518966"
    assert (
        data["source_snapshot_sha256"] == "5ca6b90fbbedac91621beb7ab5f05dc3d7b1b44883fc6e3e2263a44760c899fd"
    )
    assert data["working_tree_dirty"] is data["native_executed"] is data["solver_executed"] is False
    edits = list(operations())
    assert data["edits"] == edits
    jobs = set()
    combinations = itertools.product(("full", "compact"), HEADERS)
    for case, (profile, header) in zip(data["cases"], combinations, strict=True):
        assert (case["profile"], case["header"]) == (profile, header)
        assert case["input_sha256"] == sha(deck(header))
        assert case["output_sha256"] == sha(expected(header))
        assert len(case["jobs"]) == 16
        for index, job in enumerate(case["jobs"]):
            assert re.fullmatch("[0-9a-f]{32}", job["job_id"]) and job["job_id"] not in jobs
            jobs.add(job["job_id"])
            for field in ("request_sha256", "response_sha256", "manifest_sha256"):
                assert re.fullmatch("[0-9a-f]{64}", job[field])
            assert job["status"] == ("failed" if index == 15 else "succeeded")
            if index == 7:
                assert job["operation"] == "create_entities"
                assert job["checks"] == ["edits_applied", "no_new_dangling_references", "saved_deck_reloads"]
            elif index == 15:
                assert job["operation"] == "create_entities"
                assert job["applied_before_failure"] == job["error"]["failed_edit"] == 1
                assert "999" in job["error"]["message"] and job["deck_created"] is False
            else:
                op = edits[index % 8]
                assert job["operation"] == "query_entities"
                assert job["checks"] == ["input_bytes_unchanged", "requested_properties"]
                assert job["sid"] == op["sid"] and job["entity_type"] == op["selector"]["entity_type"]
                assert job["ids"] == CATALOG[index % 8][2]
    assert len(jobs) == 64


@pytest.mark.parametrize("header", HEADERS)
def test_live_long_deck_edits_match_all_20_column_fields(tmp_path, header):
    pytest.importorskip("ansys.dyna.core")
    from ls_prepost_mcp.domain.model.operations import edit_deck

    model = tmp_path / "test.k"
    model.write_bytes(deck(header))
    result = edit_deck(str(model), list(operations()), output_dir=str(tmp_path / "copy"))
    assert result["status"] == "succeeded", result
    assert model.read_bytes() == deck(header)
    assert Path(result["save"]["main"]).read_bytes() == expected(header)


def test_long_selector_members_from_the_mesh_coordinates():
    """Recompute membership directly from 20-column records without the project selector."""
    for header in HEADERS:
        rows = deck(header).decode("ascii").splitlines()

        def records(card, end):
            for line in rows[rows.index(card) + 1 : rows.index(end)]:
                assert len(line) % 20 == 0
                yield [int(line[n : n + 20]) for n in range(0, len(line), 20)]

        points = {uid: xyz for uid, *xyz in records("*NODE", "*ELEMENT_SOLID")}
        solids = list(records("*ELEMENT_SOLID", "*ELEMENT_SHELL"))
        shells = list(records("*ELEMENT_SHELL", "*PART"))
        parts = {int(rows[i + 2][:20]) for i, line in enumerate(rows) if line == "*PART"}
        assert (len(points), len(solids), len(shells), len(parts)) == (24, 3, 3, 5)
        chosen = parts.intersection({83, 29, 68})
        by_part = {eid for eid, pid, *_ in shells if pid == 58}
        box = {uid for uid, (x, y, z) in points.items() if 5 <= x <= 9 and 0 <= y <= 1 and 0 <= z <= 1}
        plane = {uid for uid, (_, _, z) in points.items() if z == 1}
        surface, sphere = set(), set()
        faces = []
        for eid, pid, *corners in solids:
            assert len(set(corners)) == 8
            center = [sum(points[uid][axis] for uid in corners) / 8 for axis in range(3)]
            if sum((x - ref) ** 2 for x, ref in zip(center, [7, 0.5, 0.5], strict=True)) <= 1.5**2:
                sphere.add(eid)
            if pid in (29, 71):
                # Disjoint Hex8s. Every corner lies on an exterior face.
                assert not surface.intersection(corners)
                surface.update(corners)
                face = [uid for uid in corners if uid in plane]
                assert len(face) == 4
                a, b, c, d = face
                faces.append((a, d, c, b))
        derived = (chosen, by_part, box, sphere, plane, surface, surface & plane)
        assert [sorted(group) for group in derived] == [entry[2] for entry in CATALOG]
        assert faces == [(305, 308, 307, 306), (105, 108, 107, 106)]
        for face in faces:
            a, b, c, _ = [points[uid] for uid in face]
            assert (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1]) < 0
