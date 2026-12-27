"""Host-only P01 model inventory. The shared face has four nodes in common with the solid."""

import asyncio
import copy
import json
from contextlib import asynccontextmanager

import pytest

from examples.workflows import model_inventory as mi
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.model.operations import inspect_deck

HEAD = """*KEYWORD
*PART
cap
21,33,45
*PART
base
55,72,45
*MAT_ELASTIC
45,1,100,.3
*SECTION_SHELL
33,16
1,1,1,1
*SECTION_SOLID
72,1
*INCLUDE
mesh.k
*END
"""

MESH = """*KEYWORD
*NODE
1,0,0,0
2,2,0,0
3,2,3,0
4,0,3,0
5,0,0,4
6,2,0,4
7,2,3,4
8,0,3,4
*ELEMENT_SHELL
101,21,5,6,7,8
*ELEMENT_SOLID
203,55,1,2,3,4,5,6,7,8
*SET_NODE_LIST
42
5,6,7,8
*SET_SHELL_LIST
42
101
*END
"""


@pytest.fixture()
def deck(tmp_path, monkeypatch):
    pytest.importorskip("ansys.dyna.core")
    root = tmp_path / "input"
    root.mkdir()
    monkeypatch.setenv("LSPP_ALLOWED_ROOTS", str(root))
    main = root / "assembly.k"
    (root / "nested").mkdir()
    main.write_text("*KEYWORD\n*INCLUDE\nnested/body.k\n*END\n", encoding="ascii")
    (root / "nested/body.k").write_text(HEAD, encoding="ascii")
    (root / "nested/mesh.k").write_text(MESH, encoding="ascii")
    return main


def test_real_stdio_with_shared_nodes_and_two_include_levels(deck, tmp_path):
    output = tmp_path / "out"
    files = mi.snapshot(deck)
    result = asyncio.run(mi.inventory(deck, output, "compact"))
    assert result == json.loads((output / "inventory.json").read_bytes())
    assert result["inputs"] == files == mi.snapshot(deck)
    assert [(i["file"], i["level"]) for i in files] == [
        ("assembly.k", 0),
        ("nested/body.k", 1),
        ("nested/mesh.k", 2),
    ]
    assert files[2]["via"] == dict(file="nested/body.k", line=15)
    assert result["model_info"]["payload_bytes"] > 0 and result["query_entities"]["seconds"] > 0
    gl = result["global_inventory"]
    assert gl["mesh_checked"] is False and gl["elements"] == {"*ELEMENT_SHELL": 1, "*ELEMENT_SOLID": 1}
    assert [(s["sid"], s["members"]) for s in gl["sets"]] == [(42, 4), (42, 1)]
    sel = result["selection"]
    assert sel["all_parts_selected"] and sel["element_counts"] == {"shell": 1, "solid": 1}
    assert [(x["entity_id"], x["material_id"], x["section_id"], x["node_count"]) for x in sel["parts"]] == [
        (21, 45, 33, 4),
        (55, 45, 72, 8),
    ]
    assert [x["bounds"] for x in sel["parts"]] == [[[0, 0, 4], [2, 3, 4]], [[0, 0, 0], [2, 3, 4]]]
    job = output / "work/jobs" / result["receipt"]["job_id"] / "job.json"
    original = json.loads(job.read_bytes())
    selector = mi.select({p["pid"]: p for p in gl["parts"]}, {})
    for field in ("inputs", "parameters", "result"):
        tampered = {**original, field: None}
        if field == "inputs":
            tampered[field] = original[field][:-1]
        job.write_text(json.dumps(tampered), encoding="ascii")
        with pytest.raises(ValueError, match="receipt"):
            mi.receipt(output / "work", JobResult.model_validate(original["result"]), deck, files, selector)


def test_scope_does_not_silently_expand(deck):
    rows = mi.declarations(inspect_deck(str(deck)), deck, mi.snapshot(deck))
    filt = mi.select(rows["parts"], dict(mid=45, secid=72))
    assert filt.predicate.ids == (55,)
    assert mi.select(rows["parts"], dict(pid=21)).predicate.ids == (21,)
    for criteria in [dict(mid=333), dict(pid=True), dict(id=21), dict(secid=0), dict(pid=55, secid=33)]:
        with pytest.raises(ValueError):
            mi.select(rows["parts"], criteria)
    with pytest.raises(ValueError, match="1000"):
        mi.select({i + 1: {} for i in range(1001)}, {})


def test_incomplete_summary_or_wiring_never_certified(deck):
    files = mi.snapshot(deck)
    summary = inspect_deck(str(deck))
    for change in [
        lambda d: d["references"].update(unchecked_blocks={"*PART_CONTACT": 1}),
        lambda d: d["parts"][0].update(mid=500),
        lambda d: d["include_tree"]["includes"][0].update(line=22),
        lambda d: d["sets"].pop(),
        lambda d: d["references"].update(dangling=[{}]),
        lambda d: d["sets"][0].update(sid=True),
        lambda d: d["summary"]["warnings"].append("Incomplete"),
        lambda d: d["elements"].update({"*ELEMENT_BEAM": 1}),
    ]:
        changed = copy.deepcopy(summary)
        change(changed)
        with pytest.raises(ValueError):
            mi.declarations(changed, deck, files)


def test_selected_counts_do_not_replace_global_counts():
    rows = {"parts": {21: dict(pid=21, mid=45, secid=33), 55: dict(pid=55, mid=45, secid=72)}}
    one = dict(
        entity_type="part",
        entity_id=21,
        material_id=45,
        section_id=33,
        node_count=4,
        element_counts={"shell": 1, "solid": 0},
        bounds=[[0, 0, 4], [2, 3, 4]],
    )
    data = dict(
        entity_type="part",
        entities=[one],
        source_kind="keyword",
        configuration="reference",
        coordinate_units="model length",
        count=1,
        state=None,
    )
    totals = {"*ELEMENT_SOLID": 1, "*ELEMENT_SHELL": 1}
    assert mi.reconcile(data, rows, (21,), totals)["all_parts_selected"] is False
    with pytest.raises(ValueError, match="global counts"):
        mi.reconcile(data, dict(parts={21: rows["parts"][21]}), (21,), totals)
    for bad in (
        dict(material_id=3),
        dict(section_id=True),
        dict(node_count=0),
        dict(entity_id=22),
        dict(bounds=[[0, 0, 4], [2, 3, float("inf")]]),
        dict(element_counts={"shell": 2, "solid": 0}),
    ):
        with pytest.raises(ValueError):
            mi.reconcile(dict(data, entities=[{**one, **bad}]), rows, (21,), totals)


def test_unreadable_tree_and_existing_output(deck, tmp_path):
    dest = tmp_path / "out"
    dest.mkdir()
    with pytest.raises(FileExistsError):
        asyncio.run(mi.inventory(deck, dest))
    deck.write_text("*KEYWORD\n*INCLUDE\nmissing.k\n*END\n")
    with pytest.raises(ValueError):
        asyncio.run(mi.inventory(deck, tmp_path / "absent"))
    assert not (tmp_path / "absent").exists()


CONTACT = """*PART_CONTACT
pin
37,81,46
0,0
*MAT_ELASTIC
46,1,200,.3
*SECTION_BEAM
81,9,1,2,1
10,10
*SET_PART_LIST
402
37,55
*SET_PART_LIST_TITLE
Pins
409
37
*ELEMENT_BEAM
301,37,1,2,3
"""


@pytest.fixture()
def pin(deck):
    body = deck.parent / "nested/body.k"
    body.write_text(HEAD.replace("*INCLUDE", CONTACT + "*INCLUDE"), encoding="ascii")
    return deck


def test_contact_source_links_in_real_stdio(pin, tmp_path):
    before = mi.snapshot(pin)
    output = tmp_path / "links"
    report = asyncio.run(mi.inventory(pin, output, "full", links_only=True, pid=37, mid=46, secid=81))
    assert report == json.loads((output / "inventory.json").read_bytes())
    assert report["inputs"] == before == mi.snapshot(pin)
    assert report["query_entities"] is report["receipt"] is None
    assert report["model_info"]["data_sha256"] == mi.checksum(inspect_deck(str(pin)))
    gl = report["global_inventory"]
    assert gl["mesh_checked"] is False
    assert gl["elements"] == {"*ELEMENT_BEAM": 1, "*ELEMENT_SOLID": 1, "*ELEMENT_SHELL": 1}
    assert [(p["pid"], p["source"]) for p in gl["parts"]] == [
        (21, "model_info"),
        (55, "model_info"),
        (37, "model_info"),
    ]
    assert gl["parts"][2]["keyword"] == "*PART_CONTACT"
    assert gl["parts"][2]["file"] == "nested/body.k"
    assert gl["parts"][2]["heading"] == "pin"
    s = report["selection"]
    assert s["keyword_manager_verified"] is s["geometry_verified"] is s["all_parts_selected"] is False
    assert s["element_counts"] == {"shell": 0, "solid": 0, "beam": 1}
    assert s["parts"] == [
        dict(
            entity_id=37,
            entity_type="part",
            material_id=46,
            section_id=81,
            part_set_ids=[402, 409],
            element_counts=s["element_counts"],
            source="model_info",
        )
    ]


def test_link_scope_never_fills_a_geometry_query_or_forged_summary(pin):
    files, info = mi.snapshot(pin), inspect_deck(str(pin))
    with pytest.raises(ValueError, match="element family"):
        mi.declarations(info, pin, files)
    with pytest.raises(ValueError, match="Select between"):
        mi.source_links(info, pin, files, dict(pid=37, mid=45))
    with pytest.raises(ValueError, match="differs from source"):
        mi.source_links(dict(info, parts=info["parts"][:-1]), pin, files, {})
    with pytest.raises(ValueError, match="snapshot differs"):
        mi.source_links(info, pin, files[:-1], {})
    _, selected = mi.source_links(info, pin, files, {})
    assert selected["all_parts_selected"]
    assert selected["element_counts"] == {"shell": 1, "solid": 1, "beam": 1}
    assert [x["part_set_ids"] for x in selected["parts"]] == [[], [402, 409], [402]]


@pytest.mark.parametrize(
    "old,new",
    [
        ("37,81,46", "37,81,999"),  # unknown material
        ("37,81,46", "37,99,46"),  # unknown section
        ("37,81,46", "37,33,46"),  # beam points to a shell section
        ("37,81,46", "21,81,46"),  # ambiguous PID
        ("301,37,1", "301,39,1"),  # unknown owner
        ("301,37,1", "301,37,11"),  # missing node
        ("37,55", "37,999"),  # dangling set member
        ("37,55", "37,55,0,0,0,0,0,0,21"),  # unreported ninth member
        ("37,55", "37,37"),  # duplicate member
        ("301,37,1", "301,37.5,1"),  # fractional owner
        ("37,81,46", "37,81,"),  # missing material
    ],
)
def test_incomplete_links_refused_even_on_unselected_part(pin, old, new):
    body = pin.parent / "nested/body.k"
    body.write_text(body.read_text().replace(old, new), encoding="ascii")
    info = inspect_deck(str(pin))
    with pytest.raises(ValueError):
        mi.source_links(info, pin, mi.snapshot(pin), dict(pid=55))


def test_empty_or_malformed_links_do_not_publish(pin, tmp_path, monkeypatch):
    async def inspect(session, profile, operation, **params):
        assert operation == "model_info"
        data = inspect_deck(params["model"])
        return JobResult(operation=operation, status="succeeded", backend="keyword-engine", data=data), {
            "seconds": 0
        }

    @asynccontextmanager
    async def local(*args):
        yield None

    monkeypatch.setattr(mi, "measured", inspect)
    monkeypatch.setattr(mi, "connect_inventory", local)
    dest = tmp_path / "bad"
    with pytest.raises(ValueError):
        asyncio.run(mi.inventory(pin, dest, links_only=True, pid=37, mid=45))
    assert not (dest / "inventory.json").exists()
    with pytest.raises(ValueError, match="boolean"):
        asyncio.run(mi.inventory(pin, dest, links_only="yes"))


def test_contact_part_reference_geometry_in_real_stdio(pin, tmp_path):
    before = mi.snapshot(pin)
    output = tmp_path / "endpoint"
    report = asyncio.run(mi.inventory(pin, output, "compact", mid=46))
    assert report == json.loads((output / "inventory.json").read_bytes())
    assert report["inputs"] == before == mi.snapshot(pin)
    assert report["receipt"]["job_id"] and report["query_entities"]["seconds"] > 0
    selected = report["selection"]
    assert selected["beam_scope"] == mi.BEAM_SCOPE and not selected["all_parts_selected"]
    assert selected["source_links"]["parts"][0]["part_set_ids"] == [402, 409]
    assert selected["element_counts"] == {"beam": 1, "solid": 0, "shell": 0}
    part, = selected["parts"]
    assert (part["entity_id"], part["material_id"], part["section_id"]) == (37, 46, 81)
    # N3 has Y=3. It orients the section and must not expand the endpoint bounds.
    assert part["node_count"] == 2 and part["bounds"] == [[0, 0, 0], [2, 0, 0]]
    row = json.loads(
        (output / "work/jobs" / report["receipt"]["job_id"] / "job.json").read_bytes()
    )["result"]["data"]
    assert row["entities"] == selected["parts"]
    row.pop("beam_scope")
    with pytest.raises(ValueError, match="beam endpoint scope"):
        mi.reconcile(row, {}, [37], report["global_inventory"]["elements"])


def test_upstream_contact_part_returned_once_and_checked_against_the_source(pin):
    deck = mi.KeywordDeck.load(pin)
    info = inspect_deck(str(pin))
    assert len(info["parts"]) == 3
    public = info["parts"].pop()
    assert (public["keyword"], public["heading"], public["pid"], public["mid"], public["secid"]) == (
        "*PART_CONTACT", "pin", 37, 46, 81,
    )
    # A historical inventory with only ordinary Parts still needs the source fallback.
    contact = mi.keyword_part_rows(deck, info)[-1]
    assert contact["pid"] == 37 and contact["source"] == "KeywordDeck.get"
    info["parts"].append(public)
    parts = mi.keyword_part_rows(deck, info)
    assert len(parts) == 3 and parts[-1]["source"] == "model_info"
    public["mid"] = 45
    with pytest.raises(ValueError, match="Inconsistent"):
        mi.keyword_part_rows(deck, info)


@pytest.mark.parametrize("bad", ["0", "-37", "37.5"])
def test_bad_contact_pid_never_overwrites_regular_parts(pin, bad):
    body = pin.parent / "nested/body.k"
    body.write_bytes(body.read_bytes().replace(b"37,81,46", f"{bad},81,46".encode("ascii")))
    before = mi.snapshot(pin)
    info = inspect_deck(str(pin))
    assert [part["pid"] for part in info["parts"]] == [21, 55]
    assert any("*PART_CONTACT" in text for text in info["summary"]["warnings"])
    assert mi.snapshot(pin) == before


@pytest.mark.parametrize(
    "old,new",
    [
        ("301,37,1,2,3", "301,37,1,2,3\n301,37,2,3,4"),
        ("301,37,1,2,3", "301,39,1,2,3"),
        ("301,37,1,2,3", "301,37,1,999,3"),
        ("301,37,1,2,3", "301,37.5,1,2,3"),
        ("37,81,46", "37,33,46"),
        ("37,81,46", "21,81,46"),
    ],
)
def test_query_entities_refuses_bad_beam_or_contact_data(pin, tmp_path, old, new):
    from ls_prepost_mcp.config import Settings
    from ls_prepost_mcp.service import Service

    body = pin.parent / "nested/body.k"
    body.write_text(body.read_text().replace(old, new), encoding="ascii")
    before = mi.snapshot(pin)
    service = Service(Settings(tmp_path / "work", allowed_roots=(pin.parent,)))
    selector = dict(entity_type="part", predicate=dict(kind="ids", ids=[55]))
    result = service.query_entities(str(pin), selector)
    assert result["status"] == "failed" and result["error"] and not result["artifacts"]
    assert before == mi.snapshot(pin)
