"""I04 offline admission tests for both entry points, using only synthetic files."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tests import test_public_corpus_native as acceptance
from tools import diagnose_public_corpus as diagnostic
from tools.fetch_corpus import digest, io_root
from tools.public_corpus_preflight import input_classification


def catalog(root, *files):
    return {p.relative_to(root).as_posix(): dict(sha256=digest(p), size=p.stat().st_size) for p in files}


@pytest.fixture(params=("acceptance", "diagnostic"))
def check(request, tmp_path, monkeypatch):
    """Run real preflight and stop short of any native operation."""
    entry = acceptance if request.param == "acceptance" else diagnostic
    executable = Mock(return_value=str(tmp_path / "unused.exe"))

    def run(source, records, *, kind="keyword", features=()):
        case = dict(id="owned", kind=kind, features=features, corpus="sample", member=source.name)
        base = dict(id="sample", path=source.parent.relative_to(tmp_path).as_posix())
        if entry is diagnostic:
            cases = tmp_path / "tests/corpus/public_cases.json"
            cases.parent.mkdir(parents=True)
            cases.write_text(json.dumps({"cases": [case]}), encoding="utf8")
            monkeypatch.setattr(diagnostic, "ROOT", tmp_path)
            monkeypatch.setattr(diagnostic, "load_registry", lambda: {"regression_inputs": [base]})
            monkeypatch.setattr(diagnostic, "read_catalogs", lambda *_: (records, {}))
            return diagnostic.resolve_case(case["id"], io_root(tmp_path))[2]

        monkeypatch.setattr(acceptance, "Service", Mock())
        monkeypatch.setattr(acceptance, "profile", lambda _: {})
        config = SimpleNamespace(getoption=executable, _native_root=tmp_path, _native_rows={})
        node = SimpleNamespace(nodeid="owned", user_properties=[])
        registry = tmp_path, {"sample": base}, records, {}
        fixture = acceptance.public_case.__wrapped__(case, registry, config, SimpleNamespace(node=node))
        _, _, record = next(fixture)
        with pytest.raises(StopIteration):
            next(fixture)
        return record["input_tree"]

    run.entry = entry
    run.executable = executable
    return run


def model(root, layout):
    main = root / "public-keyword/case/deck/main.k"
    main.parent.mkdir(parents=True)
    part = main.with_name("part.k")
    extra = []
    reference = "part.k"
    if layout == "nested":
        assembly = main.with_name("assembly.k")
        assembly.write_bytes(b"*INCLUDE\n../part.k\n../part.k\n")
        extra.append(assembly)
        part = main.parent.parent / "part.k"
        reference = "assembly.k"
    keyword = "*INCLUDE_TRANSFORM" if layout == "transform" else "*INCLUDE"
    main.write_bytes(f"*KEYWORD\n$ rev 1\n{keyword}\n{reference}\n*END\n".encode())
    part.write_bytes(b"*NODE\n1,0,0,0\n")
    return main, part, catalog(root, main, part, *extra)


@pytest.mark.parametrize("layout", ["direct", "nested", "transform"])
@pytest.mark.parametrize("change", ["none", "changed_child", "missing_record", "changed_main", "wrong_size"])
def test_catalog_covers_every_reachable_file(check, tmp_path, layout, change):
    main, part, records = model(tmp_path, layout)
    if change == "none":
        tree = check(main, records)
        assert tree["ok"] and len(tree["files"]) == len(records)
        return
    target = main if change == "changed_main" else part
    key = target.relative_to(tmp_path).as_posix()
    if change == "missing_record":
        del records[key]
    elif change == "wrong_size":
        records[key]["size"] += 1
    else:
        target.write_bytes(target.read_bytes().replace(b"1", b"2", 1))
    with pytest.raises(ValueError) as exc:
        check(main, records)
    if change == "missing_record":
        assert "missing from external manifest" in str(exc.value)
    else:
        assert "differs from external manifest" in str(exc.value) or "SHA256/size mismatch" in str(exc.value)
    assert key in str(exc.value)
    check.executable.assert_not_called()


def test_actual_missing_include_remains_input_limited(check, tmp_path):
    main, part, records = model(tmp_path, "direct")
    part.unlink()
    assert input_classification(check(main, records)) == "input_not_found"


@pytest.mark.parametrize("restore", [False, True])
def test_both_parsed_bytes_and_current_bytes_must_match(check, tmp_path, monkeypatch, restore):
    main, part, records = model(tmp_path, "nested")
    original = part.read_bytes()
    changed = original.replace(b"1,0", b"2,0")
    if restore:
        part.write_bytes(changed)
    preflight = check.entry.input_tree

    def change_after_read(*args, **kwargs):
        result = preflight(*args, **kwargs)
        part.write_bytes(original if restore else changed)
        return result

    monkeypatch.setattr(check.entry, "input_tree", change_after_read)
    with pytest.raises(ValueError, match=r"case/part\.k"):
        check(main, records)
    check.executable.assert_not_called()


@pytest.mark.parametrize("kind, name, continuation, features", [
    ("d3plot", "d3plot", "d3plot01", []),
    ("binout", "binout0000", "binout0001", ["mpp"]),
])
@pytest.mark.parametrize("change", ["none", "changed", "missing_record"])
def test_result_family_is_checked(check, tmp_path, change, kind, name, continuation, features):
    first = tmp_path / "public-results/run" / name
    first.parent.mkdir(parents=True)
    first.write_bytes(b"geometry")
    second = first.with_name(continuation)
    second.write_bytes(b"states")
    records = catalog(tmp_path, first, second)
    if change == "none":
        assert len(check(first, records, kind=kind, features=features)["files"]) == 2
        return
    if change == "changed":
        second.write_bytes(b"edited")
    else:
        del records[second.relative_to(tmp_path).as_posix()]
    with pytest.raises(ValueError, match="public-results/run/" + continuation):
        check(first, records, kind=kind, features=features)
    check.executable.assert_not_called()
