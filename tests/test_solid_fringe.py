"""Q02 and Q04. Check physical membership separately from native visibility."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from examples.workflows import solid_fringe as client

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/q02-solid-fringe"


def test_selection_and_visibility_have_to_agree():
    scl, program = client.make_program(102, 5.0, 10, 0.1, 1.0, "isometric")
    assert "pid==10" in scl and '"current_state")!=102' in scl
    assert program.splitlines()[:4] == ["state 102", "m 10", "isometric x", "ac"]
    assert program.index("range avgfrng none") < program.index("print png")
    scl, program = client.make_program(16, 70.0, None, 0.1, 1.0, "right")
    assert "pid==" not in scl and "if(()" not in scl
    assert program.splitlines()[:3] == ["state 16", "right", "ac"]
    for bad in (0, True, -1, "1\nexit"):
        with pytest.raises(ValueError):
            client.make_program(1, 1.0, bad, 0.1, 1.0, "isometric")


def test_part_identity_and_native_time_are_required():
    overview = SimpleNamespace(operation="result_info", status="succeeded", error=None,
                               checks=[SimpleNamespace(name="backends_agree", status="passed")],
                               data=dict(times=[0., 1.], states=2, state_index_base=1,
                                         part_id_scope="stored_user_ids", parts=[dict(id=3)]))
    assert client.time_at(overview, 2, 3) == 1
    for state, part_id in [(0, None), (3, None), (True, 3), (1, 1), (1, False)]:
        with pytest.raises(ValueError):
            client.time_at(overview, state, part_id)
    overview.data["part_id_scope"] = "unconfirmed_title_ids"
    with pytest.raises(ValueError):
        client.time_at(overview, 2, 3)
    overview.status = "partial"
    overview.checks.append(SimpleNamespace(name="part_identity", status="missing"))
    assert client.time_at(overview, 2, None) == 1
    overview.checks[0].status = "failed"
    with pytest.raises(ValueError):
        client.time_at(overview, 2, None)


def test_visibility_does_not_imply_physical_validity():
    population = {10: 0., 20: None, 30: 3., 40: None}
    live = {10: 0., 30: 3.}
    client.check_population(live, population)
    with pytest.raises(ValueError):
        client.check_population({20: 0., 30: 3.}, population)
    rows = [[1, 0., eid, 1, value or 0.] for eid, value in population.items()]
    for known in (rows, rows[::2], rows[::-1]):
        assert client.compare_rows(known, population) == (live, 0.)
    # Even identical extrema do not admit an incomplete live set or some deleted IDs.
    for bad in (rows[:3], rows[1:], rows + rows[:1], rows + [[1, 0., 42, 1, 3.]],
                rows[:2] + [[1, 0., 30, 1, 2.99]] + rows[-1:]):
        with pytest.raises(ValueError):
            client.compare_rows(bad, population)


def test_reader_requires_stored_flags_and_matches_every_csv_row(tmp_path):
    data = dict(family="solid", quantity="von_mises", units="as_stored", state=2, time=0.5,
                mask="alive", mask_policy=dict(deletion_status="stored"), part_ids=None,
                sampling=dict(kind="mean_stored_points", count=1), row_count=2, element_count=3,
                excluded_by_mask=1, ids=[1, 5], values=[1., 2.], alive=[True, True])
    path = tmp_path / "field.csv"
    path.write_text("id,value,alive\n1,1,1\n5,2,1\n")
    assert client.reader_values(data, path, 2, .5, None, "alive") == {1: 1., 5: 2.}
    for change in (dict(state=1), dict(time=.4), dict(ids=[1, 1]), dict(values=[1., 2.01]),
                   dict(element_count=4), dict(alive=[True, False]), dict(mask="all"), dict(part_ids=[10]),
                   dict(mask_policy=dict(deletion_status="unknown")),
                   dict(sampling=dict(kind="mean_stored_points", count=2))):
        with pytest.raises(ValueError):
            client.reader_values(data | change, path, 2, .5, None, "alive")


def test_reject_changed_or_foreign_artifact(tmp_path):
    directory = tmp_path / "jobs" / ("f"*32)
    directory.mkdir(parents=True)
    path = directory / "expected.csv"
    path.write_bytes(b"ABC")
    artifact = SimpleNamespace(path=str(path), kind="csv", size_bytes=3, verification="verified",
                               sha256=hashlib.sha256(b"ABC").hexdigest())
    job = SimpleNamespace(job_id=directory.name, operation="test", status="succeeded", error=None,
                          artifacts=[artifact])
    expected = {"expected.csv": "csv"}
    assert client.artifact_paths(job, tmp_path, expected) == {path.name: path}
    with pytest.raises(ValueError):
        client.artifact_paths(job, directory, expected)
    path.write_bytes(b"BAD")
    with pytest.raises(ValueError):
        client.artifact_paths(job, tmp_path, expected)


def test_real_readbacks_preserve_case_identity_and_wrong_visibility_control():
    report = json.loads((EVIDENCE / "checks.json").read_bytes())
    seen = set()
    for row in report["runs"]:
        source = report["sources"][row["case"]]
        assert source["family_sha256"] == row["family_sha256"]
        key = (row["case"], row["state"], row["file_version"])
        assert key not in seen
        seen.add(key)
        ex = row["extrema"]
        reference = {ex[k]["id"]: ex[k]["value"] for k in ("min", "max")}
        assert not client.compare(row["image"], time=row["time"], values=reference)
        assert row["alive"] == ex["count"] == row["total_in_scope"] - row["deleted"]
        assert row["native_rows"] in (row["alive"], row["total_in_scope"])
        if key[:2] == ("projectile", 16):
            assert row["alive"] == 5050 and row["deleted"] == 614 and row["native_rows"] == 5664
        if key[:2] == ("bolt", 102):
            assert row["part_id"] == 10
            assert client.compare(report["wrong_visibility"]["image"], time=row["time"],
                                  values=reference) == ["min", "min_id"]
    for i in range(10, 14):
        for name, state in (("bolt", 102), ("ansys-solid", 22), ("projectile", 16)):
            assert (name, state, f"4.{i}.0.1") in seen


def test_adjacent_projectile_states_need_time_even_with_equal_extrema():
    report = json.loads((EVIDENCE / "checks.json").read_bytes())
    pair = {r["state"]: r for r in report["runs"]
            if r["case"] == "projectile" and r["file_version"] == "4.13.0.1"}
    before, after = pair[15], pair[16]
    assert before["image"]["ticks"] == after["image"]["ticks"]
    ex = after["extrema"]
    values = {ex[k]["id"]: ex[k]["value"] for k in ("min", "max")}
    assert client.compare(before["image"], time=after["time"], values=values) == ["time"]


@pytest.mark.parametrize("component,reader", [
    ("stress_x", "sxx"), ("stress_y", "syy"), ("stress_z", "szz"),
    ("stress_xy", "sxy"), ("stress_yz", "syz"), ("stress_zx", "szx"),
    ("effective_plastic_strain", "effective_plastic_strain"),
    ("mean_stress", "mean_stress"), ("pressure", "pressure"), ("von_mises", "von_mises"),
])
def test_channel_keeps_native_name_and_matching_reader_column(component, reader):
    assert client.READERS[component] == reader
    bounds = (0, 1) if component == "von_mises" else (-7, 1)
    scl, program = client.make_program(3, 1., None, *bounds, "right", quantity=component)
    assert f"range userdef {bounds[0]} 1;" in program
    assert f"state,time,entity_id,part_id,{component}\\n" in scl
    if component in ("mean_stress", "pressure"):
        for axis in "xyz":
            assert f'SCLGetDataCenterFloatArray("stress_{axis}",SOLID,0,' in scl
        assert ("v[j]=-(" in scl) == (component == "pressure")
    else:
        assert f'SCLGetDataCenterFloatArray("{component}",SOLID,0,' in scl


@pytest.mark.parametrize("part_id", [None, 3000])
@pytest.mark.parametrize("layer", ["inner", "mid", "outer"])
def test_shell_point_and_native_layer_are_explicit_and_independent(layer, part_id):
    scl, program = client.make_program(7, 0.25, part_id, -1, 2, "right",
                                       family="shell", stored_point=3, layer=layer, quantity="stress_xy")
    assert f'SCLGetDataCenterFloatArray("stress_xy",SHELL,{layer.upper()},&v)' in scl
    assert "SCLFringeDCToModel(SHELL,0,n,v,7," in scl
    assert "SCLCheckIfElementisActiveI(j,SHELL)" in scl
    assert "if(()" not in scl and "SOLID" not in scl
    assert ("pid==3000" in scl) == ("m 3000" in program) == (part_id is not None)


@pytest.mark.parametrize("args", [
    {"family": "beam"}, {"quantity": "sxx"}, {"layer": "mid"}, {"stored_point": 1},
    {"family": "shell"}, {"family": "shell", "stored_point": 1},
    {"family": "shell", "stored_point": 1, "layer": "outer\nexit"},
    {"family": "shell", "stored_point": 1, "layer": "1"},
    {"family": "shell", "layer": "mid"}, {"family": "shell", "layer": "mid", "stored_point": 0},
    {"family": "shell", "layer": "inner", "stored_point": True},
])
def test_invalid_sampling_rejected_before_touching_a_model(args):
    with pytest.raises(ValueError):
        client.run(None, 2, None, None, **args)


def test_no_part_requires_exactly_the_known_visibility_loop(monkeypatch):
    from ls_prepost_mcp import fringe_validation

    generator = fringe_validation.field_fringe_script
    for changed in ("extra check", "twice", "wrong family"):
        def modified(*args, **kwargs):
            scl = generator(*args, **kwargs)
            if changed == "extra check":
                return scl.replace("if(()", "if(part_active && ()")
            if changed == "twice":
                return scl + scl
            return scl.replace("j,SOLID))mask", "j,SHELL))mask")
        monkeypatch.setattr(fringe_validation, "field_fringe_script", modified)
        with pytest.raises(ValueError, match="selection code"):
            client.make_program(1, 0., None, 0., 1., "right")


def test_shell_csv_checks_stored_slot_and_native_check_is_per_user_id(tmp_path):
    data = dict(family="shell", quantity="sxy", units="as_stored", state=7, time=0.25,
                mask="alive", mask_policy=dict(deletion_status="stored"), part_ids=[3000],
                sampling=dict(kind="stored_point", count=5, index=2), row_count=3, element_count=3,
                excluded_by_mask=0, ids=[17, 19, 22], values=[-2., -0.3, 4.], alive=[True]*3)
    path = tmp_path / "shell_sxy_state_7.csv"
    path.write_text("id,value,alive\n17,-2,1\n19,-0.3,1\n22,4,1\n", encoding="utf8")
    selection = dict(family="shell", quantity="stress_xy", stored_point=2, layer="inner")
    args = (path, 7, .25, [3000], "alive")
    live = client.reader_values(data, *args, **selection)
    client.check_population(live, live, "stress_xy")
    with pytest.raises(ValueError):
        client.check_population(live, live)
    for change in (dict(quantity="syz"), dict(family="solid"),
                   dict(sampling=dict(kind="stored_point", count=1, index=2)),
                   dict(sampling=dict(kind="stored_point", count=5, index=1)),
                   dict(sampling=dict(kind="mean_stored_points", count=5, index=2))):
        with pytest.raises(ValueError):
            client.reader_values(data | change, *args, **selection)
    rows = [[7, .25, uid, 3000, value] for uid, value in live.items()]
    assert client.compare_rows(rows[::-1], live) == (live, 0.)
    # Another sample can share both extrema and all IDs while failing inside the field.
    rows[1][-1] = .3
    with pytest.raises(ValueError, match="element 19"):
        client.compare_rows(rows, live)



def test_framing_is_explicit_and_keeps_the_state_and_part():
    for view in ("top", "front", "isometric-fit"):
        _, commands = client.make_program(22, 1., 3000, -1, 2, view)
        camera = ["isometric x", "ac", "zoom 1.0"] if view == "isometric-fit" else [view, "ac"]
        assert commands.splitlines()[:2 + len(camera)] == ["state 22", "m 3000", *camera]
    with pytest.raises(ValueError, match="camera"):
        client.make_program(22, 1., 3000, -1, 2, "top\nexit")


def test_time_match_uses_the_real_axis_without_extrapolation():
    info = SimpleNamespace(operation="result_info", status="succeeded", error=None,
                           checks=[SimpleNamespace(name="backends_agree", status="passed")],
                           data=dict(times=[0., .25, 1., 3.], states=4, state_index_base=1))
    assert client.resolve_frame(info, 3, None, None) == (3, 1.)
    for t, expected in [(0., 1), (.24, 2), (.25, 2), (1.1, 3), (2., 3), (2.1, 4), (3., 4)]:
        assert client.resolve_frame(info, None, t, None) == (expected, info.data["times"][expected-1])
    for state, t in [(2, .1), (None, None), (None, float("nan")), (None, True),
                     (None, -.1), (None, 3.1)]:
        with pytest.raises(ValueError):
            client.resolve_frame(info, state, t, None)
    for values in ([0., 0., 1., 3.], [0., 1., .25, 3.], [0., float("nan"), 1., 3.]):
        info.data["times"] = values
        with pytest.raises(ValueError, match="time axis"):
            client.resolve_frame(info, None, 1., None)


def test_explicit_zoom_is_numeric_and_unambiguous():
    _, commands = client.make_program(22, 1., 3000, -1, 2, "isometric", zoom=1.2)
    assert commands.splitlines()[2:5] == ["isometric x", "ac", "zoom 1.2"]
    for value in (0., 11, float("nan"), "1.0", True):
        with pytest.raises(ValueError, match="zoom"):
            client.make_program(22, 1., 3000, -1, 2, "isometric", zoom=value)
    with pytest.raises(ValueError, match="zoom"):
        client.make_program(22, 1., 3000, -1, 2, "isometric-fit", zoom=1.2)
