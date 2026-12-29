"""Order-sensitive node LIST copies from a nested INCLUDE and a nonmonotonic union."""
import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

from examples.workflows import ordered_include_sets as flow
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.test_transform_roundtrip import plate_model

pytest.importorskip("ansys.dyna.core")

ORDER = [121, 37, 11, 89]


def model(root, long=False):
    root.mkdir()
    (root / "nodes.k").write_bytes(b"*NODE\n11,0,0,0\n37,1,0,0\n89,2,0,0\n121,3,0,0\n")
    (root / "lists.k").write_bytes(
        b"*SET_NODE_LIST\n101\n121,37\n*SET_NODE_LIST\n202\n11,37,89\n*SET_NODE_ADD\n303\n101,202\n"
    )
    (root / "assembly.k").write_bytes(b"*INCLUDE\nnodes.k\n*INCLUDE\nlists.k\n")
    main = root / "main.k"
    main.write_bytes((b"*KEYWORD_LONG\n" if long else b"*KEYWORD\n") + b"*INCLUDE\nassembly.k\n*END\n")
    return main


def contents(path):
    return {p.name: p.read_bytes() for p in path.parent.iterdir() if p.is_file()}


def run(source, output, **options):
    return asyncio.run(flow.run(model=source, output=output, sid=404, set_ids=[303, 101], **options))


def check(path, before, width):
    actual = contents(path)
    assert actual.keys() == before.keys()
    assert [n for n in actual if actual[n] != before[n]] == ["main.k"]
    assert actual["lists.k"].endswith(b"*SET_NODE_ADD\n303\n101,202\n")
    text = "*SET_NODE_LIST\n" + f"{404:{width}}\n" + "".join(f"{n:{width}}" for n in ORDER) + "\n"
    assert actual["main.k"] == before["main.k"].replace(b"*END", text.encode() + b"*END")


@pytest.mark.parametrize(("profile", "long"), [("full", False), ("compact", True)])
def test_stdio_preserves_order_and_all_children(tmp_path, monkeypatch, profile, long):
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    source = model(tmp_path / "source", long)
    out = tmp_path / "result"
    before = contents(source)
    result = run(source, out, profile=profile)
    assert result == json.loads((out / "summary.json").read_bytes())
    assert result["members"] == ORDER and result["updates_with_operands"] is False
    assert not result["native_reopen"] and contents(source) == before
    check(out / result["main"], before, 20 if long else 10)
    with pytest.raises(ValueError, match="fresh output"):
        run(source, out, profile=profile)


@pytest.mark.parametrize(("sid", "operands"), [
    (303, [101]), (404, [101, 101]), (404, [False]), (404, []), (404, [404]), (404, [909]),
])
def test_rejected_operand_or_target_writes_nothing(tmp_path, monkeypatch, sid, operands):
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    source = model(tmp_path / "source")
    before = contents(source)
    out = tmp_path / "result"
    with pytest.raises((ValueError, KeyError)):
        asyncio.run(flow.run(model=source, output=out, sid=sid, set_ids=operands))
    assert contents(source) == before and not out.exists()


def test_transformed_templates_never_supply_local_ids(tmp_path, monkeypatch):
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    source = plate_model(tmp_path / "source")
    before = contents(source)
    out = tmp_path / "result"
    with pytest.raises(ValueError, match="plain relative INCLUDE"):
        run(source, out)
    assert contents(source) == before and not out.exists()


@pytest.mark.parametrize("fault", [None, "order", "child", "normalized"])
def test_raw_reopen_and_rejection_of_mismatched_saved_sets(tmp_path, monkeypatch, fault):
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    source = model(tmp_path / "source")
    before = contents(source)
    output = tmp_path / "candidate"
    counter = []

    @asynccontextmanager
    async def connect(work, profile, executable):
        service = Service(Settings(work))

        def inspect(action, parameters, model, raw_keyword_tree):
            assert action == "inspect_model" and parameters == {}
            counter.append(raw_keyword_tree)
            return dict(status="succeeded", job_id=f"{len(counter):032x}", data=dict(
                counts={"nodes": 4, "elements": 0}, part_ids=[],
                input_open=dict(resolved_main=model, normalized=fault == "normalized")))

        monkeypatch.setattr(service, "_native", inspect)
        yield service

    async def local(service, profile, operation, **arguments):
        assert operation in {"create_entities", "save_model"}
        reply = getattr(service, operation)(**arguments)
        if operation == "save_model" and fault in {"order", "child"}:
            target = Path(reply["data"]["main"])
            if fault == "order":
                target.write_bytes(target.read_bytes().replace(b"       121        37", b"        37       121"))
            else:
                target.with_name("lists.k").write_bytes(b"*SET_NODE_LIST\n101\n37,121\n")
        return reply

    monkeypatch.setattr(flow, "connect", connect)
    monkeypatch.setattr(flow, "call", local)
    if fault:
        with pytest.raises(ValueError, match="verified artifacts|Reopen must read"):
            run(source, output, native_executable=source)
        assert not (output / "summary.json").exists()
    else:
        result = run(source, output, native_executable=source)
        assert result["native_reopen"] and len(result["native_jobs"]) == 2 and result["members"] == ORDER
        check(output / result["main"], before, 10)
    assert counter == [False, True] and contents(source) == before
