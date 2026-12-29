"""A05.3. A valid mixed-element keyword query may bind shell and solid picks."""

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.test_paired_macro_pick_jobs import MODEL, SETS

ENDPOINTS = """*PART
beam
22,3,3
*PART
spring
23,4,4
*SECTION_BEAM
3,1
.1,.1,.1,.1
*SECTION_DISCRETE
4,0
*ELEMENT_BEAM
102,22,1,2,6
*ELEMENT_DISCRETE
103,23,3,4
"""
MIXED = MODEL.replace("*INCLUDE\nsets.k\n", ENDPOINTS + SETS)
PICKS = {"node": ("N1", "n", 8), "shell": ("E1", "e", 100),
         "solid": ("E2", "e", 101), "part": ("P1", "p", 21)}


def query(service, path, kind):
    selection = dict(entity_type=kind, predicate=dict(kind="sets", ids=[20], set_type=kind))
    return service.query_entities(str(path), selection)


def macro(kinds):
    commands = ["*macro begin select"]
    for kind in kinds:
        name, suffix, _ = PICKS[kind]
        target = "solid" if kind == "part" else kind
        commands.extend(["genselect clear", "genselect target " + target,
                         f"genselect {target} add {kind} &{{{name}}}({suffix})"])
    return "\n".join([*commands, "*macro end"])


def test_mixed_keyword_picks_recheck_each_family_from_one_deck(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    service = Service(Settings(tmp_path))
    path = tmp_path / "mixed.k"
    path.write_bytes(MIXED.encode())
    expected = {}
    for kind, (name, _, uid) in PICKS.items():
        result = query(service, path, kind)
        assert result["status"] == "succeeded", result.get("error") or result["warnings"]
        data = result["data"]
        assert not result["warnings"] and "omitted_element_keywords" not in data
        assert "N1/N2" in data["beam_scope"] and "N1/N2" in data["discrete_scope"]
        assert data["count"] == 1 and data["entities"][0]["entity_id"] == uid
        expected[name] = dict(entity_type=kind, entity_id=uid, job_id=result["job_id"])
    jobs = {key: row["job_id"] for key, row in expected.items()}
    prepared = service.prepare_native_program("macro", code=macro(PICKS), macro_pick_jobs=jobs)
    assert prepared["status"] == "prepared"
    data = prepared["data"]
    assert data["macro_pick_binding"]["picks"] == expected
    assert data["native_macro"]["parameters"] == {n: uid for n, _, uid in PICKS.values()}
    for kind, (_, _, uid) in PICKS.items():
        assert f" add {kind} {uid}\n" in data["rendered_source"]
    assert path.read_bytes() == MIXED.encode()


@pytest.mark.parametrize("kind", ["shell", "solid"])
@pytest.mark.parametrize("original,replacement,omitted", [
    ("102,22,1,2,6", "102,22,1,9,6", "*ELEMENT_BEAM"),
    ("103,23,3,4", "103,23,3,9", "*ELEMENT_DISCRETE"),
    ("102,22,1,2,6", "102,99,1,2,6", "*ELEMENT_BEAM"),
    ("*SECTION_DISCRETE\n4,0", "*SECTION_DISCRETE\n5,0", "*ELEMENT_DISCRETE"),
    ("*END", "*ELEMENT_MASS\n104,1,7\n*END", "*ELEMENT_MASS"),
])
def test_partial_element_query_still_cannot_bind_a_macro(tmp_path, kind, original, replacement, omitted):
    pytest.importorskip("ansys.dyna.core")
    service = Service(Settings(tmp_path))
    path = tmp_path / "mixed.k"
    raw = MIXED.replace(original, replacement).encode()
    path.write_bytes(raw)
    result = query(service, path, kind)
    assert result["status"] == "partial" and result["warnings"]
    assert result["data"]["omitted_element_keywords"] == [omitted]
    assert {c["name"]: c["status"] for c in result["checks"]}["requested_properties"] == "missing"
    jobs = {PICKS[kind][0]: result["job_id"]}
    with pytest.raises(ValueError, match="query_entities"):
        service.prepare_native_program("macro", code=macro([kind]), macro_pick_jobs=jobs)
    assert path.read_bytes() == raw
