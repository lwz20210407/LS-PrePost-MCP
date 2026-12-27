"""Synthetic inputs only. Vendor references and indexes never ship with the tests."""

import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from ls_prepost_mcp.knowledge_index import build_index, chunks, search_index
from tools import prepare_lspp_references as prepare


def fake_reader(monkeypatch, bad_page=None, revised=True, custom=None):
    class Page:
        def __init__(self, number):
            self.number = number

        def extract_text(self):
            if self.number == bad_page:
                return "wrong page number"
            label = "Rev.11 May 14, 2024" if revised else "Unexpected edition"
            text = f"LS-PrePost Scripting {label}" if self.number == 1 else f"SyntheticGauge{self.number}"
            text = (custom or {}).get(self.number, text)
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


@pytest.mark.parametrize("sections", [
    pytest.param(("3.2", "3.3", "3.8", "4.1", "4.2", "6.1", "6.2", "6.3", "6.4",
                  "7.1", "7.2", "7.7", "7.8", "7.9", "7.11", "7.13"), id="fem-general-tools"),
    pytest.param(("2.3", "2.5", "3.10", "3.11", "5.1", "5.2", "5.3", "5.4", "5.5", "6.5", "6.6",
                  "7.3", "7.4", "7.5", "7.6", "7.10", "7.12", "8.3", "8.4", "8.7", "8.14"),
                 id="geometry-examples-applications"),
])
def test_observed_guide_chapters_have_individual_private_sources(tmp_path, sections):
    pytest.importorskip("lxml.html")
    files = []
    for section in sections:
        page = tmp_path / f"guide_{section}.html"
        probe = "Gauge" + section.replace(".", "q")
        page.write_text(synthetic_html(section).replace("Sample", probe), encoding="utf8")
        files.append(page)
    output = tmp_path / "converted"
    assert prepare.prepare(output, guide_pages=files) == len(sections)
    manifest = json.loads((output / "manifest.private.json").read_bytes())
    identities = json.loads((output / "identities.private.json").read_bytes())
    for chapter, source, row, audit in zip(sections, files, manifest, identities, strict=True):
        assert row["id"] == audit["id"] == "ansys-lspp-v271-" + chapter.replace(".", "-")
        assert row["version"] == "2027 R1 (v271)" and row["category"] == "user_guide"
        assert audit["source_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
        assert audit["extracted_sha256"] == hashlib.sha256(Path(row["path"]).read_bytes()).hexdigest()
    index = tmp_path / "private.sqlite"
    docs = private_index(output, index)
    assert {doc.source_id for doc in docs} == {row["id"] for row in manifest}
    for section, row in zip(sections, manifest, strict=True):
        probe = "Gauge" + section.replace(".", "q")
        assert not search_index(index, probe, category="user_guide")
        matches = search_index(index, probe, category="user_guide", include_private=True)
        assert matches[0]["locator"] == "local://" + row["id"]


def test_deep_numbered_guide_sections_keep_their_parent_topic_and_private_line_reference(tmp_path):
    pytest.importorskip("lxml.html")
    sections = (
        "<h3>6.4.1. Synthetic panel</h3><h4>6.4.1.1. Grid</h4>"
        "<h5>6.4.1.1.1. Scope</h5><h6>6.4.1.1.1.1. Ruler</h6>"
        "<h6>6.4.1.1.1.1.1. Gray scale</h6><p>FictionalProbe917.</p>"
        "<p>## This literal is part of a command example</p>"
        "<h4>6.4.1.2. Neighbor</h4><p>FictionalProbe918.</p>"
        "<h3>6.4.2. Different panel</h3><h4>6.4.2.1. Filter</h4><p>FictionalProbe919.</p>"
    )
    source = tmp_path / "post.html"
    source.write_text(synthetic_html("6.4").replace("<h3>Example</h3>", sections), encoding="utf8")
    output = tmp_path / "out"
    assert prepare.prepare(output, guide_pages=[source]) == 1
    index = tmp_path / "guide.sqlite"
    docs = private_index(output, index)
    assert not search_index(index, "FictionalProbe917", category="user_guide")
    by_line = {doc.title: doc for doc in docs}
    title = ("6.4.1. Synthetic panel > 6.4.1.1. Grid > 6.4.1.1.1. Scope > "
             "6.4.1.1.1.1. Ruler > 6.4.1.1.1.1.1. Gray scale")
    assert "FictionalProbe917" in by_line[title].text
    assert "## This literal" in by_line[title].text
    assert "FictionalProbe918" in by_line["6.4.1. Synthetic panel > 6.4.1.2. Neighbor"].text
    assert "FictionalProbe919" in by_line["6.4.2. Different panel > 6.4.2.1. Filter"].text
    hits = search_index(index, "FictionalProbe917", category="user_guide", include_private=True)
    assert hits[0]["title"] == title and hits[0]["locator"] == "local://ansys-lspp-v271-6-4"
    assert hits[0]["line_start"] == by_line[title].line_start
    assert hits[0]["line_end"] == by_line[title].line_end


@pytest.mark.parametrize("broken", [
    "<h2>6.4. Repeated root</h2>",
    "<h3>6.3.1. Different root</h3>",
    "<h4>6.4.1.1. Missing parent</h4>",
    "<h3>6.4.1. First</h3><h3>6.4.1. Duplicate</h3>",
    "<h3>6.4.1. First</h3><h3>6.4.2. Second</h3><h4>6.4.1.1. Stale parent</h4>",
    "<h3>6.4.1. First</h3><h5>6.4.1.1. Wrong heading level</h5>",
    ("<h3>6.4.1. First</h3><h4>6.4.1.1. Second</h4><h5>6.4.1.1.1. Third</h5>"
     "<h6>6.4.1.1.1.1. Fourth</h6><h6>6.4.1.1.1.1.1. Fifth</h6><h6>6.4.1.1.1.1.1.1. Too deep</h6>"),
])
def test_foreign_or_ambiguous_numbered_headings_do_not_publish_a_manifest(tmp_path, broken):
    pytest.importorskip("lxml.html")
    source = tmp_path / "post.html"
    source.write_text(synthetic_html("6.4").replace("<h3>Example</h3>", broken), encoding="utf8")
    output = tmp_path / "out"
    with pytest.raises(ValueError):
        prepare.prepare(output, guide_pages=[source])
    assert not output.exists()


@pytest.mark.parametrize("edit", [
    ("2027 R1", "2026 R1"), ("LS-PrePost", "OtherProduct"), ("2.1.", "88.1."),
    ("2.1.", "8.13."),
    ('id="doc_page"', 'id="login"'),
])
def test_html_reject_wrong_layout_or_release(tmp_path, edit):
    pytest.importorskip("lxml.html")
    page = tmp_path / "page.html"
    page.write_text(synthetic_html("2.1").replace(*edit), encoding="utf8")
    with pytest.raises(ValueError):
        prepare.prepare(tmp_path / "refs", guide_pages=[page])
    assert not (tmp_path / "refs").exists()


def private_index(output, path):
    rows = json.loads((output / "manifest.private.json").read_bytes())
    docs = [doc for row in rows for doc in chunks(
        row["path"], source_id=row["id"], category=row["category"], version=row["version"],
        license=row["license"], locator="local://" + row["id"])]
    assert all(doc.visibility == "private" for doc in docs)
    build_index(path, docs)
    return docs


def test_pdf_wraps_are_conservative_searchable_and_page_bound(tmp_path, monkeypatch):
    pages = {
        2: "The fictitious radiomet\u00ad\nrical sample is ready.\nAnother vibra\u00adtion sample.",
        3: "The plate has a deforma-\ntion field.",
        4: "A deformation field.\nSee the deforma-\ntion sample.",
        5: "See the sili\u00ad",
        6: "cate matrix.",
    }
    fake_reader(monkeypatch, custom=pages)
    source = tmp_path / "example.pdf"
    raw = b"%PDF-fictional"
    source.write_bytes(raw)
    output = tmp_path / "refs"
    assert prepare.prepare(output, source) == 1
    assert source.read_bytes() == raw
    identity, = json.loads((output / "identities.private.json").read_bytes())
    assert identity["text_repair_v1"] == [
        dict(page=2, line=2, kind="soft_wrap"), dict(page=2, line=4, kind="soft_inline"),
        dict(page=4, line=3, kind="attested_wrap")]
    content = (output / "lstc-scripting-r11.md").read_bytes()
    assert identity["source_sha256"] == hashlib.sha256(raw).hexdigest()
    assert identity["extracted_sha256"] == hashlib.sha256(content).hexdigest()
    path = tmp_path / "probe.sqlite"
    docs = private_index(output, path)
    assert len(docs) == 193
    assert "radiometrical" in docs[1].text and "vibration" in docs[1].text
    assert "deforma-\ntion" in docs[2].text and docs[3].text.count("deformation") == 2
    assert "silicate" not in docs[4].text + docs[5].text
    assert not search_index(path, "radiometrical", category="api")
    hits = search_index(path, "radiometrical", category="api", include_private=True)
    assert len(hits) == 1 and hits[0]["title"].endswith("p. 2")
    assert hits[0]["private"] and hits[0]["locator"] == "local://lstc-scripting-r11"


@pytest.mark.parametrize("lines", [
    ["Load: 1.3e-", "04 strain."],
    ["Set LS-", "PrePost version."],
    ["Read SCLGet-", "Data from file."],
    ["map_raw = part_name\u00ad", "field_map alpha"],
    ["Page v2.1-", "3.1 complete."],
    ["Use -select\u00ad", "all options."],
    ["Read the pass-", "word column.", "A pass-word token.", "The password field."],
    ["Read the out-", "put field.", "An output value.", "The out and put tokens."],
    ["See the col-", "", "umn title."],
    ["This is some-\t", "thing else.", "Inspect something now."],
    ["This is deforma-", "tion here.", "model.update_deformation(value)"],
    ["This is a field-", "two cells.", "See fieldtwo(a)."],
    ["Column  some\u00ad", "thing else."],
    ["See the spec\u00ad", "  tral region."],
    ["The row ends here-", "another row starts here."],
    ["Some ordinary split", "word remains unchanged."],
])
def test_pdf_no_guessed_joins_or_cross_block_moves(lines):
    repairs = []
    assert prepare._page_lines(lines, 7, repairs) == [line.rstrip() for line in lines]
    assert not repairs


def test_html_retains_inline_words_blocks_and_command_boundaries(tmp_path):
    pytest.importorskip("lxml.html")
    source = tmp_path / "page.html"
    markup = synthetic_html("2.1").replace(
        "<div class=\"section\"><h3>",
        "<p>calib<em>ra<b>ti</b></em>on <i>table</i> and in\u00ad<b>ter\u200b</b>polation.</p>"
        "<p>first<br>second <code>raw\u00adcode</code> <kbd>-save</kbd> 4\u200b13</p>"
        "<pre>calib-\nration</pre><div class=\"section\"><h3>")
    source.write_text(markup, encoding="utf8")
    output = tmp_path / "refs"
    prepare.prepare(output, guide_pages=[source])
    row, = json.loads((output / "manifest.private.json").read_bytes())
    assert set(row) == {"id", "category", "version", "license", "path"}
    text = Path(row["path"]).read_text(encoding="utf8")
    assert "calibration table and interpolation." in text and "first second" in text
    assert "Alpha Beta" in text and "HiddenCode" not in text
    assert "raw\u00adcode" in text and "4\u200b13" in text and "-save" in text
    assert "calib- ration" in text and "FictitiousCommand | Sample" in text
    identity, = json.loads((output / "identities.private.json").read_bytes())
    assert identity["source_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert all(set(r) == {"line", "kind"} for r in identity["text_repair_v1"])
    path = tmp_path / "guide.sqlite"
    private_index(output, path)
    assert search_index(path, "calibration", category="user_guide") == []
    hit, = search_index(path, "calibration", category="user_guide", include_private=True)
    assert hit["private"] and hit["locator"] == "local://ansys-lspp-v271-2-1"
    assert hit["title"] == "2.1. Synthetic chapter"
    assert not search_index(path, "firstsecond", category="user_guide", include_private=True)
    assert not search_index(path, "alphabeta", category="user_guide", include_private=True)


def test_command_page_does_not_infer_option_spelling(tmp_path):
    pytest.importorskip("lxml.html")
    source = tmp_path / "commands.html"
    markup = synthetic_html("10.4").replace(
        "FictitiousCommand", "sample\u00adoption <code>display<br>info</code> "
        "<samp>-active\u200bgroup</samp> <kbd>read\u00adfile</kbd>")
    source.write_text(markup, encoding="utf8")
    output = tmp_path / "refs"
    prepare.prepare(output, guide_pages=[source])
    row, = json.loads((output / "manifest.private.json").read_bytes())
    content = Path(row["path"]).read_text(encoding="utf8")
    assert row["category"] == "command" and "display info" in content
    assert "sample\u00adoption" in content and "-active\u200bgroup" in content and "read\u00adfile" in content
    assert "displayinfo" not in content and "sampleoption" not in content


@pytest.mark.parametrize("encrypted, count", [(True, 193), (False, 192), (False, 194)])
def test_unsupported_pdf_cannot_be_repaired_into_a_supported_edition(tmp_path, monkeypatch, encrypted, count):
    pdf = SimpleNamespace(is_encrypted=encrypted, pages=[None] * count)
    monkeypatch.setitem(sys.modules, "pypdf", SimpleNamespace(PdfReader=lambda _: pdf))
    source = tmp_path / "input.pdf"
    source.write_bytes(b"%PDF-fictional")
    with pytest.raises(ValueError, match="Rev.11"):
        prepare.prepare(tmp_path / "refs", scripting_pdf=source)
    assert not (tmp_path / "refs").exists()


@pytest.mark.parametrize("label, replacement", [
    ("Release 2027 R1", "Release<script>x</script>2027 R1"),
    ("LS-PrePost User", "LS-PrePost<style>hidden</style>User"),
    ("2.1. Synthetic", "2.1.<iframe>ignore</iframe>Synthetic"),
])
def test_removed_html_cannot_create_a_valid_release_title_or_heading(tmp_path, label, replacement):
    pytest.importorskip("lxml.html")
    source = tmp_path / "page.html"
    source.write_text(synthetic_html("2.1").replace(label, replacement), encoding="utf8")
    with pytest.raises(ValueError):
        prepare.prepare(tmp_path / "refs", guide_pages=[source])
    assert not (tmp_path / "refs").exists()
