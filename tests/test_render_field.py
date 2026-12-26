"""Require independent caption and image checks before delivering a headless plot."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from examples.workflows import render_field as cli


@pytest.mark.parametrize("family,quantity,args,expected", [
    ("shell", "stress_y", dict(layer="mid", stored_point=1), ("scalar", "minmax")),
    ("shell", "stress_y", dict(layer="inner", stored_point=3, averaging="nodal"), ("scalar", "nodal")),
    ("solid", "von_mises", {}, ("scalar", "none")),
    ("shell", "thickness", dict(part_id=3000), ("thickness", "none")),
    ("node", "velo_z", dict(part_id=3000), ("node", "none")),
])
def test_supported_routes(family, quantity, args, expected):
    plan = cli.route(family, quantity, **args)
    assert (plan["channel"], plan.get("averaging", "none")) == expected


@pytest.mark.parametrize("family,quantity,args", [
    ("shell", "stress_x", dict(layer="mid")),
    ("shell", "stress_x", dict(layer="mid", stored_point=True)),
    ("shell", "stress_y", dict(layer="mid", stored_point=1, view="right")),
    ("shell", "stress_y", dict(layer="mid", stored_point=1, part_id=9, averaging="minmax")),
    ("node", "disp_z", dict(part_id=True)),
    ("node", "velo_z", dict(part_id=1, averaging="minmax")),
    ("shell", "disp_z", dict(part_id=2)),
    ("solid", "von_mises", dict(averaging="nodal")),
    ("solid", "von_mises", dict(zoom=float("nan"))),
    ("solid", "thickness", dict(part_id=1)),
    ("shell", "thickness", dict(part_id=1, layer="mid")),
    ("node", "thickness", dict(part_id=1)),
])
def test_invalid_options_do_not_start_a_job(monkeypatch, family, quantity, args, tmp_path):
    gate = Mock(side_effect=AssertionError("Must fail before input access"))
    monkeypatch.setattr(cli, "select_time", gate)
    with pytest.raises(ValueError):
        cli.run(tmp_path, tmp_path, tmp_path, state=1, family=family, quantity=quantity, **args)
    gate.assert_not_called()


def test_matching_only_on_an_ordered_axis():
    match = cli.solid_fringe.nearest_frame
    assert match([0., 1., 2.], 1.5) == (2, 1.)
    for times in ([], [0., 1., 1.], [0., 2., 1.], [0., float("inf")], [0., .5]):
        with pytest.raises(ValueError):
            match(times, 1.)


@pytest.mark.parametrize("state,time", [(None, None), (0, None), (True, None), (1, .25), (None, float("nan"))])
def test_ambiguous_or_invalid_frame(state, time, tmp_path):
    with pytest.raises(ValueError):
        cli.select_time(tmp_path, state, time)


@pytest.mark.parametrize("invalid", ["title", "file", "state", "mode", "input", None])
def test_only_verified_product_can_be_delivered(tmp_path, monkeypatch, invalid):
    folder = tmp_path / "work/jobs" / ("a"*32)
    folder.mkdir(parents=True)
    png = folder / "fringe.png"
    png.write_bytes(b"test")
    summary = dict(status="succeeded", quantity="stress_y", family="shell", state=2, time=1.,
                   part_id=None, units="as_stored", layer="mid", stored_point=1, averaging="minmax",
                   display={"status": "succeeded", "observed": "minmax"},
                   family_sha256="f"*64, jobs={"render": folder.name}, max_abs_error=0, zoom=1., scope="approx")
    if invalid == "mode":
        summary["display"]["observed"] = "none"
    if invalid == "state":
        summary["state"] += 1
    (tmp_path / "summary.json").write_text(json.dumps(summary), encoding="utf8")
    verify = Mock(side_effect=ValueError("input") if invalid == "input" else None)
    monkeypatch.setattr(cli, "select_time", lambda *_: (2, 1., SimpleNamespace(verify=verify, records=[{"path": "d3plot", "sha256": "f"*64}])))
    monkeypatch.setattr(cli, "profile", lambda p: {"file_version": "4.13.0.1"})
    monkeypatch.setattr(cli.solid_fringe, "run", lambda *a, **kw: summary)

    def captions(*args):
        if invalid == "title":
            raise ValueError("Wrong model")
        result = dict(family_sha256="f"*64, state=2, quantity="stress_y", png_sha256=cli.digest(png))
        if invalid == "file":
            png.write_bytes(b"replaced")
        return result

    monkeypatch.setattr(cli.fringe_titles, "check", captions)
    kwargs = dict(source=tmp_path, output=tmp_path, native_executable=tmp_path, requested_time=.875,
                  family="shell", quantity="stress_y", stored_point=1, layer="mid")
    delivery = tmp_path / "delivery.json"
    if invalid:
        with pytest.raises(ValueError):
            cli.run(**kwargs)
        assert not delivery.exists()
    else:
        product = cli.run(**kwargs)
        assert product["time_offset"] == .125 and tmp_path / product["image"] == png
        assert json.loads(delivery.read_bytes()) == product and verify.call_count == 2


def test_mapped_layer_mismatch_prevents_native_start(monkeypatch, tmp_path):
    from examples.workflows import layer_evidence

    data = json.loads(layer_evidence.PROOF.read_bytes())
    probe = next(r for r in data["probes"] if r["probe"] == "s5-413")
    snapshot = SimpleNamespace(records=data["datasets"][probe["results"]])
    monkeypatch.setattr(cli, "select_time", lambda *_: (probe["state"], probe["time"], snapshot))
    monkeypatch.setattr(cli, "profile", lambda _: {"file_version": "4.13.0.1"})
    start = Mock(side_effect=AssertionError("Selection should have failed"))
    monkeypatch.setattr(cli.solid_fringe, "run", start)
    with pytest.raises(ValueError, match="Q03 measured outer at stored point 5"):
        cli.run(tmp_path, tmp_path, tmp_path, state=22, family="shell", layer="outer",
                quantity="stress_x", part_id=3000, stored_point=3)
    start.assert_not_called()
