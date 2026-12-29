"""P11 save-as must preserve every source, including indirect and cross-file aliases."""
import os
from pathlib import Path

import pytest

from ls_prepost_mcp.domain.model.deck import KeywordDeck


def model(folder):
    folder.mkdir()
    main = folder / "main.k"
    sub = folder / "sub"
    sub.mkdir()
    child = sub / "main.k"
    main.write_bytes(b"*KEYWORD\n*INCLUDE\nsub/main.k\n*END\n")
    child.write_bytes(b"$ included\n*NODE\n1,0,0,0\n")
    return main, child


def link_folder(link, target):
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


@pytest.mark.parametrize("variant", ["parent", "child", "nested", "hardlink", "cross"])
def test_save_as_avoids_indirect_input_aliases_before_creating_outputs(tmp_path, variant):
    source, child = model(tmp_path / "src")
    out = tmp_path / "out"
    if variant == "parent":
        link_folder(out, source.parent)
    elif variant == "child":
        out.mkdir()
        link_folder(out / "sub", child.parent)
    elif variant == "nested":
        link_folder(out, tmp_path)
        out = out / "src"
    elif variant == "hardlink":
        (out / "sub").mkdir(parents=True)
        (out / "sub/main.k").hardlink_to(source)
    else:
        out = child.parent
    before = {p: (p.read_bytes(), p.stat().st_ino) for p in (source, child)}
    deck = KeywordDeck.load(source)
    with pytest.raises(ValueError, match="input|link|junction"):
        deck.save_as(out, overwrite=True)
    assert before == {p: (p.read_bytes(), p.stat().st_ino) for p in (source, child)}
    if variant in ("child", "hardlink"):
        assert not (out / "main.k").exists()
    if variant == "cross":
        assert not (out / "sub").exists()


def test_regular_overwrite_retains_layout_and_input_bytes(tmp_path):
    source, child = model(tmp_path / "src")
    out = tmp_path / "copy"
    deck = KeywordDeck.load(source)
    deck.save_as(out)
    (out / "sub/main.k").write_bytes(b"$ stale")
    with pytest.raises(FileExistsError):
        deck.save_as(out)
    result = deck.save_as(out, overwrite=True)
    assert result["reload_files"] == 2 and Path(result["main"]).read_bytes() == source.read_bytes()
    assert child.read_bytes() == (out / "sub/main.k").read_bytes()
