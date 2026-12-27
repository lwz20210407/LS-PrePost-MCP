"""G01 and Q01 must still check part membership with a dev-only installation."""

import numpy as np
import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import KeywordDeck, basic_elements
from ls_prepost_mcp.domain.model.layouts import Unsupported
from ls_prepost_mcp.service import Service


def model(tmp_path, *lines):
    path = tmp_path / "connectivity.k"
    path.write_text("\n".join(["*KEYWORD", *lines, "*END", ""]), encoding="ascii")
    return path


@pytest.mark.parametrize("fixed", [False, True])
def test_standard_rows_are_explicit_ordered_and_read_only(tmp_path, fixed):
    def row(*ids):
        return "".join(f"{i:8}" for i in ids) if fixed else ",".join(map(str, ids))

    path = model(tmp_path, "*ELEMENT_SOLID", row(90, 1, 1, 2, 3, 4, 5, 6, 7, 8), "$ comment",
                 row(10, 2, 1, 2, 3, 4, 4, 4, 4, 4), "*ELEMENT_SHELL", row(16, 7, 1, 2, 3, 0))
    before = path.read_bytes()
    deck = KeywordDeck.load(path)
    solids = basic_elements.read_standard_elements(deck, "*ELEMENT_SOLID", 8)
    shells = basic_elements.read_standard_elements(deck, "*ELEMENT_SHELL", 4)
    assert all(a.dtype == np.int64 for a in solids + shells)
    assert [a.tolist() for a in solids] == [[90, 10], [1, 2], [[1, 2, 3, 4, 5, 6, 7, 8], [1, 2, 3, 4, 4, 4, 4, 4]]]
    assert [a.tolist() for a in shells] == [[16], [7], [[1, 2, 3, 0]]]
    assert path.read_bytes() == before


@pytest.mark.parametrize("card", [
    "*ELEMENT_SOLID\n1,2\n1,2,3,4,5,6,7,8",
    "*ELEMENT_SOLID\n1,2,1,2,3,4,5,6,7,8,0",
    "*ELEMENT_SOLID\n1,&P,1,2,3,4,5,6,7,8",
    "*ELEMENT_SOLID\n1,2,1,2,3,4,5,6,7,0",
    "*ELEMENT_SOLID\n1,2,1,2,3,4,5,6,7,8\n*ELEMENT_SOLID\n1,3,1,2,3,4,5,6,7,8",
    "*ELEMENT_SOLID\n1e0,2,1,2,3,4,5,6,7,8",
    "*ELEMENT_SOLID\n1,2,1,2,3,4,5,6,7,8\n*ELEMENT_SOLID_ORTHO\n2,3,1,2,3,4,5,6,7,8",
    "*ELEMENT_SOLID+\n1,2,1,2,3,4,5,6,7,8",
    "*ELEMENT_SOLID\n" + "".join(f"{i:8}" for i in range(1, 11)) + "extra",
])
def test_no_unreadable_row_is_silently_lost(tmp_path, card):
    path = model(tmp_path, card)
    with pytest.raises(Unsupported):
        basic_elements.read_standard_elements(KeywordDeck.load(path), "*ELEMENT_SOLID", 8)


def test_view_requires_elements_in_selected_part_under_minimal_install(tmp_path, monkeypatch):
    monkeypatch.setattr(basic_elements, "named_elements_available", lambda: False)
    path = model(tmp_path, "*NODE", "1,0,0,0", "2,1,0,0", "3,1,1,0", "4,0,1,0",
                 "*ELEMENT_SHELL", "1,3,1,2,3,4", "*PART", "visible", "3,1,1", "*PART", "empty", "4,1,1")
    service = Service(Settings(tmp_path))

    def prepare(pid):
        return service.set_view(model=str(path), view="front", projection="parallel",
                                center_on=dict(entity_type="part", predicate=dict(kind="parts", ids=[pid])))

    assert prepare(3)["data"]["center_part_ids"] == [3]
    with pytest.raises(ValueError, match="requires shell or solid"):
        prepare(4)
