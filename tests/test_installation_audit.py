"""Read-only reconciliation of A08 installed candidates using original fixtures."""

import asyncio
import json

import pytest

from examples.workflows import installation_audit as client
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    root = tmp_path / "original"
    template = root / "kwtemplate" / "control" / "template.k"
    template.parent.mkdir(parents=True)
    template.write_text("*KEYWORD\n*PARAMETER\nIT,2\n*CONTROL_TERMINATION\n&T\n*END\n", encoding="utf-8")
    info = template.parent / "info.txt"
    info.write_text("fixture usage text", encoding="utf-8")
    filters = root / "kwfilter"
    filters.mkdir()
    (filters / "material.txt").write_text("*MAT_001\n", encoding="utf-8")
    (filters / "database.txt").write_text("*DATABASE_*\n", encoding="utf-8")
    model = tmp_path / "panel.k"
    model.write_text("*KEYWORD\n*MAT_001_TITLE\nOriginal\n1,1,100,0.3\n*END\n", encoding="utf-8")
    monkeypatch.setenv("LSPP_TEMPLATE_ROOT", str(root))
    monkeypatch.setattr(Settings, "native_executable", lambda *_: pytest.fail("Unexpected executable access"))
    service = Service(Settings(tmp_path))
    calls = []

    async def local(session, profile, operation, **arguments):
        assert operation in {
            "list_installation_assets",
            "find_recipe",
            "describe_installed_template",
            "apply_keyword_filter",
        }
        calls.append(operation)
        return getattr(service, operation)(**arguments)

    monkeypatch.setattr(client, "call", local)
    return root, model, service, calls


def test_coverage_and_privacy(fixture):
    root, model, service, calls = fixture
    before = model.read_bytes()
    snapshot = asyncio.run(client.audit(None, "compact", root, model))
    assert (snapshot["templates"], snapshot["filters"], snapshot["unsupported"]) == (1, 2, 0)
    assert snapshot["matched_filters"] == 1 and snapshot["records"][0]["match_count"] == 1
    (row,) = [r for r in snapshot["records"] if r["kind"] == "template"]
    assert row["parameters"] == 1 and row["usage_sha256"] and row["reference"].endswith("@" + row["sha256"])
    assert snapshot["records_sha256"] == client.checksum(snapshot["records"])
    assert calls.count("apply_keyword_filter") == 2 and calls.count("describe_installed_template") == 1
    text = json.dumps(snapshot)
    assert all(
        s not in text for s in (str(root), "template.k", "fixture usage", "*MAT", "*CONTROL", "DATABASE")
    )
    assert before == model.read_bytes() and not service.jobs.root.exists()


def test_unsupported_not_counted_as_executable(fixture):
    root, _, service, _ = fixture
    (root / "kwtemplate/control/template.k").write_text("*END\n", encoding="utf-8")
    snapshot = asyncio.run(client.audit(None, "full", root))
    assert snapshot["unsupported"] == 1 and snapshot["matched_filters"] is None
    (rejected,) = [r for r in snapshot["records"] if r["support"] == "unsupported"]
    assert rejected["kind"] == "template" and "reference" not in rejected
    assert not service.jobs.root.exists()


@pytest.mark.parametrize(
    "fault",
    [
        "duplicate",
        "unexpected",
        "truncated",
        "native",
        "wrong_pin",
        "old_schema",
        "template_changed",
        "model_changed",
        "usage_changed",
        "order",
    ],
)
def test_partial_or_changed_results_cannot_be_reported(monkeypatch, fixture, fault):
    root, model, _, _ = fixture
    call = client.call

    async def corrupt(session, profile, operation, **kwargs):
        raw = await call(session, profile, operation, **kwargs)
        if operation == "find_recipe":
            template = next((r for r in raw if r["adapter_kind"] == "installed_template"), None)
            if fault == "duplicate":
                raw.append(raw[0])
            if fault == "unexpected":
                raw[0]["resource"]["id"] = "unknown"
            if fault == "truncated":
                return [r for r in raw if r is not template]
            if fault == "native":
                template["versions_verified"] = ["9.9"]
            if fault == "wrong_pin":
                template["reference"] += "a"
            if fault == "old_schema":
                template["parameters"]["properties"]["values"]["properties"]["T"]["default"] = 99
        if operation == "describe_installed_template":
            if fault == "template_changed":
                (root / "kwtemplate/control/template.k").write_text("*END\n", encoding="utf-8")
            if fault == "usage_changed":
                (root / "kwtemplate/control/info.txt").write_text("modified", encoding="utf-8")
        if operation == "apply_keyword_filter":
            if fault == "model_changed":
                model.write_text("*KEYWORD\n*END\n", encoding="utf-8")
            if fault == "order":
                raw["matches"] = [dict(block_index=i) for i in [4, 2]]
        return raw

    monkeypatch.setattr(client, "call", corrupt)
    with pytest.raises(ValueError):
        asyncio.run(client.audit(None, "compact", root, model))


def test_empty_catalog_is_explicit(fixture):
    root, _, _, _ = fixture
    for path in (root / "kwfilter").glob("*.txt"):
        path.unlink()
    (root / "kwtemplate/control/template.k").unlink()
    with pytest.warns(RuntimeWarning, match="no supported catalog paths"):
        result = asyncio.run(client.audit(None, "compact", root))
    assert result["status"] == "empty" and result["records"] == []


def test_split_above_search_limit(monkeypatch):
    rows = [{"origin": "installation", "resource": {"id": str(i)}} for i in range(67)]

    async def search(_session, _profile, _operation, query, limit, **kwargs):
        return rows[-17:] if query == "template" else rows[:limit]

    monkeypatch.setattr(client, "call", search)
    ids = {r["resource"]["id"] for r in rows}
    assert set(asyncio.run(client.discover(None, "full", ids))) == ids
