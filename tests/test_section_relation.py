"""Host-only tests for matching printed components, ID selection, timing and reporting."""
import asyncio
import csv
import json
import math
import os
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from examples.workflows.section_relation import _check_ids, _sources, analyse, pair, publish, run
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service

NODE = [(0., 0.), (1., 6.), (2., -2.)]
SECTION = [(0., 0.), (.25, -1.), (1.125, 3.), (2., 4.)]


def test_nonmonotonic_motion_keeps_force_acquisition_order_and_all_brackets():
    rows = pair(NODE, SECTION, alignment="section-linear", max_gap=1.)
    assert [r["time"] for r in rows] == [0, .25, 1.125, 2.]
    assert [r["y_displacement"] for r in rows] == [0, 1.5, 5, -2]
    assert [r["y_force"] for r in rows] == [0, -1, 3, 4]
    assert [r["right_weight"] for r in rows] == [0, .25, .125, 0]
    assert [r["method"] for r in rows] == ["exact", "linear", "linear", "exact"]
    assert (rows[2]["left_time"], rows[2]["right_time"]) == (1., 2.)
    assert (rows[2]["left_displacement"], rows[2]["right_displacement"]) == (6., -2.)


@pytest.mark.parametrize("other", [SECTION, SECTION[:3], [(0., 0.), (1., 1.), (2.000000000000001, 2.)]])
def test_exact_is_default_even_for_nearly_equal_or_equal_length_grids(other):
    with pytest.raises(ValueError, match="Unequal"):
        pair(NODE, other)


@pytest.mark.parametrize("limit", [None, 0, -1, .99999, True, float("inf"), float("nan")])
def test_missing_or_oversized_interpolation_interval(limit):
    with pytest.raises(ValueError, match="maximum gap"):
        pair(NODE, SECTION, alignment="section-linear", max_gap=limit)


@pytest.mark.parametrize("invalid", [
    [], [(0., 1.)], [(0., 1.), (0., 2.)], [(1., 2.), (0., 1.)],
    [(0., math.nan), (1., 2.)], [(0., 1.), (math.inf, 2.)], [(0., 1.), (1., -math.inf)],
    [(0., 0.), (5e-324, 4.)], [(1e16, 0.), (1e16+2., 1.)], [(-1e308, 0.), (1e308, 4.)],
])
def test_bad_grids_rejected_on_either_side(invalid):
    for args in [(invalid, NODE), (NODE, invalid)]:
        with pytest.raises(ValueError):
            pair(*args, alignment="section-linear", max_gap=2.)


@pytest.mark.parametrize("sample", [[(-.01, 1.), (.5, 2.)], [(0., 1.), (2.01, 2.)]])
def test_no_extrapolation(sample):
    with pytest.raises(ValueError, match="extrapolation"):
        pair(NODE, sample, alignment="section-linear", max_gap=2.)


def test_bad_alignment_and_misleading_arguments():
    with pytest.raises(ValueError):
        pair(NODE, NODE, alignment="nearest")
    with pytest.raises(ValueError):
        pair(NODE, NODE, max_gap=2.)


def test_resolution_and_plateau():
    with pytest.raises(ValueError, match="weight resolution"):
        pair(NODE, [(1.+math.ulp(1.), 2.), (2., 1.)], alignment="section-linear", max_gap=2.)
    with pytest.raises(ValueError, match="displacement resolution"):
        pair([(0., 1.), (1., 1.+math.ulp(1.))], [(0., 1.), (.5, 2.)], alignment="section-linear", max_gap=1.)
    rows = pair([(0., 2.), (1., 2.)], [(0., 1.), (.5, 2.)], alignment="section-linear", max_gap=1.)
    assert rows[1]["y_displacement"] == 2 and rows[1]["method"] == "linear"


@pytest.mark.parametrize("values", [(True, 1, 0), (1, 0, None), (1, 4, -1), (1, 2.0, 3), (3, 1, False)])
def test_invalid_ids(values):
    with pytest.raises(ValueError):
        _check_ids(*values)


def inputs(folder):
    folder.mkdir()
    head = [" Synthetic job", " ls-dyna synthetic"]
    nodes = head.copy()
    sections = head + [" line#1 section# time x-force y-force z-force magnitude",
                       " line#2 resultant moments x-moment y-moment z-moment magnitude",
                       " line#3 centroids x y z area"]
    for i, (t, d) in enumerate(NODE):
        nodes += [f" nodal print out for time step {i+1} ( at time {t} )",
                  " nodal point x-disp y-disp z-disp x-vel y-vel z-vel x-accl y-accl z-accl x-coor y-coor z-coor"]
        for uid, y in ((5, -99), (97, d)):
            nodes.append(f"{uid:10d}" + "".join(f"{v:12.5E}" for v in (1, y, 3, 0, 0, 0, 0, 0, 0, 4, 5, 6)))
        for sid, fy, ac in ((8, -50, 0), (55, i*4, 14)):
            sections += [f" {sid} {t} 2 {fy} 7 8", f"ac ID = {ac} 0 0 0 0", "0 0 0 1"]
    for name, lines in (("nodout", nodes), ("secforc", sections)):
        (folder / name).write_text("\n".join(lines)+"\n", encoding="ascii", newline="\n")
    return folder


def workflow(tmp_path, *, ref=14, mutate=None, node=97, section=55):
    source = inputs(tmp_path / "input")
    work = (tmp_path / "work").resolve()
    service = Service(Settings(work, allowed_roots=(source,)))

    async def call(**args):
        assert args["native_check"] is False
        response = service.extract_database(**args)
        if mutate and args["database"] == "secforc":
            mutate(source, response)
        return JobResult.model_validate(response)

    return asyncio.run(analyse(call, source, work, node, section, ac_id=ref))


def test_host_jobs_verify_selected_columns_and_ac_id(tmp_path):
    summary, rows = workflow(tmp_path)
    assert summary["inputs"]["secforc"]["ac_id"] == 14
    assert summary["inputs"]["secforc"]["stored_column"] == 1
    assert summary["interpolated"] == 0 and not summary["native"]
    assert [r["y_displacement"] for r in rows] == [0, 6, -2]
    assert [r["y_force"] for r in rows] == [0, 4, 8]
    publish(tmp_path, summary, rows)
    folder = tmp_path / "report"
    with (folder / "relation.csv").open(encoding="utf8") as stream:
        data = list(csv.DictReader(stream))
    assert [(r["node_id"], r["section_id"], r["ac_id"]) for r in data] == [("97", "55", "14")]*3
    assert [r["method"] for r in data] == ["exact"]*3
    assert not (tmp_path / "pending").exists()
    assert json.loads((folder / "summary.json").read_text()) == json.loads(json.dumps(summary))
    assert ET.parse(folder / "relation.svg").getroot().tag.endswith("svg")


@pytest.mark.parametrize("args", [{"ref": None}, {"ref": 0}, {"ref": 15}, {"node": 8}, {"section": 97}])
def test_ac_reference_and_missing_entities(tmp_path, args):
    with pytest.raises(ValueError):
        workflow(tmp_path, **args)


def test_valid_input_edit_rejected(tmp_path):
    def edit(folder, response):
        path = folder / "nodout"
        path.write_bytes(path.read_bytes().replace(b"6.00000E+00", b"7.00000E+00"))
    with pytest.raises(ValueError, match="changed"):
        workflow(tmp_path, mutate=edit)


def test_tampered_artifact(tmp_path):
    def edit(folder, response):
        Path(response["artifacts"][0]["path"]).write_bytes(b"forged")
    with pytest.raises(ValueError, match="CSV changed"):
        workflow(tmp_path, mutate=edit)


def test_mismatched_run_headers(tmp_path):
    source = inputs(tmp_path / "input")
    path = source / "secforc"
    path.write_text(path.read_text().replace("Synthetic job", "Other job"), encoding="ascii")
    with pytest.raises(ValueError, match="pair"):
        _sources(source)


def test_no_output_near_inputs_or_existing_work(tmp_path):
    source = inputs(tmp_path / "input")
    with pytest.raises(ValueError, match="outside"):
        asyncio.run(run(source, source / "out", 97, 55))
    with pytest.raises(FileExistsError):
        asyncio.run(run(source, tmp_path, 97, 55))
    with pytest.raises(ValueError, match="separator"):
        _sources(tmp_path / ("left" + os.pathsep + "right"))
