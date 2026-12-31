"""Offline controls for explicit solid ownership. These tests never launch LS-PrePost."""

import asyncio
from contextlib import asynccontextmanager
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pytest

from examples.workflows import paired_part_audit as audit
from examples.workflows import paired_part_inventory as inventory
from examples.workflows.paired_part_probe import request
from ls_prepost_mcp.native_plot_receipts import LEGACY_FIXED, version_matches
from tests.test_sequential_parts import pair


def observations(db):
    a = db.arrays
    corners = a["node_ids"][a["element_solid_node_indexes"]].tolist()
    # Reverse every registry independently of binary row order.
    measured = dict(num_parts=2, num_validparts=2, parts=[dict(id=2, title="second "), dict(id=1, title="first")],
                    members=[[1, [102]], [2, [91]]], num_nodes=16, node_ids=a["node_ids"][::-1].tolist(),
                    coordinates=a["node_coordinates"][::-1].T.tolist(), num_elements=2,
                    families=dict(solid=[[102, corners[1]], [91, corners[0]]]))
    return measured, a, {1: "first", 2: "second"}, {91: 2, 102: 1}


def test_native_registry_joins_users_not_rows(tmp_path):
    _, _, db = pair(tmp_path)
    result = audit.compare_registry(*observations(db))
    assert (result["nodes"], result["solids"], result["ordered_corners"]) == (16, 2, 16)
    assert result["max_abs_coordinate_difference"] == 0 and result["coordinate_components"] == 48


@pytest.fixture
def reader_case(tmp_path, monkeypatch):
    model, source, db = pair(tmp_path)
    measured, _, titles, _ = observations(db)
    db.header.has_element_deletion_data = True
    db.arrays.update(element_solid_is_alive=np.array([[0., 2.]]), timesteps=np.array([1.]))
    data = dict(part_id_scope="unconfirmed_title_ids", part_title_mapping="unconfirmed",
                parts=[dict(id=i, title=None) for i in (1, 2)], states=2, times=[0., 1.],
                elements=dict(solid=dict(count=2, deleted_at_last_state=1)))
    measured.update(num_states=2, current_state=2, times=[0., 1.], num_active=1, active=[102])
    # The synthetic mesh has no MAT or SECTION cards. Use real mesh and export checks.
    monkeypatch.setattr(audit, "attributes", lambda _: dict(
        parts={i: dict(heading=t) for i, t in titles.items()}, materials={}, sections={}))
    return model, source, db, data, measured


def compare_pair(case):
    model, source, db, data, measured = case
    deck = inventory._load(model)
    keyword = {k: deepcopy(v) for k, v in measured.items()
               if k not in ("num_states", "current_state", "times", "num_active", "active")}
    keyword["parts"].reverse()
    keyword["members"].reverse()
    return audit.compare(deck, deck, source, db, data, measured, keyword)


def test_reader_labels_are_independent_of_pid_and_solid_order(reader_case):
    _, _, db, data, _ = reader_case
    db.arrays["part_titles_ids"] = np.array([83, 17])
    data["parts"] = [dict(id=17, title=None), dict(id=83, title=None)]
    db.arrays["element_solid_ids"] = np.array([102, 91])
    db.arrays["element_solid_is_alive"] = np.array([[2, 0]])
    assert audit.reader_activity(data, db.arrays) == {102}
    assert "part_ids" not in db.arrays and all(p["title"] is None for p in data["parts"])


@pytest.mark.parametrize("live", [[102], [102, 91], []])
def test_paired_registry_checks_live_members_by_eid(reader_case, live):
    _, _, db, data, measured = reader_case
    db.arrays["element_solid_is_alive"] = np.array([[2. if i in live else 0. for i in (91, 102)]])
    data["elements"]["solid"]["deleted_at_last_state"] = 2 - len(live)
    measured.update(active=live, num_active=len(live))
    original = deepcopy(data)
    result = compare_pair(reader_case)
    assert result["reader_pid_scope"] == "unconfirmed_title_ids" and data == original
    assert "part_ids" not in db.arrays and result["clock"]["states"] == 2
    assert result["parts"] == [
        dict(pid=pid, solids=1, nodes=8, active=int(eid in live), deleted=int(eid not in live))
        for pid, eid in ((1, 102), (2, 91))]


@pytest.mark.parametrize("bad_id", [2, 3, 1.0, True, "1", 0])
def test_matching_counts_cannot_hide_bad_reader_labels(reader_case, bad_id):
    _, _, _, data, _ = reader_case
    data["parts"][0]["id"] = bad_id
    with pytest.raises(ValueError, match="reader title"):
        compare_pair(reader_case)


@pytest.mark.parametrize("change", [
    dict(active=[91]), dict(active=[103]), dict(active=[102, 102], num_active=2),
    dict(active=[102.]), dict(num_active=True), dict(num_active=2),
    dict(times=[.1, 1.]), dict(current_state=1), dict(num_states=3),
])
def test_wrong_native_activity_or_clock_rejected(reader_case, change):
    *_, measured = reader_case
    measured.update(change)
    with pytest.raises(ValueError, match="active solid|Native state|Native time"):
        compare_pair(reader_case)


@pytest.mark.parametrize("flags", [
    [[0., -1.]], [[0., 1.5]], [[0., np.inf]], [[0., np.nan]], [[False, True]],
    [["0", "1"]], [0, 1], [[0]], [[0, 1], [0, 1]], None,
])
def test_invalid_last_state_codes_rejected(reader_case, flags):
    _, _, db, data, _ = reader_case
    db.arrays["element_solid_is_alive"] = np.asarray(flags)
    with pytest.raises(ValueError, match="activity records|MDLOPT2"):
        audit.reader_activity(data, db.arrays)


@pytest.mark.parametrize("field,values", [
    ("part_ids", [1, 2]), ("part_titles_ids", [1., 2.]), ("part_titles_ids", [1, 1]),
    ("element_solid_ids", [91, 91]), ("element_solid_ids", [91, 0]),
    ("timesteps", [0., 1.]), ("timesteps", [True]), ("timesteps", [np.inf]),
])
def test_invalid_selected_state_arrays_rejected(reader_case, field, values):
    _, _, db, data, _ = reader_case
    db.arrays[field] = np.asarray(values)
    with pytest.raises(ValueError):
        audit.reader_activity(data, db.arrays)


@pytest.mark.parametrize("mutation", [
    lambda d: d.update(part_id_scope="stored_user_ids"),
    lambda d: d.update(part_title_mapping="internal_ordinal"),
    lambda d: d["parts"][0].update(title="first"),
    lambda d: d["parts"].pop(),
    lambda d: d.update(states=2.),
    lambda d: d.update(states=3),
    lambda d: d.update(times=[0., True]),
    lambda d: d.update(times=[np.nan, 1.]),
    lambda d: d.update(times=[2., 1.]),
    lambda d: d["elements"]["solid"].update(count=2.),
    lambda d: d["elements"]["solid"].update(count=3),
    lambda d: d["elements"]["solid"].update(deleted_at_last_state=True),
    lambda d: d["elements"]["solid"].pop("deleted_at_last_state"),
])
def test_inconsistent_reader_inventory_rejected(reader_case, mutation):
    _, _, db, data, _ = reader_case
    mutation(data)
    with pytest.raises(ValueError):
        audit.reader_activity(data, db.arrays)


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("mismatch", ["label", "time", "deletion", "flags", None])
def test_workflow_checks_reader_before_native_or_publication(reader_case, monkeypatch, tmp_path, native, mismatch):
    model, source, db, data, _ = reader_case
    if mismatch == "label":
        data["parts"][0]["id"] = 5
    elif mismatch == "time":
        db.arrays["timesteps"][0] = .5
    elif mismatch == "deletion":
        data["elements"]["solid"]["deleted_at_last_state"] = 0
    elif mismatch == "flags":
        db.arrays["element_solid_is_alive"][0, 1] = -1
    calls = []
    output = tmp_path / "proof"

    @asynccontextmanager
    async def opened(inputs, folder, profile, executable):
        folder.mkdir()
        yield None, SimpleNamespace(verify=lambda: None, version="4.13.0.1") if executable else None

    async def call(session, profile, operation, **kwargs):
        calls.append(operation)
        if operation == "run_script":
            raise RuntimeError("mock native boundary")
        assert kwargs == dict(path=str(source), native_check=False)
        return dict(operation="result_info", status="partial", warnings=["Missing user PIDs"], data=data)

    def select(path, states, fields):
        assert (path, states, fields) == (source, [2], ["element_solid_is_alive"])
        return db, {2: 0}

    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    monkeypatch.setattr(inventory, "opened", opened)
    monkeypatch.setattr(inventory, "call", call)
    monkeypatch.setattr(inventory, "reader", lambda job, *_: job.data)
    monkeypatch.setattr(inventory, "selected_database", select)
    run = inventory.run(model, source, output, native_executable=tmp_path / "mock.exe" if native else None)
    if mismatch:
        with pytest.raises(ValueError, match="reader title|last time|deletion count|MDLOPT2"):
            asyncio.run(run)
    elif native:
        with pytest.raises(RuntimeError, match="mock native boundary"):
            asyncio.run(run)
    else:
        summary = asyncio.run(run)
        assert summary["reader_status"] == "partial" and summary["native_run"] is False
        assert summary["reader_part_id_scope"] == "unconfirmed_title_ids"
    assert calls == (["result_info", "run_script"] if native and not mismatch else ["result_info"])
    assert (output / "summary.json").exists() == (not native and not mismatch)


@pytest.mark.parametrize("mutation", [
    lambda m: m["parts"][0].update(id=1),
    lambda m: m["parts"][0].update(title="first"),
    lambda m: m["members"][1][1].append(102),
    lambda m: m["members"][1][1].clear(),
    lambda m: m.update(members=[[1, [91]], [2, [102]]]),
    lambda m: m["members"][0][1].__setitem__(0, 102.0),
    lambda m: m.update(num_parts=True),
    lambda m: m["node_ids"].reverse(),
    lambda m: m["coordinates"][0].__setitem__(0, float("nan")),
    lambda m: m["coordinates"][1].__setitem__(3, 1e-8),
    lambda m: m["families"].update(shell=[]),
    lambda m: m["families"]["solid"][1][1].reverse(),
    lambda m: m["families"]["solid"][1][1].__setitem__(0, 10.0),
    lambda m: m["families"]["solid"].pop(),
])
def test_identity_and_mesh_corruption_rejected(tmp_path, mutation):
    _, _, db = pair(tmp_path)
    observed, *expected = observations(db)
    mutation(observed)
    with pytest.raises(ValueError):
        audit.compare_registry(observed, *expected)


def declarations():
    return dict(parts={1: dict(pid=1, mid=10, secid=30, grav=None, heading="Plate")},
                materials={10: dict(mid=10, e=1.1, vp=None)}, sections={30: dict(secid=30, elform=0)})


def test_only_documented_blank_expansions_are_recorded():
    source = declarations()
    saved = deepcopy(source)
    saved["parts"][1]["grav"] = 0
    saved["materials"][10]["vp"] = 0.0
    assert audit.compare_attributes(source, saved) == [["parts", 1, "grav"], ["materials", 10, "vp"]]
    assert source == declarations()


@pytest.mark.parametrize("family,uid,key,bad", [
    ("materials", 10, "e", 1.2), ("materials", 10, "vp", 1), ("parts", 1, "mid", 100),
    ("parts", 1, "heading", "Projectile"), ("sections", 30, "elform", None),
    ("parts", 1, "eosid", 0), ("parts", 1, "grav", 5)
])
def test_changed_model_attributes_rejected(family, uid, key, bad):
    saved = declarations()
    saved[family][uid][key] = bad
    with pytest.raises(ValueError):
        audit.compare_attributes(declarations(), saved)


def test_mixed_family_rejected_before_any_native_request():
    job = SimpleNamespace(status="partial")
    data = dict(part_id_scope="unconfirmed_title_ids", part_title_mapping="unconfirmed", parts=[dict(title=None)],
                elements={"solid": {"count": 5}}, states=10)
    inventory._admit(job, data)
    data["elements"]["beam"] = {"count": 10}
    with pytest.raises(ValueError, match="bounded solid"):
        inventory._admit(job, data)


@pytest.mark.parametrize("v", ["4.10.0.1", "4.11.0.1", "4.12.0.1", "4.13.0.1", "4.14.0.1"])
def test_program_contains_no_host_numbers_or_expected_values(v):
    result, keyword = request(v, True), request(v, False)
    assert result["parameters"] == {"result": True} and keyword["parameters"] == {"result": False}
    assert keyword["code"].startswith(result["code"])
    assert "registry.k" not in result["code"] and "registry.k" in keyword["code"]
    assert ("titles.scl" in result["code"]) == (v in ("4.10.0.1", "4.11.0.1", "4.12.0.1"))
    assert all(s in result["code"] for s in ("elemofpart_ids", "element_connectivity", "active_elements_ids"))


@pytest.mark.parametrize("version,checksum", LEGACY_FIXED.items())
def test_legacy_conflict_requires_known_bytes_and_both_version_strings(version, checksum):
    cap = dict(version_source="file_version_resource", resource_conflict=True, resource_string_conflict=False,
               file_version=version, product_version=version, fixed_file_version="4.9.0.1")
    assert version_matches(cap, version, checksum)
    assert not version_matches(cap, version, "0"*64)
    assert not version_matches(dict(cap, fixed_file_version="4.8.0.1"), version, checksum)
    assert not version_matches(dict(cap, product_version="4.9.0.1"), version, checksum)
