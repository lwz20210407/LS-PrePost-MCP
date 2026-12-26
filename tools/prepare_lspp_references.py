"""Convert authorized local LS-PrePost references for build_knowledge_index.py.

No downloads or native execution. Keep input, output and index outside the
project. Only the observed Rev.11 PDF and v271 HTML layouts are supported.
"""

import argparse
import hashlib
import io
import json
import re
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED = {"local-book", "fangzhen", "deployed_wings"}
GUIDE_SECTIONS = {"2.1", "2.2", "3.1", "10.1", "10.2", "10.3", "10.4"}


def _external(path):
    path = Path(path).expanduser()
    if str(path).replace("\\", "/").startswith("//"):
        raise ValueError("Choose a local path")
    resolved = path.resolve()
    for p in (path.absolute(), resolved):
        if p.is_relative_to(ROOT) or EXCLUDED.intersection(part.casefold() for part in p.parts):
            raise ValueError("Repository and restricted corpus paths are excluded")
    return resolved


def _scripting(data):
    from pypdf import PdfReader

    if not data.startswith(b"%PDF-"):
        raise ValueError("Expected a scripting PDF")
    pdf = PdfReader(io.BytesIO(data))
    if pdf.is_encrypted or len(pdf.pages) != 193:
        raise ValueError("Expected the 193-page Rev.11 scripting reference")
    lines = []
    for number, page in enumerate(pdf.pages, 1):
        text = page.extract_text().strip().splitlines()
        if not text or text.pop(0).strip() != str(number) or not any(s.strip() for s in text):
            raise ValueError(f"Missing text or printed page number at PDF page {number}")
        if number == 1:
            cover = " ".join(" ".join(text).split())
            if "LS-PrePost Scripting" not in cover or "Rev.11 May 14, 2024" not in cover:
                raise ValueError("Unknown scripting reference revision")
        lines.append(f"## LS-PrePost Scripting – PDF p. {number}")
        lines.extend(row.rstrip() for row in text)
    return (
        dict(id="lstc-scripting-r11", category="api", version="Rev.11 (2024-05-14)",
             license="LSTC vendor reference; private local use only"),
        lines,
    )


def _flat(element):
    text = " ".join(element.itertext()).replace("\u200b", "").replace("\u00ad", "")
    return " ".join(text.split())


def _blocks(element):
    tag = element.tag
    if tag in ("h2", "h3", "h4", "h5"):
        yield "#" * min(4, int(tag[1])) + " " + _flat(element)
    elif tag == "tr":
        yield " | ".join(_flat(cell) for cell in element.xpath("./th | ./td"))
    elif tag in ("pre", "p", "dt", "li", "caption"):
        yield _flat(element)
    else:
        for child in element:
            yield from _blocks(child)


def _guide(data):
    from lxml import html

    parser = html.HTMLParser(no_network=True, remove_comments=True)
    doc = html.fromstring(data.decode("utf-8-sig"), parser=parser)
    for item in doc.xpath("//script | //style | //noscript | //iframe | //object"):
        item.drop_tree()
    sections = doc.xpath(
        '//div[@id="doc_page"]//div[@class="section" and not(ancestor::div[@class="section"])]'
    )
    if len(sections) != 1 or "Release 2027 R1" not in _flat(doc):
        raise ValueError("Expected a single v271 guide section")
    if not any("LS-PrePost User's Guide" in _flat(a) for a in doc.xpath('//a[@class="book_link"]')):
        raise ValueError("Unexpected guide title")
    lines = [part for line in _blocks(sections[0])
             for part in textwrap.wrap(line, width=3000, break_long_words=False, break_on_hyphens=False)]
    match = re.match(r"^## (\d+(?:\.\d+)+)\. ", lines[0]) if lines else None
    if not match or match[1] not in GUIDE_SECTIONS or not any(not line.startswith("#") for line in lines):
        raise ValueError("Unsupported or empty guide chapter")
    if any(len(line) > 3200 for line in lines):
        raise ValueError("A guide token is too long to index without splitting")
    chapter = match[1]
    return (
        dict(id="ansys-lspp-v271-" + chapter.replace(".", "-"),
             category="command" if chapter == "10.4" else "user_guide",
             version="2027 R1 (v271)", license="ANSYS, Inc. All rights reserved; private local use only"),
        lines,
    )


def prepare(output, scripting_pdf=None, guide_pages=()):
    """Validate all inputs before creating a new private export directory."""
    dest = _external(output)
    if dest.exists():
        raise FileExistsError("Choose a new output directory")
    inputs = [(path, _guide) for path in guide_pages]
    if scripting_pdf is not None:
        inputs.insert(0, (scripting_pdf, _scripting))
    if not inputs:
        raise ValueError("Supply --scripting-pdf or at least one --guide-page")
    documents = {}
    manifest = []
    identities = []
    for path, convert in inputs:
        source = _external(path)
        if not source.is_file():
            raise ValueError("Expected a local reference file")
        data = source.read_bytes()
        record, lines = convert(data)
        key = record["id"]
        if key in documents:
            raise ValueError(f"Duplicate reference {key}")
        content = ("\n".join(lines).strip() + "\n").encode("utf8")
        documents[key] = content
        manifest.append({**record, "path": str(dest / (key + ".md"))})
        identities.append(dict(id=key, source_sha256=hashlib.sha256(data).hexdigest(),
                               extracted_sha256=hashlib.sha256(content).hexdigest()))
    dest.mkdir(parents=True, mode=0o700)
    for key, content in documents.items():
        with (dest / (key + ".md")).open("xb") as stream:
            stream.write(content)
    # A partial write must not leave a consumable manifest.
    for name, rows in [("identities.private.json", identities), ("manifest.private.json", manifest)]:
        with (dest / name).open("x", encoding="utf8", newline="\n") as stream:
            json.dump(rows, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    return len(documents)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New external directory")
    parser.add_argument("--scripting-pdf", type=Path, help="Authorized local lsppscripting.pdf Rev.11")
    parser.add_argument("--guide-page", type=Path, action="append", default=[], help="Local v271 HTML; repeat")
    args = parser.parse_args()
    try:
        count = prepare(args.output, args.scripting_pdf, args.guide_page)
    except ImportError as exc:
        parser.error(f"Missing optional document reader {exc.name}. Install pypdf for PDF or lxml for HTML.")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(dict(private_sources=count, manifest="manifest.private.json")))


if __name__ == "__main__":
    main()
