"""Negative controls for explicit solid ownership. These tests never launch LS-PrePost."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from examples.workflows import paired_part_audit as audit
from examples.workflows.paired_part_inventory import _admit
from examples.workflows.paired_part_probe import request
from ls_prepost_mcp.native_plot_receipts import LEGACY_FIXED, version_matches
from tests.test_sequential_parts import pair


def observations(tmp_path):
    _, _, db = pair(tmp_path)
    a = db.arrays
    corners = a["node_ids"][a["element_solid_node_indexes"]].tolist()
    # Reverse every registry independently of binary row order.
    measured = dict(num_parts=2, num_validparts=2, parts=[dict(id=2, title="second "), dict(id=1, title="first")],
                    members=[[1, [102]], [2, [91]]], num_nodes=16, node_ids=a["node_ids"][::-1].tolist(),
                    coordinates=a["node_coordinates"][::-1].T.tolist(), num_elements=2,
                    families=dict(solid=[[102, corners[1]], [91, corners[0]]]))
    return measured, a, {1: "first", 2: "second"}, {91: 2, 102: 1}


def test_native_registry_joins_users_not_rows(tmp_path):
    result = audit.compare_registry(*observations(tmp_path))
    assert (result["nodes"], result["solids"], result["ordered_corners"]) == (16, 2, 16)
    assert result["max_abs_coordinate_difference"] == 0 and result["coordinate_components"] == 48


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
    observed, *expected = observations(tmp_path)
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
    _admit(job, data)
    data["elements"]["beam"] = {"count": 10}
    with pytest.raises(ValueError, match="bounded solid"):
        _admit(job, data)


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
