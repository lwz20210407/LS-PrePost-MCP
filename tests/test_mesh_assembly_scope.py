"""P08 must never reinterpret an assembly selection as edits of an included template."""

from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.operations import MESH_OPS, edit_deck
from ls_prepost_mcp.service import Service
from tests.test_transform_roundtrip import plate_model

pytest.importorskip("ansys.dyna.core")


def row(node):
    return dict(entity_type="node", predicate=dict(kind="ids", ids=[node]))


def move(**options):
    return dict(op="transform_nodes", translate=[0, 0, .25], **options)


def contents(directory):
    return {p.relative_to(directory): p.read_bytes() for p in directory.rglob("*") if p.is_file()}


@pytest.mark.parametrize("keyword,repeat", [
    ("*INCLUDE_TRANSFORM", False), ("*INCLUDE_TRANSFORM", True), ("*INCLUDE_AUTO_OFFSET", False),
])
def test_both_edit_routes_refuse_template_ids_and_positions(tmp_path, keyword, repeat):
    main = plate_model(tmp_path / "assembly", repeat=repeat)
    main.write_bytes(main.read_bytes().replace(b"*INCLUDE_TRANSFORM", keyword.encode()))
    original = contents(main.parent)
    service = Service(Settings(tmp_path))
    corner = dict(entity_type="node", predicate=dict(kind="box", minimum=[-.1] * 3, maximum=[.1] * 3))
    for edit in (move(ids=[1]), move(selector=row(1)), move(selector=row(101)), move(selector=corner),
                 move(select=dict(box=[-.1] * 3 + [.1] * 3))):
        for route in (service.mesh_ops, service.edit_keywords):
            result = route(str(main), [edit])
            assert result["status"] == "failed"
            message = result["error"]["message"]
            assert "transform_nodes" in message and keyword in message and "main.k:" in message
            assert not result["artifacts"] and "main" not in result["data"]
            assert not (service.jobs.root / result["job_id"] / "deck").exists()
            assert contents(main.parent) == original


def test_all_mesh_operations_check_nested_instances_before_dispatch(tmp_path):
    model = plate_model(tmp_path / "nested", repeat=True)
    outer = model.with_name("assembly.k")
    outer.write_bytes(b"*KEYWORD\n*INCLUDE\nmain.k\n*END\n")
    original = contents(model.parent)
    target = tmp_path / "output"
    target.mkdir()
    (target / "plate.k").write_bytes(b"previous output\n")
    prior = contents(target)
    for name in sorted(MESH_OPS):
        # Even operations with no explicit selection (e.g. coordinate cleanup) need assembly space.
        result = edit_deck(str(outer), [dict(op=name)], output_dir=str(target))
        assert result["status"] == "failed" and not result["written"]
        assert f"{name} cannot apply *INCLUDE_TRANSFORM" in result["error"]
        assert contents(model.parent) == original and contents(target) == prior


@pytest.mark.parametrize("in_place", [False, True])
def test_instance_error_rolls_back_earlier_batch_changes(tmp_path, in_place):
    main = plate_model(tmp_path / "model", repeat=True)
    original = contents(main.parent)
    changes = [dict(op="insert", text="*SET_NODE_LIST\n99\n1\n"), move(selector=row(1))]
    destination = tmp_path / "candidate"
    options = dict(in_place=True) if in_place else dict(output_dir=str(destination))
    result = edit_deck(str(main), changes, allow_new_dangling=True, **options)
    assert result["status"] == "failed" and not result["written"]
    assert result["failed_edit"] == result["applied_before_failure"] == 1
    assert "*INCLUDE_TRANSFORM" in result["error"]
    assert contents(main.parent) == original and not destination.exists()


def test_plain_nested_include_changes_only_the_one_selected_row_in_a_copy(tmp_path):
    main = plate_model(tmp_path / "plain", repeat=False)
    main.write_bytes(b"*KEYWORD\n*INCLUDE\nassembly.k\n*END\n")
    main.with_name("assembly.k").write_bytes(b"*INCLUDE\nplate.k\n")
    original = contents(main.parent)
    service = Service(Settings(tmp_path))
    for route in (service.mesh_ops, service.edit_keywords):
        result = route(str(main), [move(selector=row(1))])
        assert result["status"] == "succeeded", result.get("error")
        saved = Path(result["data"]["main"])
        assert saved.parent != main.parent and contents(main.parent) == original
        copied = contents(saved.parent)
        assert copied.keys() == original.keys()
        assert [name for name in original if copied[name] != original[name]] == [Path("plate.k")]
        deck = KeywordDeck.load(saved)
        block, = deck.blocks("*NODE")
        assert {n: [deck.get(block, a, row=n).value for a in "xyz"] for n in deck.layout(block).rows} == {
            1: [0, 0, .25], 2: [1, 0, 0], 3: [1, 1, 0], 4: [0, 1, 0],
        }
