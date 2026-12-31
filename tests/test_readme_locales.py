"""Check the language menu, shared examples and task catalogue in each README."""

import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CODES = ("en", "zh-CN", "de", "fr", "it", "es", "pt-BR", "ru", "nb", "ar", "ko", "ja")
FILES = {code: "README.md" if code == "en" else f"README.{code}.md" for code in CODES}


def read(code):
    return (ROOT / FILES[code]).read_text(encoding="utf-8")


def section(text, name):
    return text.split(f"<!-- {name}:begin -->")[1].split(f"<!-- {name}:end -->")[0].strip()


@pytest.mark.parametrize("code", CODES)
def test_localized_navigation_and_media(code):
    page = read(code)
    links = section(page, "languages").split(" · ")
    assert len(links) == len(CODES)
    for target, entry in zip(CODES, links, strict=True):
        if target == code:
            assert re.fullmatch(r"\*\*.+\*\*", entry)
        else:
            assert entry.endswith(f"]({FILES[target]})")
    for anchor in re.findall(r"\]\(#([^)]+)\)", page):
        assert f'<a id="{anchor}">' in page
    images = re.findall(r'<img src="([^"]+)"', page)
    assert images[0] == "docs/images/lspp-mcp.svg"
    assert all((ROOT / path).is_file() for path in images)
    header = page.split('<a id="gallery">')[0]
    assert header.count("badge/LS--PrePost-") == 1
    assert re.search(
        r'^\[!\[LS-PrePost Windows 4\.10–4\.14\]\(https://img\.shields\.io/badge/'
        r'LS--PrePost-Windows%204\.10%E2%80%934\.14-[0-9a-fA-F]{6} "[^"\n]+"\)\]\(#versions\)$',
        header,
        re.M,
    )
    assert "Batch%20PNG" not in header and "4.13.4" not in header


@pytest.mark.parametrize("code", CODES[2:])
def test_guide_examples_and_status(code):
    page = read(code)
    examples = re.findall(r"^```.*?^```$", page, flags=re.M | re.S)
    assert len(examples) == 8
    assert all(block in read("en") for block in examples)
    if code == "ar":
        assert '<div lang="ar" dir="rtl">' in page
        assert all(f'<div dir="ltr">\n\n{block}\n\n</div>' in page for block in examples)

    catalog = yaml.safe_load((ROOT / "tasks.yaml").read_text(encoding="utf-8"))
    locale = json.loads((ROOT / "tools/readme_locales.json").read_text(encoding="utf-8"))[code]
    rows = section(page, "tasks").splitlines()[2:]
    for task, row in zip(catalog["tasks"], rows, strict=True):
        group, title, state, release = row.strip("| ").split(" | ")
        assert group == locale["groups"][task["group"]]
        assert title == task["id"] + " " + locale["titles"][task["title"]]
        assert state == locale["states"][task["status"]]
        assert release == task["release"]
