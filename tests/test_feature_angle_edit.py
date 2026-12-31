"""Transfer a deformed shell selection to keyword copies and an A05 reference pick."""

import asyncio
from copy import deepcopy
from types import SimpleNamespace

import pytest

from examples.workflows import feature_angle_edit as flow
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.test_feature_angle import MODEL

SELECTED = dict(shell_ids=[101, 202], node_ids=[1, 2, 3, 4, 5, 6])
GENERATED = "*SET_SHELL_LIST_GENERATE_TITLE\nOther shells\n4700000\n       303       304\n"


def options(**args):
    return dict(frame=SELECTED, node_sid=99, shell_sid=98, translate=[.25, 0, 0], tolerance=0, pick_shell=202) | args


@pytest.mark.parametrize("change", [
    dict(node_sid=0), dict(shell_sid=True), dict(shell_sid=2_000_000_001), dict(node_sid=1.1),
    dict(translate=[0, 0, 0]), dict(translate=[1, 2]), dict(translate=[1, 0, True]),
    dict(translate=[0, float("inf"), 1]), dict(tolerance=.25), dict(tolerance=-1),
    dict(tolerance=float("nan")), dict(pick_shell=303), dict(pick_shell=True),
    dict(frame=dict(shell_ids=[], node_ids=[])),
])
def test_invalid_edit_rejected_before_a_job(change):
    with pytest.raises(ValueError):
        flow.request(**options(**change))


@pytest.mark.parametrize("generated", [False, True])
def test_transfer_uses_real_selectors_and_edits_copies_even_with_unrelated_generated_set(
        tmp_path, monkeypatch, generated):
    pytest.importorskip("ansys.dyna.core")
    model = tmp_path / "original.k"
    model.write_text(MODEL.replace("*END", (GENERATED if generated else "") + "*END"), encoding="ascii")
    original = model.read_bytes()
    deck = flow.load_deck(model)
    service = Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,)))

    async def call(session, profile, action, **args):
        assert action in {"create_entities", "mesh_ops"}
        return getattr(service, action)(**args)

    monkeypatch.setattr(flow, "call", call)
    sets, move = flow.request(**options())
    assert [s["selector"]["predicate"] for s in sets] == [
        dict(kind="ids", ids=SELECTED[key]) for key in ("node_ids", "shell_ids")]
    assert move["selector"]["predicate"] == dict(kind="sets", set_type="node", ids=[99])
    assert move["selector"]["configuration"] == "reference" and move["selector"]["state"] is None
    first, a = asyncio.run(flow.edit(None, "full", tmp_path / "work", "create_entities", deck, sets))
    second, b = asyncio.run(flow.edit(None, "full", tmp_path / "work", "mesh_ops", first, [move]))
    assert a["job_id"] != b["job_id"] and a["files"] != b["files"]
    assert flow.unchanged_text(first, flow.check_sets(first, sets)) == flow.unchanged_text(deck)
    assert flow.check_move(first, second, SELECTED["node_ids"], [.25, 0, 0], 0) == 0
    assert [second.members(block) for block in flow.check_sets(second, sets)] == [[1, 2, 3, 4, 5, 6], [101, 202]]
    assert flow.files(flow.load_deck(first.main.path)) == a["files"] and model.read_bytes() == original
    wrong = deepcopy(sets)
    wrong[1]["selector"]["predicate"]["ids"].reverse()
    with pytest.raises(ValueError, match="members changed"):
        flow.check_sets(second, wrong)
    if generated:
        twin = tmp_path / "collision.k"
        twin.write_text(second.main.original_text().replace("4700000", "98"), encoding="ascii")
        with pytest.raises(ValueError, match="ambiguous"):
            flow.check_sets(flow.load_deck(twin), sets)


@pytest.mark.parametrize("fault", ["not_moved", "unselected", "precision", "connectivity", "other_column"])
def test_check_every_coordinate_and_untouched_cards(tmp_path, fault):
    pytest.importorskip("ansys.dyna.core")
    before = tmp_path / "origin.k"
    after = tmp_path / "copy.k"
    before.write_text(MODEL, encoding="ascii")
    moved = MODEL.replace("1,0,0,0\n", "1,0.25,0,0\n", 1)
    changes = {
        "not_moved": ("1,0.25,0,0", "1,0,0,0"),
        "unselected": ("2,1,0,0", "2,1.25,0,0"),
        "precision": ("1,0.25,0,0", "1,0.2500001,0,0"),
        "connectivity": ("101,10,1,2,5,4", "101,10,1,2,4,5"),
        "other_column": ("1,0.25,0,0", "1,0.25,0,0,1,0"),
    }
    after.write_text(moved.replace(*changes[fault]), encoding="ascii")
    with pytest.raises(ValueError):
        flow.check_move(flow.load_deck(before), flow.load_deck(after), [1], [.25, 0, 0], 1e-12)


@pytest.mark.parametrize("fault", [None, "family", "id", "commands", "unbound"])
def test_a05_requires_original_result_family_single_id_and_exact_prepared_source(tmp_path, monkeypatch, fault):
    pytest.importorskip("lasso.dyna")
    from tests.test_field_metrics import write_synthetic

    source = tmp_path / "input"
    source.mkdir()
    path = write_synthetic(source / "d3plot")
    service = Service(Settings(tmp_path / "work", allowed_roots=(source,)))
    snapshot = flow.plan_family(path, flow.root_guard((source,))).capture()
    actions = []

    async def call(session, profile, action, **args):
        actions.append(action)
        assert action in ("query_entities", "prepare_native_program")
        raw = getattr(service, action)(**args)
        if action == "prepare_native_program":
            data = raw["data"]
            if fault == "family":
                data["macro_pick_binding"]["model"]["family"].pop()
            if fault == "id":
                data["macro_pick_binding"]["picks"]["E1"]["entity_id"] = 103
            if fault == "commands":
                data["rendered_source"] += "pall\n"
            if fault == "unbound":
                data["macro_pick_binding"]["picks"]["E1"]["warnings"] = []
        return raw

    monkeypatch.setattr(flow, "call", call)
    monkeypatch.setattr(flow.states, "call", call)
    # The synthetic reader fixture uses padded, zero-coordinate corner rows. Geometry
    # validity is covered separately by the propagation tests on real corner layouts.
    frame = dict(time=None, faces={101: [1, 1, 1, 1]}, xyz={1: [0., 0., 0.]}, parts={101: 300})
    pending = flow.preview(None, "compact", path, snapshot, frame, 101)
    if fault:
        with pytest.raises(ValueError, match="reference binding"):
            asyncio.run(pending)
    else:
        result = asyncio.run(pending)
        assert result["query"]["status"] == "partial" and result["query"]["warnings"]
        assert result["status"] == "prepared" and result["shell_id"] == 101
        assert result["rendered_source"].endswith("genselect shell add shell 101\n")
    assert actions == ["query_entities", "prepare_native_program"]


@pytest.mark.parametrize("fault", [
    None, "family", "input", "scope", "selector", "query_id", "state", "geometry", "query_scalar",
    "field_scalar", "field_flag", "stored_rows", "deleted",
])
def test_recompute_saved_inputs_and_reject_deleted_or_stale_selection(tmp_path, monkeypatch, fault):
    model, plot = tmp_path / "mesh.k", tmp_path / "d3plot"
    source = SimpleNamespace(path=model, original_sha256="a" * 64)
    deck = SimpleNamespace(main=source, files={model: source})
    family = SimpleNamespace(records=[dict(path=str(plot), sha256="b" * 64)])
    summary = dict(keyword_files={model.name: "a" * 64}, units="as_stored", results={plot.name: "b" * 64},
                   mesh=dict(shells=1), frames={}, identification={}, part_ids=[10], state=2)
    receipts = {}
    frames = {}
    flag = fault != "deleted"
    stored = dict(values={101: (3.5, flag)}, quantity="sxx", point=1)
    for kind in ("keyword", "reference", "deformed"):
        current = kind == "deformed"
        state, time = (2, .5) if current else (None, None)
        source_kind = "keyword" if kind == "keyword" else "d3plot"
        path = str(model if kind == "keyword" else plot)
        config = "deformed" if current else "reference"
        selector = dict(entity_type="shell", configuration=config, state=state, predicate=dict(kind="ids", ids=[101]))
        frame = dict(time=time, shell_ids=[101], node_ids=[1, 2, 3], selector=selector)
        if kind != "keyword":
            summary["frames"][kind] = deepcopy(frame)
        xyz = {1: [0, 0, 0], 2: [1, 0, 0], 3: [0, 1, int(current)]}
        frames[kind] = dict(frame, faces={101: [1, 2, 3, 3]}, parts={101: 10}, xyz=xyz)
        summary["identification"][kind] = dict(job_id=kind, status="succeeded", warnings=[], count=1)
        params = dict(path=path, source_kind=source_kind, selector=deepcopy(selector), state=state)
        row = dict(entity_id=101, node_ids=[1, 2, 3, 3], part_id=10,
                   node_coordinates=deepcopy([xyz[n] for n in (1, 2, 3, 3)]))
        if current:
            params.update(quantity="sxx", stored_point=1)
            row["result"] = dict(state=2, time=.5, quantity="sxx", stored_sampling=dict(index=1),
                                 deletion_status="stored", value=3.5, alive=flag)
        data = dict(read_only=True, entities=[row], count=1, state=state, state_time=time, configuration=config,
                    source_kind=source_kind, entity_type="shell")
        receipts[kind] = params, flow.JobResult(operation="query_entities", status="succeeded", data=data,
                                                checks=[dict(name="input_bytes_unchanged", status="passed")])
    summary["field"] = dict(job_id="field", rows=[dict(shell_id=101, part_id=10, value=3.5, alive=flag)])
    params = dict(path=str(plot), mask="all", family="shell", part_ids=[10], units="as_stored", quantity="sxx",
                  state=2, stored_point=1)
    data = dict(params, ids=[101], row_count=1, time=.5, sampling=dict(index=1), values=[3.5], alive=[flag])
    receipts["field"] = params, flow.JobResult(operation="extract_field", status="succeeded", data=data)
    monkeypatch.setattr(flow, "read_receipt", lambda folder, item, action, inputs: receipts[item["job_id"]])
    if fault == "family":
        summary["results"][plot.name] = "c" * 64
    if fault == "input":
        summary["keyword_files"][model.name] = "c" * 64
    if fault == "scope":
        summary["frames"]["deformed"]["node_ids"].append(4)
    if fault == "selector":
        receipts["keyword"][0]["selector"]["predicate"]["ids"] = [202]
    if fault == "query_id":
        receipts["reference"][1].data["entities"][0]["entity_id"] = 102
    if fault == "state":
        receipts["deformed"][0]["state"] = 1
    if fault == "geometry":
        receipts["deformed"][1].data["entities"][0]["node_coordinates"][0][0] = 4
    if fault == "query_scalar":
        receipts["deformed"][1].data["entities"][0]["result"]["value"] = -3.5
    if fault == "field_scalar":
        receipts["field"][1].data["values"] = [-3.5]
    if fault == "field_flag":
        receipts["field"][1].data["alive"] = [1]
    if fault == "stored_rows":
        summary["field"]["rows"][0]["part_id"] = 20
    args = tmp_path, summary, deck, plot, family, frames, dict(shells=1), stored
    if fault:
        with pytest.raises(ValueError):
            flow.check_selection(*args)
    else:
        flow.check_selection(*args)
