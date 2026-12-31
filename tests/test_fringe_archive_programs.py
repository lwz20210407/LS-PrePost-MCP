"""Regenerate the archived native SCL and camera commands without starting LS-PrePost."""

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import pytest

from ls_prepost_mcp import fringe_nodes, fringe_shell, fringe_thickness, fringe_validation
from ls_prepost_mcp.fringe_presentation import window_field_id
from tests.fringe_archive_evidence import AFTER, MEASURED, PACKAGE, assert_archive_module

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"
PROOF = EVIDENCE / "q02-variable-matrix/shell-projection-d70.json"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def _load(name):
    return json.loads((EVIDENCE / (name + ".json")).read_bytes())


def _program(args, state, time, bounds, private):
    family, qty = args["family"], args["quantity"]
    mode, zoom, part = args["averaging"], args.get("zoom"), args.get("part_id")
    layer, point = args.get("layer"), args.get("stored_point")
    if mode != "none":
        # No historical averaged example used the new part-selection code.
        assert family == "shell" and part is None and args["view"] == "isometric"
        assert type(zoom) in (int, float) and zoom == 1.0
        assert mode in ("minmax", "nodal")
        data = state, time, bounds, qty, layer, point, mode
        result = fringe_shell.averaging_program(*data, part_id=part, zoom=zoom)
        assert result == fringe_shell.averaging_program(*data)
        return result
    builtin = window_field_id(family, qty) if private else None
    if private and zoom is None:
        assert family == "solid" and args["view"] == "isometric"
        zoom = 1.0
    if family == "node":
        scale = fringe_nodes.legend_range(qty, *bounds)
        return fringe_nodes.program(state, time, part, qty,
                                    scale["display_min"], scale["display_max"], zoom, builtin=builtin)
    if qty == "thickness":
        return fringe_thickness.program(state, time, part, *bounds, zoom, builtin=builtin)
    return fringe_validation.make_program(state, time, part, *bounds, args["view"], zoom=zoom, builtin=builtin,
                                          family=family, quantity=qty, stored_point=point, layer=layer)


def _limits(row):
    extrema = row.get("raw_extrema") or row["extrema"]
    return [extrema[k]["value"] for k in ("min", "max")]


def _observations(proof):
    source = _load("q02-variable-matrix/replay-d56")
    runs = _load("q02-variable-matrix/five-builds-d56")
    reruns = _load("q02-variable-matrix/reader-d65")["profiles"]

    def field(group, key, row, version):
        args = row["arguments"].copy()
        if args.get("stored_point") == "auto":
            assert row["source"] == "uqpy" and args["layer"] == "mid"
            args["stored_point"] = 1
        limits = [row["field_min"], row["field_max"]]
        if key in proof["reader_minima"]:
            # The independent field comparison rounded these two minima before archiving.
            value = proof["reader_minima"][key]
            assert 0 < abs(value - limits[0]) < abs(value) * 1e-15
            limits[0] = value
        return group, row["job"], row["jobs"]["render"], row["png_sha256"], row, args, version, limits

    for archive, replay in zip(runs, reruns, strict=True):
        for key, base in source["matrix"].items():
            row = base | archive["changes"][key] | replay["changes"][key]
            if key == "solid-thickness":
                assert row["status"] == "unsupported_no_job" and "job" not in row
                continue
            yield field("matrix", key, row, archive["profile_hashes"]["version"])
    for key, row in source["material_cases"].items():
        yield field("eps", key, row, row["version"])

    for row in _load("q02-auto-point/observations-d14")["rows"]:
        if row["status"] == "failed":
            assert row["name"] == "s-zero" and "plot_job" not in row
            continue
        args = dict(row["request"], stored_point=row["resolved"])
        yield "auto", row["job_id"], row["plot_job"], row["image_sha256"], row, args, row["file_version"], _limits(row)
    gui = _load("q02-window-fringe/observations-d14")
    for row in gui["cases"].values():
        for run in row["runs"].values():
            if row["status"] == "failed":
                assert row["name"] == "s-zero" and "render" not in run
                continue
            args = row["request"].copy()
            if args["stored_point"] == "auto":
                args["stored_point"], = row["matches"]
            yield "window", run["job"], run["render"], row["png"], row, args, gui["version"], _limits(row)

    for row in _load("q02-shell-layer/verified-d14")["renders"]:
        args = dict(row, family="shell", quantity="von_mises", view="isometric", averaging="none")
        yield "layer", row["render_job"], row["native_plot_job"], row["image_sha256"], row, args, row["version"], _limits(row)
    movie = _load("q09-field-movie/von-mises-d68")
    for build in movie["verified_builds"]:
        for row in build["static"] + [f for video in build["videos"] for f in video["frames"]]:
            args = dict(movie["request"], stored_point=row["point"], zoom=1.0)
            yield "movie", row["job"], row["render"], row["png"], row, args, build["version"], _limits(row)

    for row in _load("q02-part-fields/receipts-96193f8e7518")["rows"]:
        args = row["request"]
        if "render" not in row["jobs"]:
            assert row["state"] == 1 and row["status"] == "failed" and args["quantity"] == "thickness"
            continue
        if row["status"] == "failed":
            assert args["quantity"] == "disp_magnitude" and "extrema" not in row
            bounds = proof["diagnostic_limits"][str(args["part_id"])]
            png = row["diagnostic_png_sha256"]
        else:
            bounds, png = _limits(row), row["hashes"]["fringe.png"]
        yield "part", row["job_id"], row["jobs"]["render"], png, row, args, row["file_version"], bounds


def _captures(proof):
    seen = set()
    modes = Counter()
    groups = defaultdict(list)
    for group, job, render, png, row, args, version, limits in _observations(proof):
        assert job != render and seen.isdisjoint({job, render})
        seen.update([job, render])
        modes[args["averaging"]] += 1
        scl, commands = _program(args, row["state"], row["time"], limits, version == "4.14.0.1")
        if group in ("matrix", "eps"):
            assert sha(scl.encode()) == row["program_sha256"]
        groups[group].append([job, render, png, sha(scl.encode()), sha(commands.encode())])
    assert modes == {"none": 216, "minmax": 8, "nodal": 4}
    return groups


def test_original_commands_and_png_receipts_match_all_seven_archives():
    data = PROOF.read_bytes().replace(b"\r\n", b"\n")
    assert sha(data) == "a713205c0649d32d8cb7b05516a2d8b0cbda59f3f130a2e04d6d59b0ef1767c8"
    proof = json.loads(data)
    assert proof["head"] == AFTER and proof["native_executed"] is proof["solver_executed"] is False
    for name, expected in MEASURED.items():
        assert_archive_module(PACKAGE / name, expected)
    groups = _captures(proof)
    assert groups.keys() == proof["groups"].keys()
    assert {g: len(rows) for g, rows in groups.items()} == {
        "auto": 20, "eps": 2, "layer": 8, "matrix": 105, "movie": 35, "part": 40, "window": 18,
    }
    for group, rows in groups.items():
        assert len(rows) == proof["groups"][group]["images"]
        raw = json.dumps(sorted(rows), separators=(",", ":")).encode()
        assert sha(raw) == proof["groups"][group]["captures_sha256"], group


@pytest.mark.parametrize("change", [{"part_id": 20}, {"zoom": 1.2}, {"zoom": True}, {"view": "right"}, {"family": "solid"}])
def test_old_whole_sheet_program_cannot_certify_a_new_camera_or_selection(change):
    args = dict(family="shell", quantity="stress_y", view="isometric", zoom=1.0, averaging="nodal",
                layer="mid", stored_point=1)
    with pytest.raises(AssertionError):
        _program(args | change, 40, 38.0, [0, 1], False)


def test_projection_module_requires_its_exact_predecessor():
    with pytest.raises(AssertionError):
        assert_archive_module(PACKAGE / "fringe_render.py", MEASURED["fringe_tools.py"])


@pytest.mark.parametrize("name", sorted(MEASURED))
def test_an_extra_statement_invalidates_the_archive(monkeypatch, name):
    original = Path.read_bytes
    target = PACKAGE / name

    def altered(path):
        data = original(path)
        return data + b"\nraise RuntimeError()\n" if path == target else data

    monkeypatch.setattr(Path, "read_bytes", altered)
    with pytest.raises(AssertionError):
        assert_archive_module(target, MEASURED[name])


@pytest.mark.parametrize("marker", [
    b"require(mixed_solid_eps,", b"and builtin == 7", b"low, high = high,",
    b"np.all(rgb[104:120, 19:451] == 255)", b"verify_titles(",
])
def test_window_legacy_reader_rejects_an_unmeasured_label_or_guard_edit(monkeypatch, marker):
    target = PACKAGE / "fringe_window_image.py"
    measured = "7b33a59aee47f671ff7a197525422170e316c378caf7ba8adca911b6ab76e9cd"
    assert_archive_module(target, measured)
    with pytest.raises(AssertionError):
        assert_archive_module(target, MEASURED["fringe_tools.py"])
    original = Path.read_bytes
    assert original(target).count(marker) == 1

    def altered(path):
        data = original(path)
        return data.replace(marker, marker + b" ") if path == target else data

    monkeypatch.setattr(Path, "read_bytes", altered)
    with pytest.raises(AssertionError):
        assert_archive_module(target, measured)
