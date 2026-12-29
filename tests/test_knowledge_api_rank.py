"""A compound API query must distinguish an intact spelling from token coincidences."""

import pytest

from ls_prepost_mcp.knowledge_index import Document, build_index, search_index


def _document(name, body, visibility="public"):
    return Document("test-docs", "api", name, body, "local://test", "MIT", visibility)


@pytest.mark.parametrize("query,split", [
    ("scan_samples", "scan samples"),
    ("scanSamples", "scan samples"),
    ("scanSampleIDs", "scan sample IDs"),
    ("list_records2", "list records 2"),
    ("Vault.scan_samples", "vault scan samples"),
])
def test_complete_identifier_in_manual_precedes_split_components(tmp_path, query, split):
    index = tmp_path / "api.db"
    manual = _document("Operation list", "Usage " + "words " * 60 + f"({query.upper()}): one argument", "private")
    exact = _document(query, query)
    other = _document("Other." + query, query)
    longer = _document("Compound", f"P{query}X {split}")
    partial = _document("Samples", split)
    build_index(index, [partial, longer, exact, other, manual])
    hits = search_index(index, query, category="api", limit=5, include_private=True)
    assert [r["title"] for r in hits[:3]] == [exact.title, other.title, manual.title]
    assert {r["title"] for r in hits[3:]} == {partial.title, longer.title}
    assert all(row["category"] == "api" for row in hits)
    public = search_index(index, query, category="api", limit=5)
    assert public == [r for r in hits if not r["private"]]
    assert search_index(index, query, category="api", limit=3, include_private=True) == hits[:3]


@pytest.mark.parametrize("text", ["scan_samples_extra", "xscan_samples", "scan_samples2", "longer.scan_samples3"])
def test_embedded_suffix_or_prefix_is_not_an_identifier_boundary(tmp_path, text):
    index = tmp_path / "api.db"
    near = _document("Other", f"{text} scan samples")
    exact = _document("Details", "words " * 80 + "Engine.scan_samples(x)")
    build_index(index, [near, exact])
    rows = search_index(index, "scan_samples", category="api")
    assert [r["title"] for r in rows] == [exact.title, near.title]


def test_split_components_remain_retrievable_without_any_whole_identifier(tmp_path):
    index = tmp_path / "api.db"
    near = _document("Components", "scan receives many samples")
    build_index(index, [near])
    row, = search_index(index, "scan_samples", category="api")
    assert row["title"] == near.title
