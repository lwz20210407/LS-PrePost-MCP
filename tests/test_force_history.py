"""End-to-end host force histories over real Service jobs, including synthetic LSDA shards."""

import asyncio
import math
from pathlib import Path

import pytest

from examples.workflows.force_history import analyse, assemble
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service
from tests.test_force_resultant import CONTACT, SECTION


def run(work, path, database="rcforc", uid=2, change=None, native=False):
    service = Service(Settings(work, allowed_roots=(path.parent,)))

    async def call(**kwargs):
        response = service.extract_database(**kwargs)
        if change:
            change(response)
        return JobResult.model_validate(response)

    return asyncio.run(analyse(call, path, work, database, uid, "kN", "ms", native=native))


def test_two_sides_two_peaks_and_signed_impulses(tmp_path):
    source = tmp_path / "rcforc"
    source.write_text(CONTACT, encoding="ascii")
    report, series = run(tmp_path / "work", source)
    a, b = report["series"]
    assert report["impulse_unit"] == "kN*ms"
    assert (a["side"], a["peak"]["time"], a["peak"]["value"]) == (0, 1, 7)
    assert (b["side"], b["peak"]["time"], b["peak"]["value"]) == (1, 0, 13)
    assert a["impulse_xyz"] == [-0.5, 3.5, 3.]
    assert b["impulse_xyz"] == [1.5, -1.5, -9.]
    assert series[0][0]["impulse_x"] == 0
    assert source.read_text(encoding="ascii") == CONTACT


def test_section_printed_columns_and_original_reference(tmp_path):
    source = tmp_path / "secforc"
    source.write_text(SECTION)
    report, series = run(tmp_path / "work", source, "secforc", 1)
    assert len(series) == 1 and report["local_frame_reference"]["id"] == 123
    assert report["series"][0]["side"] is None
    assert report["series"][0]["impulse_xyz"] == [4., 5., 1.]
    assert series[0][0]["force_magnitude"] == 1.7321
    assert series[0][0]["resultant_force"] == math.sqrt(3)


def test_single_sample_is_not_zero_impulse(tmp_path):
    source = tmp_path / "rcforc"
    source.write_text("SURFB 2 time 10 x 1 y -2 z 2 mass 0\n")
    report, series = run(tmp_path / "work", source)
    assert report["series"][0]["impulse_xyz"] is None
    assert report["series"][0]["peak"]["value"] == 3
    assert series[0][0]["impulse_y"] is None


@pytest.mark.parametrize("failure,error", [
    ("input", "input family changed"), ("artifact", "CSV changed"),
    ("component", "Unexpected force quantity"), ("identity", "entity/side"),
])
def test_drift_and_cross_step_mismatches_fail(tmp_path, failure, error):
    source = tmp_path / "rcforc"
    source.write_text(CONTACT)

    def mutate(result):
        if result["data"]["component"] == "y_force":
            if failure == "input":
                source.write_text(CONTACT.replace("-3", "-4"))
            if failure == "artifact":
                Path(result["artifacts"][0]["path"]).write_text("changed")
            if failure == "component":
                result["data"]["component"] = "z_force"
            if failure == "identity":
                result["data"]["column_key"] = ["entity_id"]

    with pytest.raises(ValueError, match=error):
        run(tmp_path / "work", source, change=mutate)


@pytest.mark.parametrize("reason", ["norm", "grid", "side"])
def test_no_interpolation_or_missing_side_fill(reason):
    axes = {f"{k}_force": {0: [(0, 0.), (2., 1.)]} for k in "xyz"}
    if reason == "norm":
        axes["resultant_force"] = {0: [(0, 0.), (2., 3.)]}
    if reason == "grid":
        axes["x_force"][0][1] = (2.000001, 1.)
    if reason == "side":
        axes["y_force"][1] = axes["y_force"].pop(0)
    with pytest.raises(ValueError):
        list(assemble(axes, "N", "s"))


def shard(path, t, index, *, include_side=True, section=False):
    Lsda = pytest.importorskip("lasso.dyna.lsda_py3").Lsda
    out = Lsda(str(path), "w")
    name = "/secforc" if section else "/rcforc"
    out.cd(name + "/metadata", 1)
    out.write("date", Lsda.I1, list(b"synthetic"))
    out.write("ids", Lsda.I4, [1] if section else [2, 2])
    if include_side and not section:
        out.write("side", Lsda.I4, [1, 0])
    out.cd(f"{name}/d{index:06d}", 1)
    out.write("time", Lsda.R8, [t])
    for k, scale in zip("xyz", [3., -4., 0.]):
        out.write(k + "_force", Lsda.R8, [scale*t] if section else [scale*t, -scale*t])
    out.close()


@pytest.mark.parametrize("section", [False, True])
def test_mpp_merged_in_stored_order_with_nonuniform_times(tmp_path, section):
    for i, t in enumerate([0., 1., 3.]):
        shard(tmp_path / f"binout{i:04d}", t, i + 1, section=section)
    p = tmp_path / "binout0000"
    report, curves = run(tmp_path / "work", p, "secforc" if section else "rcforc", 1 if section else 2)
    assert len(report["inputs"]) == 3
    assert [r["side"] for r in report["series"]] == ([None] if section else [1, 0])
    assert [r["resultant_force"] for r in curves[0]] == [0., 5., 15.]
    assert report["series"][0]["impulse_xyz"] == [13.5, -18., 0.]
    if not section:
        assert report["series"][1]["impulse_xyz"] == [-13.5, 18., 0.]


def test_binout_requires_contact_sides_and_refuses_native_ascii_route(tmp_path):
    p = tmp_path / "binout"
    shard(p, 1., 1, include_side=False)
    shard(tmp_path / "binout0001", 2., 2, include_side=False)
    with pytest.raises(ValueError, match="entity/side"):
        run(tmp_path / "work", p)
    with pytest.raises(ValueError, match="ASCII input"):
        run(tmp_path / "work", p, native=True)
