"""P04. Direct shell selectors must keep the shell connectivity and user-ID order."""
import asyncio
import random
from pathlib import Path

import numpy as np
import pytest

from examples.workflows.engineering_request import call, connect
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.operations import edit_deck
from tests.test_transform_roundtrip import plate_model

pytest.importorskip("ansys.dyna.core")


def mixed(path, *, long=False, count=1):
    # Two shells lie on top of a solid. A third lies on its bottom. EIDs and local winding differ.
    lines = ["*KEYWORD_LONG" if long else "*KEYWORD", "*NODE"]
    corners = [(0, 0), (1, 0), (1, 1), (0, 1)]
    expected = {}
    for k in range(count):
        for z in (0, 1):
            for i, (x, y) in enumerate(corners):
                lines.append(f"{8*k+4*z+i+1},{2*k+x},{y},{z}")
    lines.append("*ELEMENT_SOLID")
    for k in range(count):
        lines.append(",".join(map(str, [5000+k, 1, *range(8*k+1, 8*k+9)])))
    lines.append("*ELEMENT_SHELL")
    for k in reversed(range(count)):
        a, b, c, d = range(8*k+5, 8*k+9)
        eid = 700+3*k
        lines += [f"{eid+1},2,{a},{d},{c},0", f"{eid},2,{a},{b},{c},{c}",
                  f"{eid+2},3,{a-4},{b-4},{c-4},{d-4}"]
        expected[eid] = [a, b, c, c]
        expected[eid+1] = [a, d, c, c]
        expected[eid+2] = [a-4, b-4, c-4, d-4]
    lines += ["*PART", "core", "1,1,1", "*PART", "top", "2,2,1", "*PART", "base", "3,2,1",
              "*SECTION_SOLID", "1,1", "*SECTION_SHELL", "2,2", "1,1,1,1", "*MAT_ELASTIC", "1,1,100,0.3", "*END"]
    path.write_bytes(("\n".join(lines) + "\n").encode())
    return expected


def operation(predicate, **extra):
    return dict(op="create_set", kind="segment", sid=71,
                selector=dict(entity_type="shell", predicate=predicate), **extra)


def run(source, destination, op):
    before = source.read_bytes()
    result = edit_deck(str(source), [dict(op="create_set", kind="node", ids=[1]), op], output_dir=str(destination))
    assert source.read_bytes() == before
    if result["status"] == "failed":
        assert not destination.exists()
    return result


def reread(path):
    deck = KeywordDeck.load(path)
    block, = deck.blocks("*SET_SEGMENT")
    assert deck.get(block, "sid").value == 71
    return [[deck.get(block, f"n{i}", row=row).value for i in range(1, 5)] for row in deck.layout(block).rows]


@pytest.mark.parametrize(("predicate", "ids"), [
    (dict(kind="ids", ids=[702, 700]), [700, 702]),
    (dict(kind="parts", ids=[2]), [700, 701]),
    (dict(kind="box", minimum=[0, 0, 0.5], maximum=[1, 1, 1]), [700, 701]),
    (dict(kind="plane", normal=[0, 0, 1], origin=[0, 0, 0], tolerance=1e-9), [702]),
    (dict(kind="sphere", center=[.3, .7, 1], radius=.1), [701]),
    (dict(kind="feature_angle", part_ids=[2], seed_shell_ids=[701], feature_angle_degrees=1), [700, 701]),
])
def test_mixed_without_direction_retains_each_selected_shell_winding(tmp_path, predicate, ids):
    source = tmp_path / "mesh.k"
    expected = mixed(source)
    result = run(source, tmp_path / "output", operation(predicate))
    assert result["status"] == "succeeded", result
    assert reread(result["save"]["main"]) == [expected[i] for i in ids]


@pytest.mark.parametrize("profile", ["full", "compact"])
@pytest.mark.parametrize("long", [False, True])
def test_shell_selection_through_mcp_orients_every_face_in_mixed_mesh(tmp_path, profile, long):
    source = tmp_path / "mesh.k"
    expected = mixed(source, long=long, count=10)
    before = source.read_bytes()
    op = operation(dict(kind="parts", ids=[2, 3]), direction=[0, 0, -1], angle=1)

    async def check():
        async with connect(tmp_path, profile) as session:
            query = await call(session, profile, "query_entities", path=str(source), selector=op["selector"])
            result = await call(session, profile, "create_entities", model=str(source), entities=[op])
            assert result["status"] == "succeeded", result
            assert [row["entity_id"] for row in query["data"]["entities"]] == sorted(expected)
            return Path(result["data"]["main"])

    target = asyncio.run(check())
    rows = reread(target)
    assert source.read_bytes() == before
    assert len(rows) == len(expected) == 30
    points = {int(line.split(",")[0]): np.array(line.split(",")[1:], dtype=float)
              for line in before.decode().split("*NODE\n")[1].split("*ELEMENT_SOLID")[0].splitlines()}
    for eid, row in zip(sorted(expected), rows, strict=True):
        old = expected[eid]
        assert set(row) == set(old) and row[0] == old[0]
        assert (row[2] == row[3]) == (old[2] == old[3])
    for row in random.Random(726).sample(rows, 20):
        a, b, c, d = (points[n] for n in row)
        assert np.cross(b-a, c-a).tolist() == [0., 0., -1.]
        if row[2] != row[3]:
            assert np.cross(c-a, d-a).tolist() == [0., 0., -1.]


@pytest.mark.parametrize("fault", ["duplicate", "corners", "fold", "quadratic", "fractional", "empty",
                                  "undefined", "wrong_part", "direction", "orthogonal", "angle"])
def test_invalid_shell_request_rolls_back_the_whole_edit(tmp_path, fault):
    source = tmp_path / "mesh.k"
    mixed(source)
    replacements = dict(duplicate="701,2,5,6,7,7", corners="700,2,5,6,5,5", fold="700,2,5,7,6,8",
                        quadratic="700,2,5,6,7,7,1,2,3,4", fractional="700,2,5.5,6,7,7",
                        undefined="700,2,5,6,77,77", wrong_part="700,77,5,6,7,7")
    if fault in replacements:
        source.write_bytes(source.read_bytes().replace(b"700,2,5,6,7,7", replacements[fault].encode()))
    op = operation(dict(kind="none" if fault == "empty" else "all"))
    op.update(dict(direction=dict(direction=[0, 0, 0]), orthogonal=dict(direction=[1, 0, 0]),
                   angle=dict(direction=[0, 0, 1], angle=200)).get(fault, {}))
    result = run(source, tmp_path / "output", op)
    assert result["status"] == "failed", result


def test_assembly_shell_template_ids_remain_protected(tmp_path):
    source = plate_model(tmp_path / "input")
    result = run(source, tmp_path / "output", operation(dict(kind="all")))
    assert result["status"] == "failed" and "assembly IDs" in result["error"]


def test_shell_only_include_writes_to_requested_child_and_leaves_both_inputs_alone(tmp_path):
    main = tmp_path / "main.k"
    child = tmp_path / "shells.k"
    expected = mixed(child)
    content = child.read_text("ascii").split("*KEYWORD\n")[1].split("*END")[0]
    content = content.split("*ELEMENT_SOLID")[0] + "*ELEMENT_SHELL" + content.split("*ELEMENT_SHELL")[1]
    child.write_bytes(content.encode("ascii"))
    main.write_bytes(b"*KEYWORD\n*INCLUDE\nshells.k\n*END\n")
    before = [f.read_bytes() for f in (main, child)]
    op = operation(dict(kind="ids", ids=[701, 700]), direction=[0, 0, 1], angle=0, file="shells.k")
    result = edit_deck(str(main), [op], output_dir=str(tmp_path / "out"))
    assert result["status"] == "succeeded", result
    saved = Path(result["save"]["main"])
    assert saved.read_bytes() == before[0] and b"*SET_SEGMENT" in saved.with_name("shells.k").read_bytes()
    assert reread(saved) == [expected[700], [5, 7, 8, 8]]
    assert before == [f.read_bytes() for f in (main, child)]


@pytest.mark.parametrize("fault", ["missing", "state", "twins", "disjoint", "tilt"])
def test_no_silent_ignore_or_partial_output(tmp_path, fault):
    source = tmp_path / "model.k"
    mixed(source)
    op = operation(dict(kind="all"), direction=[0, 0, -1], angle=1)
    if fault == "missing":
        op["selector"]["predicate"] = dict(kind="ids", ids=[700, 704])
    elif fault == "state":
        op["selector"].update(configuration="deformed", state=2)
    elif fault == "twins":
        source.write_bytes(source.read_bytes().replace(b"701,2,5,8,7,0", b"701,2,7,6,5,0"))
    elif fault == "disjoint":
        op["selector"]["predicate"] = dict(kind="parts", ids=[1])
    else:
        source.write_bytes(source.read_bytes().replace(b"702,3,1,2,3,4", b"702,3,1,2,6,5"))
    assert run(source, tmp_path / "output", op)["status"] == "failed"
