"""Synthetic inputs only. Vendor references and indexes never ship with the tests."""

import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from ls_prepost_mcp.knowledge_index import build_index, chunks, search_index
from tools import prepare_lspp_references as prepare


def fake_reader(monkeypatch, bad_page=None, revised=True):
    class Page:
        def __init__(self, number):
            self.number = number

        def extract_text(self):
            if self.number == bad_page:
                return "wrong page number"
            label = "Rev.11 May 14, 2024" if revised else "Unexpected edition"
            text = f"LS-PrePost Scripting {label}" if self.number == 1 else f"SyntheticGauge{self.number}"
            return f"{self.number}\n{text}"

    pages = [Page(i) for i in range(1, 194)]
    pdf = SimpleNamespace(is_encrypted=False, pages=pages)
    monkeypatch.setitem(sys.modules, "pypdf", SimpleNamespace(PdfReader=lambda _: pdf))


def test_private_manifest_maps_pdf_pages_and_stays_hidden(tmp_path, monkeypatch):
    fake_reader(monkeypatch)
    pdf = tmp_path / "example.pdf"
    pdf.write_bytes(b"%PDF-fictional")
    output = tmp_path / "refs"
    assert prepare.prepare(output, pdf) == 1
    manifest = output / "manifest.private.json"
    row, = json.loads(manifest.read_bytes())
    assert set(row) == {"id", "category", "version", "license", "path"}
    assert row["category"] == "api" and row["version"].startswith("Rev.11")
    content = Path(row["path"])
    assert content.parent == output
    identity, = json.loads((output / "identities.private.json").read_bytes())
    assert identity["source_sha256"] == hashlib.sha256(pdf.read_bytes()).hexdigest()
    assert identity["extracted_sha256"] == hashlib.sha256(content.read_bytes()).hexdigest()
    docs = list(chunks(content, source_id=row["id"], category="api", version=row["version"],
                       license=row["license"], locator="local://" + row["id"]))
    assert len(docs) == 193 and all(doc.visibility == "private" for doc in docs)
    assert docs[16].title.endswith("p. 17") and "SyntheticGauge17" in docs[16].text
    index = tmp_path / "refs.sqlite"
    build_index(index, docs)
    assert search_index(index, "SyntheticGauge17", category="api") == []
    hits = search_index(index, "SyntheticGauge17", category="api", include_private=True)
    assert any(h["title"] == docs[16].title for h in hits)
    before = manifest.read_bytes()
    with pytest.raises(FileExistsError):
        prepare.prepare(output, pdf)
    assert manifest.read_bytes() == before


@pytest.mark.parametrize("broken, revised", [(77, True), (None, False)])
def test_reject_misnumbered_pages_or_unrecognized_edition(tmp_path, monkeypatch, broken, revised):
    fake_reader(monkeypatch, bad_page=broken, revised=revised)
    pdf = tmp_path / "example.pdf"
    pdf.write_bytes(b"%PDF-fictional")
    with pytest.raises(ValueError):
        prepare.prepare(tmp_path / "refs", pdf)
    assert not (tmp_path / "refs").exists()


@pytest.mark.parametrize("blocked", ["local-book", "FANGZHEN", "deployed_wings"])
def test_reject_restricted_inputs_and_destinations_before_read(tmp_path, blocked):
    forbidden = tmp_path / blocked
    with pytest.raises(ValueError, match="restricted"):
        prepare.prepare(tmp_path / "external", forbidden / "dummy.pdf")
    with pytest.raises(ValueError, match="restricted"):
        prepare.prepare(forbidden / "export", tmp_path / "dummy.pdf")


def test_reject_project_paths_and_empty_input(tmp_path):
    with pytest.raises(ValueError, match="Repository"):
        prepare.prepare(prepare.ROOT / "index", tmp_path / "dummy.pdf")
    with pytest.raises(ValueError, match="Repository"):
        prepare.prepare(tmp_path / "index", prepare.ROOT / "dummy.pdf")
    with pytest.raises(ValueError, match="Supply"):
        prepare.prepare(tmp_path / "empty")


def synthetic_html(number):
    return f"""<html><body>
        <a class="book_link">LS-PrePost User's Guide</a><nav>OutOfScope</nav>
        <div id="doc_page"><div class="section"><h2>{number}. Synthetic chapter</h2>
          <p>Alpha<script>HiddenCode</script>Beta</p>
          <div class="section"><h3>Example</h3>
          <table><tr><td>FictitiousCommand</td><td>Sample</td></tr></table></div>
        </div></div><footer>Release 2027 R1</footer></body></html>"""


def test_html_removes_navigation_and_script_and_keeps_rows(tmp_path):
    pytest.importorskip("lxml.html")
    pages = [tmp_path / "guide.html", tmp_path / "commands.html"]
    for page, chapter in zip(pages, ["2.1", "10.4"], strict=True):
        page.write_text(synthetic_html(chapter), encoding="utf8")
    output = tmp_path / "external"
    assert prepare.prepare(output, guide_pages=pages) == 2
    rows = json.loads((output / "manifest.private.json").read_bytes())
    assert [r["category"] for r in rows] == ["user_guide", "command"]
    for row in rows:
        content = Path(row["path"]).read_text(encoding="utf8")
        assert "### Example" in content and "FictitiousCommand | Sample" in content
        assert "OutOfScope" not in content and "HiddenCode" not in content
    with pytest.raises(ValueError, match="Duplicate"):
        prepare.prepare(tmp_path / "duplicate", guide_pages=[pages[0], pages[0]])
    assert not (tmp_path / "duplicate").exists()


@pytest.mark.parametrize("edit", [
    ("2027 R1", "2026 R1"), ("LS-PrePost", "OtherProduct"), ("2.1.", "88.1."),
    ('id="doc_page"', 'id="login"'),
])
def test_html_reject_wrong_layout_or_release(tmp_path, edit):
    pytest.importorskip("lxml.html")
    page = tmp_path / "page.html"
    page.write_text(synthetic_html("2.1").replace(*edit), encoding="utf8")
    with pytest.raises(ValueError):
        prepare.prepare(tmp_path / "refs", guide_pages=[page])
    assert not (tmp_path / "refs").exists()
