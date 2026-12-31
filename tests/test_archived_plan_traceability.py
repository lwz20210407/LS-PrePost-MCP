"""The archived plan accounts for all compatibility aliases and no current tools."""

import pytest

from ls_prepost_mcp.operation_registry import OPERATIONS
from tools import validate_development_plan as plan


def test_plan_follows_registry_after_legacy_module_became_a_reexport():
    groups = plan.registry_groups()
    for kind in ("service", "knowledge"):
        assert groups[kind] == {r.name for r in OPERATIONS if r.kind == kind and r.legacy_until}
    assert groups["current"] == {r.name for r in OPERATIONS if r.legacy_until is None}
    assert sum(map(len, groups.values())) == len(OPERATIONS)
    result = plan.validate()
    assert result["service_tools"] == 138 and result["knowledge_tools"] == 4
    assert result["current_tools_outside_archived_plan"] == len(groups["current"])


@pytest.mark.parametrize(("change", "message"), [
    ({"name": "extra_tool"}, "Unassigned service tools"),
    ({"name": "extra_tool", "kind": "knowledge"}, "Archived knowledge tool ownership"),
    ({"name": "extra_tool", "kind": "other"}, "Unknown tool kind"),
    ({"name": "extra_tool", "legacy_until": ""}, "Missing compatibility period"),
    ({"name": "extra_tool", "legacy_until": None}, "Unassigned current tool"),
    ({}, "Duplicate registered tools"),
])
def test_plan_rejects_unassigned_or_malformed_records(change, message, monkeypatch):
    read = plan.read_json
    data = read("operations.json")
    base = next(r for r in data["operations"] if r.get("kind", "service") == "service" and r["legacy_until"])
    data["operations"].append({**base, **change})
    monkeypatch.setattr(plan, "read_json", lambda n: data if n == "operations.json" else read(n))
    with pytest.raises(ValueError, match=message):
        plan.validate()
