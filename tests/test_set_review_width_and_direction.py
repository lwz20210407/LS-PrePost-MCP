"""P04 cases from independent review: fixed-width sets, offsets and oriented faces."""
import numpy as np
import pytest

from ls_prepost_mcp.domain.model import KeywordDeck, sets
from ls_prepost_mcp.domain.model.fields import FieldError
from ls_prepost_mcp.domain.model.geometry import check_segment_normals
from ls_prepost_mcp.domain.model.operations import edit_deck
from tests.test_selector_segment import TOP, make_model, operation
from tests.test_transform_roundtrip import plate_model

pytest.importorskip("ansys.dyna.core")


def write_mesh(path, *, long=False, cubes=1):
    lines = ["*KEYWORD_LONG" if long else "*KEYWORD", "*NODE"]
    corners = [(0, 0), (1, 0), (1, 1), (0, 1)]
    for k in range(cubes):
        for z in (0, 1):
            for i, (x, y) in enumerate(corners):
                lines.append(f"{8*k+4*z+i+1},{2*k+x},{y},{z}")
    lines.append("*ELEMENT_SOLID")
    for k in range(cubes):
        lines.append(",".join(map(str, [k+1, 1, *range(8*k+1, 8*k+9)])))
    lines += ["*ELEMENT_SHELL", "501,2,1,2,3,4", "*PART", "A", "1,1,1", "*PART", "B", "2,2,1",
              "*SECTION_SOLID", "1,1", "*SECTION_SHELL", "2,2", "1,1,1,1", "*MAT_ELASTIC", "1,1,100,0.3", "*END"]
    path.write_bytes(("\n".join(lines) + "\n").encode())
    return path


@pytest.mark.parametrize(("kind", "members"), [
    ("part", [2, 1]), ("shell", [501]), ("solid", [2, 1]),
    ("segment", [[5, 6, 7, 8], [13, 14, 15, 16]]),
])
@pytest.mark.parametrize("title", [None, "preserve order"])
@pytest.mark.parametrize("header", [b"*KEYWORD_LONG", b"*KEYWORD LONG=Y"])
def test_long_width_set_members_and_sid_round_trip(tmp_path, kind, members, title, header):
    src = write_mesh(tmp_path / "long.k", long=True, cubes=2)
    src.write_bytes(src.read_bytes().replace(b"*KEYWORD_LONG", header))
    initial = src.read_bytes()
    request = dict(op="create_set", kind=kind, sid=83, ids=members, title=title)
    result = edit_deck(str(src), [request], output_dir=str(tmp_path / "out"))
    assert src.read_bytes() == initial and result["status"] == "succeeded", result
    saved = KeywordDeck.load(result["save"]["main"])
    block, = saved.blocks(sets.SET_KINDS[kind][0] + ("_TITLE" if title else ""))
    assert saved.format == "long" and saved.get(block, "sid").value == 83
    solid, = saved.blocks("*ELEMENT_SOLID")
    assert saved.get(solid, "n8", row=2).value == 16
    expected = [[83], *(members if kind == "segment" else [members])]
    assert block.text().splitlines()[1+bool(title):] == ["".join(f"{v:20}" for v in row) for row in expected]
    if kind == "segment":
        assert [[saved.get(block, f"n{i}", row=r).value for i in range(1, 5)]
                for r in saved.layout(block).rows] == members
    else:
        assert saved.members(block) == members


@pytest.mark.parametrize("keyword", ["*INCLUDE_TRANSFORM", "*INCLUDE_AUTO_OFFSET"])
@pytest.mark.parametrize(("kind", "ids"), [
    ("part", [1]), ("shell", [1]), ("solid", [1]), ("segment", [[1, 2, 3, 4]]),
])
def test_transformed_include_never_uses_local_ids_as_assembly_ids(tmp_path, keyword, kind, ids):
    src = plate_model(tmp_path / "root", repeat=False)
    src.write_bytes(src.read_bytes().replace(b"*INCLUDE_TRANSFORM", keyword.encode()))
    deck = KeywordDeck.load(src)
    prior = src.read_bytes()
    with pytest.raises(ValueError, match="transformed/offset"):
        sets.create_set(deck, kind, ids, sid=72)
    assert not deck.changes
    edits = [dict(op="create_set", kind=kind, sid=72, ids=ids)]
    result = edit_deck(str(src), edits, output_dir=str(tmp_path / "out"))
    assert result["status"] == "failed" and "transformed/offset" in result["error"]
    assert not result["written"] and not (tmp_path / "out").exists() and src.read_bytes() == prior


@pytest.mark.parametrize("face", [[0, -1, -2, -3], [1, 2, 3, 0], [1, 2, -3, -3]])
def test_invalid_segment_cannot_create_a_set(tmp_path, face):
    deck = KeywordDeck.load(make_model(tmp_path))
    with pytest.raises(FieldError, match="positive|distinct"):
        sets.create_set(deck, "segment", [face])
    assert not deck.changes


def test_public_segment_creation_rejects_duplicate_corners(tmp_path):
    path = make_model(tmp_path)
    before = path.read_bytes()
    request = dict(op="create_set", kind="segment", ids=[[1, 1, 3, 4]])
    result = edit_deck(str(path), [request], output_dir=str(tmp_path / "out"))
    assert not result["written"] and "distinct" in result["error"]
    assert path.read_bytes() == before and not (tmp_path / "out").exists()


@pytest.mark.parametrize("bad", [[0, 0, 0], [0, 0, float("inf")], [True, 0, 1], [1, 2]])
def test_direction_rejected_before_filtering(tmp_path, bad):
    model = make_model(tmp_path)
    edit = dict(op="create_set", kind="segment", select=dict(direction=bad))
    result = edit_deck(str(model), [edit], output_dir=str(tmp_path / "out"))
    assert not result["written"] and "direction" in result["error"]


@pytest.mark.parametrize("mode", ["selector", "select", "ids"])
def test_explicit_direction_orients_twenty_sampled_faces_after_reopen(tmp_path, mode):
    model = write_mesh(tmp_path / "mesh.k", cubes=25)
    args = dict(selector=operation(TOP)["selector"]) if mode == "selector" else (
        dict(select=dict(box=[0, 0, .99, 60, 1, 1.01])) if mode == "select" else
        dict(ids=[[i*8+j for j in (5, 6, 7, 8)] for i in range(25)]))
    edit = dict(op="create_set", kind="segment", sid=99, direction=[0, 0, -1], angle=1, **args)
    outcome = edit_deck(str(model), [edit], output_dir=str(tmp_path / "out"))
    assert outcome["status"] == "succeeded", outcome
    deck = KeywordDeck.load(outcome["save"]["main"])
    block, = deck.blocks("*SET_SEGMENT")
    rows = list(deck.layout(block).rows)
    assert len(rows) == 25
    for index in np.random.default_rng(726).choice(len(rows), size=20, replace=False):
        ids = [deck.get(block, f"n{k}", row=rows[index]).value for k in range(1, 5)]
        assert set(ids) == set(range(index*8+5, index*8+9))
        xyz = np.asarray([[0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]])[(np.array(ids)-1) % 4]
        assert np.cross(xyz[1]-xyz[0], xyz[2]-xyz[0]).tolist() == [0, 0, -1]
    checked = check_segment_normals(deck, block, [0, 0, -1], angle=1, seed=726, require_outward=False)
    assert checked["sampled"] == 20 and not checked["failures"] and checked["outward"] == 0


def test_public_explicit_inward_face_requires_direction(tmp_path):
    path = make_model(tmp_path)
    before = path.read_bytes()
    edit = dict(op="create_set", kind="segment", ids=[[1, 2, 5, 4]])
    rejected = edit_deck(str(path), [edit], output_dir=str(tmp_path / "blocked"))
    assert not rejected["written"] and "normal check failed" in rejected["error"]
    assert not (tmp_path / "blocked").exists()
    accepted = edit_deck(str(path), [dict(edit, direction=[0, 0, 1])], output_dir=str(tmp_path / "allowed"))
    assert accepted["written"] and path.read_bytes() == before


@pytest.mark.parametrize("angle", [-1, 181, True, float("nan")])
def test_top_level_direction_rejects_invalid_angle(tmp_path, angle):
    path = make_model(tmp_path)
    edit = dict(operation(TOP), direction=[0, 0, -1], angle=angle)
    rejected = edit_deck(str(path), [edit], output_dir=str(tmp_path / "out"))
    assert not rejected["written"] and "angle" in rejected["error"]


def test_misaligned_direction_cannot_discard_faces(tmp_path):
    path = make_model(tmp_path)
    edit = dict(operation(TOP), direction=[1, 0, 0], angle=20)
    rejected = edit_deck(str(path), [edit], output_dir=str(tmp_path / "out"))
    assert not rejected["written"] and "direction" in rejected["error"]
    assert not (tmp_path / "out").exists()
