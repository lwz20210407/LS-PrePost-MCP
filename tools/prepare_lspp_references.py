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
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED = {"local-book", "fangzhen", "deployed_wings"}
GUIDE_SECTIONS = {
    "2.1", "2.2", "2.3", "2.5",
    "3.1", "3.2", "3.3", "3.8", "3.10", "3.11",
    "4.1", "4.2",
    "5.1", "5.2", "5.3", "5.4", "5.5",
    "6.1", "6.2", "6.3", "6.4", "6.5", "6.6",
    "7.1", "7.2", "7.3", "7.4", "7.5", "7.6", "7.7", "7.8", "7.9",
    "7.10", "7.11", "7.12", "7.13",
    "8.3", "8.4", "8.7", "8.14",
    "10.1", "10.2", "10.3", "10.4",
}


def _external(path):
    path = Path(path).expanduser()
    if str(path).replace("\\", "/").startswith("//"):
        raise ValueError("Choose a local path")
    resolved = path.resolve()
    for p in (path.absolute(), resolved):
        if p.is_relative_to(ROOT) or EXCLUDED.intersection(part.casefold() for part in p.parts):
            raise ValueError("Repository and restricted corpus paths are excluded")
    return resolved


_SOFT = re.compile(r"(?<![\w.*+:/\\-])[a-z]{2,}(?:[\u00ad\u200b][a-z]{2,})+(?![\w:/\\(-])")
_PROSE = re.compile(r"[A-Za-z][A-Za-z ,.'?!\u00ad\u200b-]*")
_WORDS = re.compile(r"(?<![\w-])[a-z]+(?:-[a-z]+)*(?![\w-])")


def _soft_words(text):
    """Remove discretionary breaks only inside ordinary lowercase words."""
    return _SOFT.sub(lambda m: m[0].replace("\u00ad", "").replace("\u200b", ""), text)


def _page_lines(lines, page, repairs):
    """Keep PDF pages and line counts. Never infer a word from ordinary spaces."""
    out = [line.rstrip() for line in lines]
    ordinary = [bool(_PROSE.fullmatch(s)) and "  " not in s and "\t" not in raw for s, raw in zip(out, lines)]
    words = {word for s, plain in zip(out, ordinary) if plain for word in _WORDS.findall(s)}
    for i, line in enumerate(out):
        if not ordinary[i]:
            continue
        cleaned = _soft_words(line)
        if cleaned != line:
            repairs.append(dict(page=page, line=i + 2, kind="soft_inline"))
            out[i] = cleaned
        if i + 1 >= len(out):
            continue
        left = re.search(r" ([a-z]{3,})([-\u00ad])$", cleaned)
        tail = out[i + 1]
        right = re.match(r"([a-z]{2,})(?=[.,]? [A-Za-z])", tail)
        if not left or not right or not ordinary[i + 1] or len(cleaned) + len(right[1]) > 3200:
            continue
        a, b = left[1], right[1]
        # A printed dash may be part of a compound. Require independent,
        # unambiguous evidence on this very page before removing it.
        if left[2] == "-" and (a + b not in words or a + "-" + b in words or (a in words and b in words)):
            continue
        out[i] = cleaned[:-1] + b
        out[i + 1] = tail[len(b):].lstrip()
        repairs.append(dict(page=page, line=i + 2, kind="attested_wrap" if left[2] == "-" else "soft_wrap"))
    return out


def _scripting(data, repairs=None):
    if repairs is None:
        repairs = []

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
        lines.extend(_page_lines(text, number, repairs))
    return (
        dict(id="lstc-scripting-r11", category="api", version="Rev.11 (2024-05-14)",
             license="LSTC vendor reference; private local use only"),
        lines,
    )


def _flat(element):
    text = " ".join(element.itertext()).replace("\u200b", "").replace("\u00ad", "")
    return " ".join(text.split())


def _guide_text(element, repairs, prose):
    """Keep inline text contiguous. Do not repair tokens inside literal code."""
    parts, pending = [], []

    def flush():
        text = "".join(pending)
        parts.append(_soft_words(text) if prose else text)
        pending.clear()

    def visit(node):
        if node.tag in {"pre", "code", "kbd", "samp", "var", "tt", "math"}:
            flush()
            parts.extend((" ", " ".join(node.itertext()), " "))
            return
        pending.append(node.text or "")
        for child in node:
            block = child.tag in {"br", "div", "li", "p", "tr", "th", "td", "sub", "sup"}
            if block:
                pending.append(" ")
            visit(child)
            if block:
                pending.append(" ")
            pending.append(child.tail or "")

    visit(element)
    flush()
    result = " ".join("".join(parts).split())
    if result != " ".join(" ".join(element.itertext()).split()):
        repairs.append(dict(line=element.sourceline, kind="html_boundaries"))
    return result


def _blocks(element, repairs, prose):
    tag = element.tag
    if tag in ("h2", "h3", "h4", "h5", "h6"):
        yield int(tag[1]), _flat(element)
    elif tag == "tr":
        yield 0, " | ".join(_guide_text(cell, repairs, prose) for cell in element.xpath("./th | ./td"))
    elif tag in ("pre", "p", "dt", "li", "caption"):
        yield 0, _guide_text(element, repairs, prose)
    else:
        for child in element:
            yield from _blocks(child, repairs, prose)


def _guide_lines(section, repairs, prose):
    """Preserve numbered parent topics for headings that would lose their context when chunked."""
    trail = {}
    seen = set()
    for level, text in _blocks(section, repairs, prose):
        if not level:
            for part in textwrap.wrap(text, width=3000, break_long_words=False, break_on_hyphens=False):
                # Literal command text must not become a heading in knowledge_index.chunks.
                yield "\\" + part if re.match(r"^#{1,4}\s", part) else part
            continue
        match = re.match(r"^(\d+(?:\.\d+)+)\.\s+\S", text)
        if level == 2 and (seen or not match):
            raise ValueError("Expected a single numbered guide chapter")
        if match:
            number = match[1]
            depth = number.count(".") + 1
            # The guide uses h6 for both sixth and seventh levels.
            if number in seen or depth > 7 or level != min(depth, 6):
                raise ValueError("Repeated or misplaced guide heading")
            trail = {key: value for key, value in trail.items() if key < depth}
            parent = trail.get(depth - 1)
            if depth > 2 and (not parent or parent[0] != number.rsplit(".", 1)[0]):
                raise ValueError("Guide subsection outside the active parent")
            seen.add(number)
            trail[depth] = (number, text)
            # The chapter is already part of the source ID. Keep the numbered subtopics in the title.
            if depth > 3:
                text = " > ".join(title for key, (_, title) in trail.items() if key >= 3)
        yield "#" * min(4, level) + " " + text


def _guide(data, repairs=None):
    if repairs is None:
        repairs = []

    from lxml import html

    parser = html.HTMLParser(no_network=True, remove_comments=True)
    doc = html.fromstring(data.decode("utf-8-sig"), parser=parser)
    excluded = "//script | //style | //noscript | //iframe | //object"
    hidden = doc.xpath(excluded)
    # Presentation spacing must never manufacture a valid release, title or section label.
    metadata = deepcopy(doc) if hidden else doc
    for item in metadata.xpath(excluded):
        item.drop_tree()
    for item in hidden:
        if item.xpath("ancestor::p | ancestor::td | ancestor::th | ancestor::li | ancestor::pre"):
            item.tail = " " + (item.tail or "")
            repairs.append(dict(line=item.sourceline, kind="html_hidden_boundary"))
        item.drop_tree()
    sections = doc.xpath(
        '//div[@id="doc_page"]//div[@class="section" and not(ancestor::div[@class="section"])]'
    )
    if len(sections) != 1 or "Release 2027 R1" not in _flat(metadata):
        raise ValueError("Expected a single v271 guide section")
    if not any("LS-PrePost User's Guide" in _flat(a) for a in metadata.xpath('//a[@class="book_link"]')):
        raise ValueError("Unexpected guide title")
    headings = sections[0].xpath(".//h2")
    prose = bool(headings) and not _flat(headings[0]).startswith("10.4. ")
    lines = list(_guide_lines(sections[0], repairs, prose))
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
        repairs = []
        record, lines = convert(data, repairs)
        key = record["id"]
        if key in documents:
            raise ValueError(f"Duplicate reference {key}")
        content = ("\n".join(lines).strip() + "\n").encode("utf8")
        documents[key] = content
        manifest.append({**record, "path": str(dest / (key + ".md"))})
        identities.append(dict(id=key, source_sha256=hashlib.sha256(data).hexdigest(),
                               extracted_sha256=hashlib.sha256(content).hexdigest()))
        if repairs:
            identities[-1]["text_repair_v1"] = repairs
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
    sections = sorted(GUIDE_SECTIONS, key=lambda s: tuple(map(int, s.split("."))))
    parser.add_argument("--guide-page", type=Path, action="append", default=[],
                        help="Local v271 HTML. Repeat for sections " + ", ".join(sections))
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
