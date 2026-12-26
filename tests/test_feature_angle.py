"""Hand-computable reference shell angles and MCP identity checks. No LS-PrePost."""

import asyncio

import pytest

from examples.workflows import feature_angle as feature
from ls_prepost_mcp.domain.model import KeywordDeck

# Three panels with slopes 0, 1, vertical. Panel 202 is reversed. The right panel is split.
# 443 shares one corner, 559 spans a diagonal, 662 is coincident along a different ID edge.
MODEL = """*KEYWORD
*NODE
1,0,0,0
2,1,0,0
3,2,0,1
4,0,1,0
5,1,1,0
6,2,1,1
7,2,0,2
8,2,1,2
9,-1,1,0
10,-1,2,0
11,0,2,0
12,0,0,-1
13,1,0,0
14,1,1,0
15,2,0,0
*PART
Left
10,1,1
*PART
Right
20,1,1
*ELEMENT_SHELL
101,10,1,2,5,4
202,10,5,6,3,2
303,20,3,7,8,8
304,20,3,8,6,0
443,10,4,9,10,11
559,10,1,5,12,12
662,10,13,15,14,0
*END
"""


@pytest.fixture
def read(tmp_path):
    pytest.importorskip("ansys.dyna.core")

    def load(text=MODEL):
        path = tmp_path / "panels.k"
        path.write_text(text, encoding="ascii")
        return KeywordDeck.load(path, max_references=0)

    return load


def test_local_edge_angles_and_scope(read):
    deck = read()
    low = feature.select(deck, 101, 44.99)
    assert low["shell_ids"] == [101] and low["node_ids"] == [1, 2, 4, 5]
    assert low["selected_edges"]["free"] == 3 and low["selected_edges"]["angle_cut"] == 1
    # Seed-to-last angle is 90 degrees, but both local angles pass at 45 deg.
    high = feature.select(deck, 101, 45)
    assert high["shell_ids"] == [101, 202, 303, 304] and high["node_ids"] == list(range(1, 9))
    assert high["shells"][-1]["node_ids"] == [3, 8, 6, 6]
    assert high["nodes"][-1] == dict(entity_id=8, coordinates=[2, 1, 2])
    assert high["selected_edges"] == dict(
        interior=3, inconsistent_interior_winding=2, free=8, angle_cut=0, part_cut=0
    )
    assert feature.select(deck, 101, 180)["shell_ids"] == high["shell_ids"]
    grouped = feature.select(deck, 101, 90, [10])
    assert grouped["shell_ids"] == [101, 202] and grouped["selected_edges"]["part_cut"] == 1
    assert feature.select(deck, 303, 0, [20])["shell_ids"] == [303, 304]


@pytest.mark.parametrize(
    "seed,angle,parts",
    [
        (True, 3, None),
        (2, 30, None),
        (101, -1, None),
        (101, 181, None),
        (101, float("nan"), None),
        (101, float("inf"), None),
        (101, True, None),
        (101, 3, [20]),
        (101, 3, [10, 10]),
        (101, 3, [10, 100]),
        (101, 3, []),
    ],
)
def test_bad_request(read, seed, angle, parts):
    with pytest.raises(ValueError):
        feature.select(read(), seed, angle, parts)


@pytest.mark.parametrize(
    "old,new,error",
    [
        ("*END", "800,20,2,5,11,0\n*END", "Non-manifold"),
        ("*END", "800,20,5,2,1,4\n*END", "Duplicate shell face"),
        ("1,2,5,4", "1,2,4,5", "Degenerate or folded"),
        ("1,2,5,4", "1,2,1,5", "noncollapsed"),
        ("3,8,6,0", "3,8,6,9,12", "Higher-order"),
        ("3,8,6,0", "3,8,6,0,0,0,0,12", "Higher-order"),
        ("13,15,14,0", "13,215,14,0", "Missing node"),
        ("13,15,14,0", "13,15.5,14,0", "Non-integer|cannot safely cast"),
        ("15,2,0,0", "15,1,0,0", "Degenerate or folded"),
        ("*ELEMENT_SHELL", "*ELEMENT_SHELL_THICKNESS", "Only plain"),
        ("662,10", "101,10", "unique|Duplicate"),
    ],
)
def test_reject_bad_geometry_even_outside_scope(read, old, new, error):
    with pytest.raises(ValueError, match=error):
        feature.select(read(MODEL.replace(old, new)), 101, 45, [10])


@pytest.mark.parametrize(
    "corruption",
    ["part_id", "node_ids", "node_coordinates", "entity_id", "coordinates", "state", "unknown_warning", None],
)
def test_mcp_checks_each_entity(monkeypatch, corruption):
    result = dict(
        shells=[dict(entity_id=4, part_id=2, node_ids=[1, 2, 3, 3])],
        nodes=[dict(entity_id=i, coordinates=[i, 0, 0]) for i in range(1, 4)],
    )
    xyz = [n["coordinates"] for n in result["nodes"]]

    async def mock(session, profile, operation, **args):
        sel = args["selector"]
        kind = sel["entity_type"]
        records = [dict(r, entity_type=kind) for r in result[kind + "s"]]
        assert list(sel["predicate"]["ids"]) == [r["entity_id"] for r in records]
        if kind == "shell":
            records[0]["node_coordinates"] = xyz + [xyz[-1]]
        if corruption in records[0]:
            records[0][corruption] = 0
        data = dict(
            entities=records,
            count=len(records),
            entity_type=kind,
            source_kind="keyword",
            configuration="reference",
            state=1 if corruption == "state" else None,
            read_only=True,
            validity="all",
        )
        warnings = ["unknown"] if corruption == "unknown_warning" else []
        return dict(
            operation=operation,
            job_id=kind,
            status="partial" if warnings else "succeeded",
            warnings=warnings,
            backend="keyword-engine",
            data=data,
            checks=[dict(name="input_bytes_unchanged", status="passed")],
        )

    monkeypatch.setattr(feature, "call", mock)
    action = feature.identify(None, "compact", "input.k", result)
    if corruption:
        with pytest.raises(ValueError):
            asyncio.run(action)
    else:
        assert [r["count"] for r in asyncio.run(action)] == [1, 3]


def test_output_is_new_and_include_is_not_followed(tmp_path, monkeypatch):
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    src = tmp_path / "a.k"
    src.write_text("*KEYWORD\n*INCLUDE\nsibling.k\n*END\n", encoding="ascii")
    with pytest.raises(FileExistsError):
        asyncio.run(feature.run(src, tmp_path, 101, 45))
    out = tmp_path / "run"
    with pytest.raises((ValueError, OSError), match="reference|Include|INCLUDE|limit|flat"):
        asyncio.run(feature.run(src, out, 101, 45))
    assert not (out / "selection.json").exists()


def test_coplanar_reversed_triangle_and_unknown_winding_are_distinct(read):
    deck = read(MODEL.replace("303,20,3,7,8,8", "303,20,8,7,3,3"))
    pair = feature.select(deck, 303, 0, [20])
    assert pair["shell_ids"] == [303, 304]
    assert pair["selected_edges"]["inconsistent_interior_winding"] == 1


def test_corrupted_stage_is_not_published(tmp_path, monkeypatch, read):
    from contextlib import asynccontextmanager

    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    src = tmp_path / "panels.k"
    read()
    before = src.read_bytes()

    @asynccontextmanager
    async def session(work, profile):
        yield None

    async def identify(session, profile, staged, result):
        staged.write_text("*KEYWORD\n*END\n", encoding="ascii")
        return []

    monkeypatch.setattr(feature, "connect", session)
    monkeypatch.setattr(feature, "identify", identify)
    out = tmp_path / "run"
    with pytest.raises(ValueError, match="Input changed"):
        asyncio.run(feature.run(src, out, 101, 45))
    assert src.read_bytes() == before and not (out / "selection.json").exists()
