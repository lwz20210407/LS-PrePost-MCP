"""A failed multi-file save must leave previous inputs and unrelated outputs intact."""

from pathlib import Path

import pytest

from ls_prepost_mcp.domain.model import persist
from ls_prepost_mcp.domain.model.deck import KeywordDeck


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "original"
    root.mkdir()
    (root / "main.k").write_bytes(b"*KEYWORD\n*INCLUDE\nparts/bolt.k\n*END\n")
    (root / "parts").mkdir()
    (root / "parts/bolt.k").write_bytes(b"$ part\n*NODE\n1,0,0,0\n")
    inputs = {f: f.read_bytes() for f in root.rglob("*.k")}
    yield KeywordDeck.load(root / "main.k"), tmp_path / "saved"
    assert {f: f.read_bytes() for f in root.rglob("*.k")} == inputs


@pytest.mark.parametrize("existing", [False, True])
def test_failure_writing_an_include_allows_a_clean_retry(tree, existing, monkeypatch):
    deck, out = tree
    if existing:
        out.mkdir()
        (out / "unrelated").write_bytes(b"keep")
    original = persist.atomic_write

    def fail(path, *args, **kwargs):
        if path.name == "bolt.k":
            raise OSError("out of space")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(persist, "atomic_write", fail)
        with pytest.raises(OSError, match="out of space"):
            deck.save_as(out)
    if existing:
        assert list(out.iterdir()) == [out / "unrelated"]
        assert (out / "unrelated").read_bytes() == b"keep"
    else:
        assert not out.exists()
    assert deck.save_as(out)["reload_files"] == 2


def test_bad_reload_rolls_back_only_files_still_owned_by_this_save(tree, monkeypatch):
    deck, out = tree

    def bad_reload(*args, **kwargs):
        (out / "main.k").write_bytes(b"external edit")
        (out / "parts/other.k").write_bytes(b"external addition")
        raise ValueError("bad reload")

    monkeypatch.setattr(KeywordDeck, "load", bad_reload)
    with pytest.raises(ValueError, match="bad reload"):
        deck.save_as(out)
    assert (out / "main.k").read_bytes() == b"external edit"
    assert (out / "parts/other.k").read_bytes() == b"external addition"
    assert not (out / "parts/bolt.k").exists()


def test_nonoverwrite_cannot_replace_a_file_that_arrives_during_write(tree, monkeypatch):
    deck, out = tree
    original = persist.tempfile.NamedTemporaryFile

    def new_sibling(*args, **kwargs):
        handle = original(*args, **kwargs)
        if Path(handle.name).parent == out / "parts":
            (out / "parts/bolt.k").write_bytes(b"external file")
        return handle

    monkeypatch.setattr(persist.tempfile, "NamedTemporaryFile", new_sibling)
    with pytest.raises(FileExistsError):
        deck.save_as(out)
    assert (out / "parts/bolt.k").read_bytes() == b"external file"
    assert not (out / "main.k").exists()
    assert not list(out.rglob("*.tmp"))


def test_retry_rechecks_ownership_after_a_sharing_denial(tree, monkeypatch):
    deck, out = tree
    original = Path.unlink
    attempted = []

    def fail_reload(*args, **kwargs):
        raise ValueError("reload failed")

    def reject_first(path, *args, **kwargs):
        if path == out / "main.k" and not attempted:
            attempted.append(path)
            path.write_bytes(b"new owner")
            error = PermissionError("busy")
            error.winerror = 32
            raise error
        return original(path, *args, **kwargs)

    monkeypatch.setattr(KeywordDeck, "load", fail_reload)
    monkeypatch.setattr(Path, "unlink", reject_first)
    with pytest.raises(ValueError, match="reload failed"):
        deck.save_as(out)
    assert attempted == [out / "main.k"]
    assert (out / "main.k").read_bytes() == b"new owner"
    assert not (out / "parts").exists()


def test_rollback_keeps_a_distinct_replacement_with_identical_bytes(tree, monkeypatch):
    deck, out = tree
    target = out / "main.k"

    def replace_then_fail(*args, **kwargs):
        incoming = out / "incoming"
        incoming.write_bytes(target.read_bytes())
        incoming.replace(target)
        raise ValueError("reload failed")

    monkeypatch.setattr(KeywordDeck, "load", replace_then_fail)
    with pytest.raises(ValueError, match="reload failed"):
        deck.save_as(out)
    assert target.read_bytes() == deck.main.path.read_bytes()
    assert not (out / "parts").exists()
