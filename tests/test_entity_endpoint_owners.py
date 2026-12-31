"""G03/G04 keyword queries. Endpoints can own nodes, orientation and vector IDs cannot."""

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

SOURCE = """*KEYWORD
*NODE
11,0,0,0
22,1,0,0
33,2,0,0
44,3,0,0
55,4,0,0
*ELEMENT_BEAM
61,7,11,22,55
*ELEMENT_DISCRETE
71,8,22,33,55
72,9,22,44
73,10,22,33
*PART
beam
7,37,17
*PART
discrete A
8,38,18
*PART
discrete B
9,38,19
*PART
discrete C
10,38,20
*SECTION_BEAM
37,1
.1,.1,.1,.1
*SECTION_DISCRETE
38,0
*MAT_ELASTIC
17,1,100,.25
*MAT_SPRING_ELASTIC
18,1
*MAT_SPRING_ELASTIC
19,2
*MAT_SPRING_ELASTIC
20,3
*SET_PART_LIST
99
7,8
*END
"""


def query(root, predicate, source=SOURCE, kind="node"):
    pytest.importorskip("ansys.dyna.core")
    path = root / "owned.k"
    raw = source.encode("ascii")
    path.write_bytes(raw)
    service = Service(Settings(root))
    request = dict(entity_type=kind, predicate=predicate)
    result = service.query_entities(str(path), request)
    assert path.read_bytes() == raw
    return result


def test_three_discrete_owners_and_beam_endpoint_without_orientation(tmp_path):
    result = query(tmp_path, {"kind": "all"})
    assert result["status"] == "succeeded", result.get("error") or result["warnings"]
    data = result["data"]
    assert data["read_only"] and "N1/N2" in data["discrete_scope"] and "N1/N2" in data["beam_scope"]
    assert [(r["entity_id"], r["part_ids"], r["material_ids"]) for r in data["entities"]] == [
        (11, [7], [17]), (22, [7, 8, 9, 10], [17, 18, 19, 20]), (33, [8, 10], [18, 20]),
        (44, [9], [19]), (55, [], []),
    ]


@pytest.mark.parametrize("predicate,expected", [
    (dict(kind="parts", ids=[8]), [22, 33]),
    (dict(kind="parts", ids=[7]), [11, 22]),
    (dict(kind="sets", set_type="part", ids=[99]), [11, 22, 33]),
    (dict(kind="boolean", operator="difference", operands=[
        dict(kind="sets", set_type="part", ids=[99]), dict(kind="parts", ids=[9])]), [11, 33]),
    (dict(kind="boolean", operator="intersection", operands=[
        dict(kind="parts", ids=[7]), dict(kind="parts", ids=[8])]), [22]),
    (dict(kind="boolean", operator="union", operands=[
        dict(kind="parts", ids=[7]), dict(kind="parts", ids=[9])]), [11, 22, 44]),
])
def test_part_and_set_filters_use_endpoint_ownership_inside_boolean(tmp_path, predicate, expected):
    result = query(tmp_path, predicate)
    assert result["status"] == "succeeded"
    assert [row["entity_id"] for row in result["data"]["entities"]] == expected


def test_discrete_part_bounds_exclude_vector_identifier_and_other_parts(tmp_path):
    result = query(tmp_path, {"kind": "ids", "ids": [8]}, kind="part")
    assert result["status"] == "succeeded"
    row, = result["data"]["entities"]
    assert row["element_counts"]["discrete"] == 1 and row["element_counts"]["beam"] == 0
    assert row["node_count"] == 2 and row["bounds"] == [[1., 0., 0.], [2., 0., 0.]]


@pytest.mark.parametrize("before,after", [
    ("71,8,22,33,55", "71,8,22,999,55"), ("71,8,22,33,55", "71,8,22,0,55"),
    ("71,8,22,33,55", "71,8,22,33.5,55"), ("71,8,22,33,55", "71,88,22,33,55"),
    ("71,8,22,33,55", "72,8,22,33,55"), ("*SECTION_DISCRETE\n38", "*SECTION_DISCRETE\n39"),
    ("*SECTION_DISCRETE\n38,0", "*SECTION_DISCRETE\n38,0\n*SECTION_DISCRETE\n38,0"),
])
def test_invalid_or_unverified_discrete_rows_do_not_imply_complete_ownership(tmp_path, before, after):
    result = query(tmp_path, {"kind": "ids", "ids": [22]}, SOURCE.replace(before, after))
    assert result["status"] == "partial", result.get("error")
    data = result["data"]
    assert data["omitted_element_keywords"] == ["*ELEMENT_DISCRETE"]
    assert "discrete_scope" not in data and data["entities"][0]["part_ids"] == [7]
    assert any("endpoints unverified" in warning for warning in result["warnings"])
    assert {c["name"]: c["status"] for c in result["checks"]}["requested_properties"] == "missing"


def test_mass_has_no_implicit_part_and_other_connectivity_is_marked(tmp_path):
    result = query(tmp_path, {"kind": "ids", "ids": [22]},
                   SOURCE.replace("*END", "*ELEMENT_MASS\n94,22,7\n*END"))
    assert result["status"] == "partial"
    assert result["data"]["omitted_element_keywords"] == ["*ELEMENT_MASS"]
    assert result["data"]["entities"][0]["material_ids"] == [17, 18, 19, 20]
    assert result["warnings"] == ["Ownership/bounds omit unsupported element connectivity"]
