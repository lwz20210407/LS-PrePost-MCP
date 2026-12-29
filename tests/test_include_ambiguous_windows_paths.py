"""Ambiguous Windows paths must not fall back to the drive or current directory."""
from pathlib import Path

import pytest

from ls_prepost_mcp.domain.model import KeywordDeck, includes, preflight_includes


@pytest.mark.parametrize("name", [r"\lib\child.k", r"D:child.k", "C:lib/file.k", "d:"])
@pytest.mark.parametrize("card", ["*INCLUDE", "*INCLUDE_PATH", "*INCLUDE_PATH_RELATIVE", "*INCLUDE_BINARY"])
def test_ambiguous_names_stop_before_any_probe_and_prevent_relocation(tmp_path, monkeypatch, name, card):
    path = tmp_path / "main.k"
    path.write_text(f"*KEYWORD\n{card}\n{name}\n*END\n", encoding="ascii")
    before = path.read_bytes()
    real = includes.access.require

    def confined(p):
        if Path(p) != path and Path(p) != tmp_path:
            pytest.fail(f"Ambiguous include triggered a filesystem probe at {p}")
        return real(p)

    monkeypatch.setattr(includes.access, "require", confined)
    report = preflight_includes(path)
    assert not report["ok"] and report["counts"]["errors"] == 1
    problem, = report["problems"]
    assert problem["kind"] == "unreadable" and "drive" in problem["reason"]
    assert report["references"][0]["path"] is None
    with pytest.raises(ValueError, match="drive"):
        KeywordDeck.load(path)
    recorded = KeywordDeck.load(path, record_unreadable=True)
    assert len(recorded.files) == 1 and not recorded.search_dirs
    with pytest.raises(ValueError, match="drive"):
        recorded.save_as(tmp_path / "saved")
    assert not (tmp_path / "saved").exists() and path.read_bytes() == before


@pytest.mark.parametrize("name", [r"\lib", "C:lib", r"c:..\lib"])
def test_direct_resolution_rejects_ambiguous_names_and_explicit_search_roots(tmp_path, name):
    with pytest.raises(ValueError, match="drive"):
        includes.resolve(name, tmp_path, tmp_path, [])
    with pytest.raises(ValueError, match="drive"):
        includes.resolve("file.k", tmp_path, tmp_path, [Path(name)])


def test_relative_and_fully_qualified_includes_still_resolve(tmp_path):
    child = tmp_path / "nodes.k"
    child.write_text("*NODE\n1,0,0,0\n", encoding="ascii")
    for spelling, rule in ((child.name, "including_dir"), (str(child), "absolute")):
        result = includes.resolve(spelling, tmp_path, tmp_path, [])
        assert result.path == child and result.rule == rule
