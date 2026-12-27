"""A misspelled Part may not silently narrow an engineering selection."""

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service


@pytest.fixture
def query(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    model = tmp_path / "scope.k"
    raw = b"""*KEYWORD
*NODE
11,0,0,0
22,1,0,0
33,1,1,0
44,0,1,0
*ELEMENT_SHELL
51,7,11,22,33,44
*ELEMENT_DISCRETE
60,8,11,33
*PART
shell
7,37,17
*PART
connector
8,38,18
*SECTION_SHELL
37,2
.1,.1,.1,.1
*SECTION_DISCRETE
38,0
*MAT_ELASTIC
17,1,100,.25
*MAT_SPRING_ELASTIC
18,1
*END
"""
    model.write_bytes(raw)
    service = Service(Settings(tmp_path))
    yield lambda kind, pred: service.query_entities(str(model), dict(entity_type=kind, predicate=pred))
    assert model.read_bytes() == raw


@pytest.mark.parametrize("kind,predicate", [
    ("node", dict(kind="parts", ids=[99])),
    ("node", dict(kind="parts", ids=[8, 99])),
    ("shell", dict(kind="parts", ids=[7, 99])),
    ("solid", dict(kind="parts", ids=[99])),
    ("node", dict(kind="surface", part_ids=[99])),
    ("node", dict(kind="boolean", operator="intersection",
                  operands=[dict(kind="none"), dict(kind="parts", ids=[99])])),
])
def test_unresolved_part_rejects_every_operand(query, kind, predicate):
    result = query(kind, predicate)
    assert result["status"] == "failed" and not result["data"]
    assert "Part" in result["error"]["message"] and "99" in result["error"]["message"]


def test_a_known_part_with_no_shells_still_yields_a_valid_empty_selection(query):
    result = query("shell", dict(kind="parts", ids=[8]))
    assert result["status"] in {"partial", "succeeded"}
    assert result["data"]["count"] == 0 and result["data"]["entities"] == []
