"""Find contact creation precisely without relabelling host recipes as native checks."""
import asyncio

import pytest

from examples.workflows.engineering_request import call, connect
from ls_prepost_mcp.automation.contact_recipes import TYPES
from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model.contacts import RECIPES
from ls_prepost_mcp.service import Service


@pytest.mark.parametrize("family", sorted(RECIPES))
def test_creation_name_and_physical_keyword_resolve_only_the_requested_family(tmp_path, family):
    service = Service(Settings(tmp_path))
    assert set(TYPES) == set(RECIPES)
    ident = "contact:" + family
    expected, = service.find_recipe(ident, include_candidates=True)
    assert expected["id"] == ident and expected["reference"].startswith(ident + "@")
    assert expected["tier"] == "candidate" and expected["verification_level"] == "L1"
    assert not expected["native_executed"] and expected["versions_verified"] == []
    keyword = RECIPES[family]
    for query in (family, " " + family.upper() + " ", keyword, keyword.lstrip("*").lower()):
        assert not service.find_recipe(query)
        assert service.find_recipe(query, include_candidates=True) == [expected]
        assert service.find_recipe(query, "P06", "keyword", 1, True) == [expected]
        assert not service.find_recipe(query.strip() + "@stale", include_candidates=True)
        assert not service.find_recipe(query, "P06", "cfile", include_candidates=True)
        assert not service.find_recipe(query, "P08", include_candidates=True)
    assert not service.find_recipe(ident + "@stale", include_candidates=True)
    assert not list(tmp_path.iterdir())


def test_inspection_recipes_remain_distinct_from_creation(tmp_path):
    service = Service(Settings(tmp_path))
    verified = service.find_recipe(task_id="P06")
    assert len(verified) == 5
    assert all(row["id"].startswith("contact_check_") and row["tier"] == "T2" for row in verified)
    assert all(service.find_recipe(row["id"], limit=1)[0]["id"] == row["id"] for row in verified)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(("text", "tool", "token"), [
    ("automatic_single_surface", "create_entities", "add_contact"),
    ("contact:", "find_recipe", "include_candidates"),
    ("native_contact", "check_model", "native_contact"),
    ("correct_contact", "mesh_ops", "correct_contact"),
])
def test_compact_first_sentence_identifies_the_operation(tmp_path, text, tool, token):
    compact = CompactTools(Service(Settings(tmp_path)))
    rows = compact.lspp_find_operations(text, limit=50)["operations"]
    hit, = [row for row in rows if row["name"] == tool]
    assert token in hit["summary"] and len(hit["summary"]) <= 220
    if tool == "find_recipe":
        assert "contact:" in hit["summary"]
    assert not list(tmp_path.iterdir())


async def _probe(work, profile):
    work.mkdir()
    async with connect(work, profile) as session:
        if profile == "full":
            tools = {t.name: t for t in (await session.list_tools()).tools}
            description = tools["create_entities"].description
        else:
            listing = await call(session, profile, "lspp_find_operations", query="automatic_single_surface")
            assert "create_entities" in {row["name"] for row in listing["operations"]}
            detail = await call(session, profile, "lspp_describe_operation", operation="create_entities")
            description = detail["description"]
        assert all(family in description for family in RECIPES)
        assert all(token in description for token in ("params.fs", "part_set", "segment_set", "node_set", "side B"))
        search = dict(query="automatic_single_surface", task_id="P06")
        assert not await call(session, profile, "find_recipe", **search)
        row, = await call(session, profile, "find_recipe", **search, include_candidates=True)
        assert row["id"] == "contact:automatic_single_surface" and row["native_executed"] is False
        assert row["parameters"]["required"] == ["units", "a", "params"]
        assert "b" not in row["parameters"]["properties"]
        assert await call(session, profile, "find_recipe", query=row["reference"], include_candidates=True) == [row]
        assert not list((work / "jobs").glob("*"))


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_stdio_creation_discovery_in_both_profiles(tmp_path, profile):
    asyncio.run(_probe(tmp_path / profile, profile))
