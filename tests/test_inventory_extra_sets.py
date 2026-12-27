"""Read-only set declarations in P01, including rules without an expanded member list."""

from pathlib import Path

import pytest

from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.operations import inspect_deck
from ls_prepost_mcp.domain.model.schema import Unsupported


def inspect(tmp_path, body):
    main = tmp_path / "main.k"
    child = tmp_path / "sets.k"
    raw = b"*KEYWORD\n*INCLUDE\nsets.k\n*END\n"
    child_raw = ("*KEYWORD\n" + body + "*END\n").encode("ascii")
    main.write_bytes(raw)
    child.write_bytes(child_raw)
    result = inspect_deck(str(main))
    assert main.read_bytes() == raw and child.read_bytes() == child_raw and result["read_only"]
    assert all(Path(x["file"]) == child for x in result["sets"])
    return result


def test_discrete_inventory_does_not_enable_member_edits(tmp_path):
    data = inspect(tmp_path, "*SET_DISCRETE\n$ springs\n        43\n      1091      1092         0\n"
                             "*SET_DISCRETE_TITLE\nDampers\n44\n1501,1502,1503\n")
    assert [(r["sid"], r["members"], r["member_form"]) for r in data["sets"]] == [
        (43, 2, "list"), (44, 3, "list"),
    ]
    assert data["sets"][1]["title"] == "Dampers"
    deck = KeywordDeck.load(str(tmp_path / "main.k"))
    with pytest.raises(Unsupported):
        deck.set_members(deck.blocks("*SET_DISCRETE")[0], [1])


def test_general_set_rules_are_visible_but_not_counted_as_members(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    data = inspect(tmp_path, "*SET_NODE_GENERAL_TITLE\nTool nodes\n      3355\nPART               3         7\n"
                             "*SET_SEGMENT_GENERAL\n       980\n BOX_SOLID       880\n"
                             "*SET_NODE_LIST\n42\n1,3,5\n")
    assert [(r["sid"], r["members"], r["member_form"]) for r in data["sets"]] == [
        (3355, None, "general"), (980, None, "general"), (42, 3, "list"),
    ]
    assert data["sets"][0]["title"] == "Tool nodes"
    assert data["references"]["unchecked_blocks"] == {"*SET_NODE_GENERAL_TITLE": 1, "*SET_SEGMENT_GENERAL": 1}
    assert [r["line"] for r in data["sets"]] == [2, 6, 9]


def test_discrete_invalid_member_identity_is_not_a_zero_count(tmp_path):
    data = inspect(tmp_path, "*SET_DISCRETE\n43\n11,2.5\n")
    row, = data["sets"]
    assert row["sid"] == 43 and row["members"] is None and row["error"]
    assert any("*SET_DISCRETE" in s for s in data["summary"]["warnings"])


@pytest.mark.parametrize("row", ["11,-2", "1,2,3,4,5,6,7,8,9"])
def test_discrete_negative_or_extra_fields_never_count_a_partial_row(tmp_path, row):
    data = inspect(tmp_path, f"*SET_DISCRETE\n43\n1,2\n{row}\n")
    item, = data["sets"]
    assert item["sid"] == 43 and item["members"] is None and item["error"]


def test_segment_nodes_never_become_scalar_members(tmp_path):
    data = inspect(tmp_path, "*SET_SEGMENT_TITLE\nSurface\n81\n11,12,13,14\n14,15,16,17\n")
    item, = data["sets"]
    assert item["title"] == "Surface" and item["sid"] == 81
    assert item["member_form"] == "segments" and item["members"] is None


def test_collect_headers_keep_distinct_source_locations(tmp_path):
    data = inspect(tmp_path, "*SET_NODE_GENERAL_COLLECT\n77\nPART,2\n*SET_NODE_GENERAL_COLLECT\n77\nPART,3\n")
    assert [(s["line"], s["sid"], s["members"]) for s in data["sets"]] == [(2, 77, None), (5, 77, None)]
