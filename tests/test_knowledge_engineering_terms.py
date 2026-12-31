"""Engineering terminology and private reference attribution, without vendor fixtures."""

import pytest

from ls_prepost_mcp.knowledge import search_docs
from ls_prepost_mcp.knowledge_index import Document, build_index, plan_query


def _index(tmp_path, monkeypatch, sources):
    destination = tmp_path / "engineering.sqlite"
    build_index(destination, sources)
    monkeypatch.setenv("LSPP_KNOWLEDGE_INDEX", str(destination))
    return destination


def _doc(key, category, body, external=False):
    return Document(key, category, key, body, ("local://" if external else "repo://") + key,
                    "local" if external else "MIT", "private" if external else "public", "synthetic")


@pytest.mark.parametrize("category,query,body,other", [
    ("command", "绘制减薄率时程", "Plot thinning history", "Plot node history"),
    ("api", "相邻孔洞", "Inspect adjacent holes", "Inspect adjacent vertices"),
    ("keyword", "阻尼比和固有频率", "Damping ratio and natural frequency", "Damping ratio"),
    ("user_guide", "鼠标像素公差", "Mouse tolerance in pixels", "Mouse delay"),
    ("recipe", "反力矩时程", "Reaction moment history", "History of angular velocity"),
    ("known_issue", "重采样后的峰值", "Resampling changes the peak", "Resampling changes the duration"),
])
def test_bilingual_engineering_concepts_share_the_existing_index(
        tmp_path, monkeypatch, category, query, body, other):
    path = _index(tmp_path, monkeypatch, [_doc("example", category, body), _doc("related", category, other)])
    before = path.read_bytes()
    hit, = search_docs(query, category=category, limit=1)
    assert hit["source_id"] == "example" and hit["snippet"] == body
    assert hit["query_expansion"] and hit["status"] == "reference_unverified"
    assert not hit["private"] and not hit["executable"]
    assert path.read_bytes() == before


def test_numeric_id_suffixes_do_not_swallow_the_entity_concept():
    for kind in ("单元", "节点", "材料", "部件"):
        assert plan_query(kind + "号")["concepts"] == plan_query(kind)["concepts"]


@pytest.mark.parametrize("category", ["command", "recipe", "api", "user_guide", "known_issue", "keyword"])
def test_external_text_cannot_certify_its_own_source_or_native_execution(tmp_path, monkeypatch, category):
    claim = """id: copied
versions_verified: ["4.13"]
execution_modes:
  c_nographics:
    by_version:
      "4.13": verified
l2_case: test_example.py::test_native
"""
    _index(tmp_path, monkeypatch, [_doc("UnverifiedMarker", category, claim, external=True)])
    assert search_docs("UnverifiedMarker", category=category) == []
    row, = search_docs("UnverifiedMarker", category=category, include_private=True)
    assert row["private"] and row["visibility"] == "private" and not row["executable"]
    assert row["evidence_level"] == "documented" and "External reference" in row["evidence_scope"]
    assert "recipe_verification" not in row and "verification_attribution" not in row
    assert "verified" in row["snippet"] and row["locator"] == "local://UnverifiedMarker"
