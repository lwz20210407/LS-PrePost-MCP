"""A05 order workaround. Keep the raw-order rejection and prove ID/array preservation."""

import asyncio
import json

import numpy as np
import pytest

from examples.workflows import macro_history as mh
from examples.workflows import ordered_macro_history as ordered
from tests.test_macro_history import synthetic


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    model = synthetic(tmp_path / "input", ordered=False)
    source = tmp_path / "user.mac"
    source.write_text(mh.template([71, 29], "zx"), encoding="ascii")
    return model, source


@pytest.mark.parametrize("profile", ("full", "compact"))
def test_only_the_explicit_workaround_prepares_an_ordered_copy(fixture, tmp_path, profile):
    model, source = fixture
    original, text = ordered.family(model), source.read_bytes()
    with pytest.raises(ValueError, match="strictly increasing"):
        asyncio.run(mh.run(model, tmp_path / "raw", source=source))
    out = tmp_path / "proof"
    report = asyncio.run(ordered.run(model, source, out, macro="positions", profile=profile))
    assert report["status"] == "prepared" and report["reverse_byte_exact"]
    assert not report["original_native_executed"] and not report["native_macro_exec_verified"]
    assert report["original"] == ordered.hashes(original) and report["original"] != report["ordered"]
    assert report["source_sha256"] == mh.digest(source)
    assert (out / "replay" / "positions.mac").read_bytes() == text == source.read_bytes()
    assert [r["node"] for r in report["requests"]] == [71, 71, 29, 29]
    assert [r["axis"] for r in report["requests"]] == ["z", "x", "z", "x"]
    assert json.loads((out / "summary.json").read_bytes()) == report
    assert "coordinates" not in report and not (out / "replay" / "coordinates.csv").exists()
    a = ordered.read(ordered.family(out / "ordered" / "d3plot")).arrays
    assert list(a["node_ids"]) == [11, 29, 71, 97]
    assert a["element_shell_node_indexes"].tolist() == [[0, 2, 1, 3]]
    assert a["node_coordinates"][1].tolist() == [3, 2, 0]
    assert a["node_displacement"][:, 1, 0].tolist() == [3, 4.5, 5]
    original.verify()


@pytest.mark.parametrize("defect", ("duplicate", "ordered", "bad_corner", "unhandled", "missing"))
def test_refuse_unsafe_or_inapplicable_reordering(fixture, defect):
    plot = ordered.read(ordered.family(fixture[0]))
    a = plot.arrays
    if defect == "duplicate":
        a["node_ids"][0] = a["node_ids"][1]
    elif defect == "ordered":
        a["node_ids"].sort()
    elif defect == "bad_corner":
        a["element_shell_node_indexes"][0, 0] = -1
    elif defect == "unhandled":
        a["unknown_node_field"] = np.zeros((3, 4))
    with pytest.raises(ValueError):
        ordered.inspect_layout(plot, [999 if defect == "missing" else 29])


@pytest.mark.parametrize("field", ["node_coordinates", "node_displacement", "element_shell_node_indexes",
                                   "element_shell_is_alive", "element_shell_stress", "timesteps"])
def test_every_changed_field_is_rejected(fixture, tmp_path, field):
    copy, original, _ = ordered.prepare(ordered.family(fixture[0]), [29], tmp_path)
    decoded = ordered.read(copy).arrays
    decoded[field].flat[0] += 1
    with pytest.raises(ValueError, match="mismatch"):
        ordered.compare_arrays(original, decoded, np.argsort(original["node_ids"]))


def test_inverse_family_mismatch_stops_before_mcp(fixture, tmp_path, monkeypatch):
    real = ordered.write_permutation

    def drift(plot, order, folder):
        snapshot = real(plot, order, folder)
        if folder.name == "reverse":
            (folder / "d3plot02").write_bytes(b"untracked state continuation")
            snapshot = ordered.family(folder / "d3plot")
        return snapshot

    monkeypatch.setattr(ordered, "write_permutation", drift)
    monkeypatch.setattr(mh, "run", lambda *a, **kw: pytest.fail("No MCP on an inexact reorder"))
    out = tmp_path / "output"
    with pytest.raises(ValueError, match="every source byte"):
        asyncio.run(ordered.run(*fixture, out, macro="positions"))
    assert not (out / "summary.json").exists()


def test_reject_existing_output_and_unsafe_source(fixture, tmp_path):
    model, source = fixture
    original = ordered.family(model)
    with pytest.raises(ValueError, match="new output"):
        asyncio.run(ordered.run(model, source, tmp_path, macro="positions"))
    with pytest.raises(ValueError, match="outside"):
        asyncio.run(ordered.run(model, source, model.parent / "new", macro="positions"))
    source.write_text(mh.template([29], "x").replace("point1_x.csv", "../escape.csv"), encoding="ascii")
    out = tmp_path / "output"
    with pytest.raises(ValueError):
        asyncio.run(ordered.run(model, source, out, macro="positions"))
    assert not out.exists()
    original.verify()


def test_final_check_uses_source_order_even_if_the_csv_digest_matches(tmp_path):
    path = tmp_path / "coordinates.csv"
    source = dict(node_displacement=np.array([[[5, 8, 9], [11, 13, 17]]]), timesteps=[0.5])

    def verify(value):
        path.write_text(f"node_id,axis,state,time,coordinate\n29,y,1,0.5,{value}\n", encoding="utf8")
        return ordered.verify_coordinates(tmp_path, dict(aggregate_sha256=mh.digest(path)),
                                          {"p.csv": (29, "y")}, source, {29: 1})

    assert verify(13)["max_abs_error"] == 0
    with pytest.raises(ValueError, match="Original coordinate mismatch"):
        verify(8)


def test_solid_copy_keeps_velocity_acceleration_and_user_connectivity(tmp_path, monkeypatch):
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    plot = pytest.importorskip("lasso.dyna").D3plot()
    grid = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
                     [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]], dtype=np.float32)
    step = np.arange(3 * 8 * 3, dtype=np.float32).reshape((3, 8, 3)) / 64
    ids = np.array([73, 19, 47, 11, 105, 1001, 101, 61])
    plot.arrays.update(
        node_ids=ids, node_coordinates=grid, node_displacement=grid + step, node_velocity=step + 9,
        node_acceleration=step - 3, part_ids=np.array([10]), element_solid_ids=np.array([200]),
        element_solid_node_indexes=np.arange(8).reshape((1, 8)), element_solid_part_indexes=np.array([0]),
        timesteps=np.array([0.0, 0.125, 0.75]), element_solid_stress=np.ones((3, 1, 1, 6), dtype=np.float32),
        element_solid_is_alive=np.ones((3, 1), dtype=np.float32))
    folder = tmp_path / "original"
    folder.mkdir()
    plot.write_d3plot(str(folder / "d3plot"))
    source = ordered.family(folder / "d3plot")
    copy, arrays, indices = ordered.prepare(source, [11, 73], tmp_path)
    result = ordered.read(copy).arrays
    assert indices == {11: 3, 73: 0}
    np.testing.assert_array_equal(result["node_ids"][result["element_solid_node_indexes"][0]], ids)
    for name in ("node_displacement", "node_velocity", "node_acceleration"):
        np.testing.assert_array_equal(result[name][:, 0], arrays[name][:, 3])
    source.verify()
