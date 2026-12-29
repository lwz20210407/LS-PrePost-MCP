"""G01 on an asymmetric two-part flattened deck, independent of any GUI session."""
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service

CUBES = """*KEYWORD
*TITLE
Two independent solids, left PID 1 and right PID 3
*NODE
1,-1.5,-5.5,1.5
2,-1.5,-2.5,1.5
3,1.5,-2.5,1.5
4,1.5,-5.5,1.5
5,-1.5,-5.5,-1.5
6,-1.5,-2.5,-1.5
7,1.5,-2.5,-1.5
8,1.5,-5.5,-1.5
9,-1,2,1
10,-1,4,1
11,1,4,1
12,1,2,1
13,-1,2,-1
14,-1,4,-1
15,1,4,-1
16,1,2,-1
*ELEMENT_SOLID
1,1,1,2,3,4,5,6,7,8
2,3,9,10,11,12,13,14,15,16
*PART
Left cube
1,1,1
*PART
Right cube
3,1,1
*SECTION_SOLID
1,1
*MAT_ELASTIC
1,7.85E-9,210000,0.3
*SET_PART_LIST
17
3
*END
"""
RIGHT = dict(entity_type="part", predicate=dict(kind="parts", ids=[3]))


@pytest.fixture
def batch(tmp_path, monkeypatch):
    model = tmp_path / "solids.k"
    model.write_text(CUBES, encoding="ascii")
    monkeypatch.setattr(Service, "execute_native_program", lambda *a, **kw: pytest.fail("native dispatch"))
    return Service(Settings(tmp_path)), dict(model=str(model), view="front", projection="parallel")


@pytest.mark.parametrize("predicate", [
    dict(kind="parts", ids=[3]), dict(kind="ids", ids=[3]),
    dict(kind="sets", set_type="part", ids=[17]),
    dict(kind="boolean", operator="difference", operands=[dict(kind="all"), dict(kind="ids", ids=[1])]),
])
def test_part_selector_composes_a_single_fit_and_replays_the_same_model(batch, predicate):
    service, args = batch
    result = service.set_view(**args, fit=True, center_on=dict(entity_type="part", predicate=predicate),
                              save_preset_name="part3")
    job = JobResult.model_validate(result)
    assert job.status == "unverified" and job.stage == "preparation"
    data = result["data"]
    assert data["commands"] == ["front", "parallel", "m 3", "ac", "pall", "zoom 1"]
    assert data["content_dependent"] and data["center_part_ids"] == [3]
    assert data["native_camera_readback"] is False
    assert not data["execution"]["native_started"]
    restored = service.set_view(model=args["model"], restore_preset_name="part3")
    assert restored["data"]["commands"] == data["commands"]
    assert restored["data"]["request"] == data["request"]
    model = Path(args["model"])
    model.write_text(CUBES.replace("Right cube", "New title"), encoding="ascii")
    with pytest.raises(ValueError, match="different model"):
        service.set_view(model=str(model), restore_preset_name="part3")


@pytest.mark.parametrize("predicate", [
    dict(kind="ids", ids=[2]), dict(kind="none"), dict(kind="parts", ids=[1, 3, 5]),
    dict(kind="sets", set_type="part", ids=[99]),
])
def test_invalid_part_never_prepares_program(batch, monkeypatch, predicate):
    service, args = batch
    monkeypatch.setattr(Service, "prepare_native_program", lambda *a, **kw: pytest.fail("program written"))
    with pytest.raises(ValueError):
        service.set_view(**args, center_on=dict(entity_type="part", predicate=predicate), execute=True)


@pytest.mark.parametrize("change", [
    dict(file_type="d3plot"), dict(projection="perspective"),
    dict(center_on=dict(entity_type="node", predicate=dict(kind="ids", ids=[1]))),
    dict(center_on=dict(RIGHT, configuration="deformed", state=1)),
])
def test_unsupported_context_never_approximates_selector(batch, change):
    service, args = batch
    result = service.set_view(**{**args, "center_on": RIGHT, **change}, execute=True)
    assert result["status"] == "failed" and result["error"]["type"] == "unsupported"


@pytest.mark.parametrize("replace", [
    ("*END", "*INCLUDE\nmissing.k\n*END"),
    ("2,3,9,10", "2,1,9,10"),
    ("*SET_PART_LIST\n17\n3", "*SET_PART_LIST\n17\n4"),
])
def test_rejects_includes_empty_parts_and_dangling_set_members(batch, replace):
    service, args = batch
    changed = CUBES.replace(*replace)
    assert changed != CUBES
    Path(args["model"]).write_text(changed, encoding="ascii")
    with pytest.raises(ValueError):
        service.set_view(**args, center_on=dict(entity_type="part",
                                                predicate=dict(kind="sets", set_type="part", ids=[17])))


def test_selected_part_fit_preserves_rotation_and_absolute_zoom_order(batch):
    service, args = batch
    result = service.set_view(**args, rotation_xyz_degrees=[0, 0, 30], zoom_scale=2.0, center_on=RIGHT)
    data = result["data"]
    assert data["commands"] == ["front", "parallel", "rotang 30", "rz", "m 3", "ac", "pall", "zoom 2"]
    assert data["content_dependent"] and not data["request"]["fit"]


def test_replay_re_resolves_parts_before_accepting_an_inconsistent_preset(batch):
    import hashlib
    import json

    from ls_prepost_mcp.view_state import canonical

    service, args = batch
    result = service.set_view(**args, center_on=RIGHT, save_preset_name="right")
    path = Path(result["data"]["saved_preset"]["path"])
    body = json.loads(path.read_bytes())
    body.pop("payload_sha256")
    body["center_part_ids"] = [1]
    body["commands"][2] = "m 1"
    body["payload_sha256"] = hashlib.sha256(canonical(body).encode()).hexdigest()
    path.write_text(canonical(body), encoding="utf8")
    with pytest.raises(ValueError, match="part IDs"):
        service.set_view(model=args["model"], restore_preset_name="right", execute=True)


def test_batch_preset_rejects_same_size_different_large_build(batch, monkeypatch, tmp_path):
    import os

    service, args = batch
    binary = tmp_path / "large.bin"
    with binary.open("wb") as stream:
        stream.seek(64 * 1024 * 1024)
        stream.write(b"A")
    before = binary.stat()
    monkeypatch.setattr(Settings, "native_executable", lambda self: binary)
    service.set_view(**args, center_on=RIGHT, save_preset_name="buildA")
    with binary.open("r+b") as stream:
        stream.seek(-1, os.SEEK_END)
        stream.write(b"B")
    os.utime(binary, ns=(before.st_atime_ns, before.st_mtime_ns))
    with pytest.raises(ValueError, match="different model, session or build"):
        service.set_view(model=args["model"], restore_preset_name="buildA")


@pytest.mark.parametrize("rotation", [None, [90., 0., 0.]])
def test_wide_parallel_fit_records_an_absolute_scale_and_replays_it(batch, rotation):
    service, args = batch
    saved = service.set_view(**args, fit=True, rotation_xyz_degrees=rotation, save_preset_name="wide")
    expected = ["front", "parallel"] + (["rotang 90", "rx"] if rotation else []) + ["ac", "zoom 1"]
    assert saved["data"]["commands"] == expected
    assert saved["data"]["request"]["zoom_scale"] == 1.
    replay = service.set_view(model=args["model"], restore_preset_name="wide")
    assert replay["data"]["commands"] == expected
    assert saved["data"]["execution"]["prepared_sha256"] == replay["data"]["execution"]["prepared_sha256"]


@pytest.mark.parametrize("view", ["front", "isometric"])
def test_perspective_batch_fit_records_the_explicit_scale_and_preserves_presets(batch, view):
    service, args = batch
    saved = service.set_view(model=args["model"], view=view, projection="perspective",
                             fit=True, save_preset_name="persp")
    assert saved["data"]["request"]["zoom_scale"] == 1.0
    expected = ["isometric x" if view == "isometric" else view, "perspective", "ac", "zoom 1"]
    assert saved["data"]["commands"] == expected
    replay = service.set_view(model=args["model"], restore_preset_name="persp")
    assert replay["data"]["commands"] == expected
    assert saved["data"]["execution"]["prepared_sha256"] == replay["data"]["execution"]["prepared_sha256"]


def test_original_parallel_preset_replays_without_injecting_a_new_scale(batch, monkeypatch):
    _check_original_fit(batch, monkeypatch, "parallel")


def test_original_perspective_preset_replays_without_injecting_a_new_scale(batch, monkeypatch):
    _check_original_fit(batch, monkeypatch, "perspective")


def _check_original_fit(batch, monkeypatch, projection):
    import hashlib

    from ls_prepost_mcp.view_state import PresetBinding, ViewRequest, save_preset

    service, args = batch

    def offline(settings):
        raise ValueError("No binary for this preparation")

    monkeypatch.setattr(Settings, "native_executable", offline)
    model = Path(args["model"])
    request = ViewRequest(view="front", projection=projection, fit=True)
    binding = PresetBinding(context="batch", model_kind="keyword",
                            model_sha256=hashlib.sha256(model.read_bytes()).hexdigest())
    path, _ = save_preset(service._view_presets(), "legacy", request, binding, "2026-11-01T00:00:00Z")
    before = path.read_bytes()
    replay = service.set_view(model=str(model), restore_preset_name="legacy")
    assert replay["data"]["commands"] == ["front", projection, "ac"]
    assert path.read_bytes() == before


def test_fit_keeps_explicit_scale_and_pan_and_respects_projection(batch):
    service, args = batch
    for extra, suffix in [
        (dict(fit=True, zoom_scale=.5), ["ac", "zoom 0.5"]),
        (dict(fit=True, pan_xy=[.25, -.5]), ["ac", "zoom 1", "pan 0.25 -0.5"]),
        (dict(fit=False), []),
        (dict(fit=True, projection="perspective"), ["ac", "zoom 1"]),
        (dict(fit=True, projection="perspective", zoom_scale=1.25), ["ac", "zoom 1.25"]),
        (dict(fit=False, projection="perspective"), []),
    ]:
        updated = {**args, **extra}
        reply = service.set_view(**updated)
        assert reply["data"]["commands"] == ["front", updated["projection"], *suffix]


@pytest.mark.native
def test_parallel_fit_keeps_both_distant_parts_inside_the_print_frame(pytestconfig, tmp_path):
    import os

    import numpy as np
    from PIL import Image

    from ls_prepost_mcp.view_state import compare_png_pixels

    executable = pytestconfig.getoption("--native-executable")
    if not pytestconfig.getoption("--run-native") or os.name != "nt" or not executable:
        pytest.skip("G01 requires an opted-in Windows LS-PrePost batch executable")
    model = tmp_path / "wide.k"
    model.write_text(CUBES, encoding="ascii")
    service = Service(Settings(tmp_path, Path(executable), (), 120))
    kwargs = dict(model=str(model), execute=True)
    saved = service.set_view(**kwargs, view="front", projection="parallel", fit=True, save_preset_name="wide")
    replay = service.set_view(**kwargs, restore_preset_name="wide")
    assert saved["status"] == replay["status"] == "succeeded"
    assert saved["job_id"] != replay["job_id"]
    first, second = (r["artifacts"][0]["path"] for r in (saved, replay))
    assert compare_png_pixels(first, second)["identical"]
    with Image.open(first) as im:
        rgb = np.asarray(im.convert("RGB"))
    height, width = rgb.shape[:2]
    # The front view puts positive Y on the left. A 9.5-unit span contains
    # two square faces of side 2 and 3, separated by 4.5 units of free space.
    faces = []
    for col in (width // 4, 3 * width // 4):
        face = rgb[height // 2, col]
        assert np.ptp(face) > 48
        y, x = np.nonzero(np.all(rgb == face, axis=2))
        x0, y0, x1, y1 = map(int, (x.min(), y.min(), x.max(), y.max()))
        assert 0 < x0 < x1 < width - 1 and 0 < y0 < y1 < height - 1
        assert abs(y0 + y1 + 1 - height) <= 2 and abs(x1 - x0 - y1 + y0) <= 2
        assert len(x) == (x1 - x0 + 1) * (y1 - y0 + 1)
        faces.append((x0, x1))
    (left, a), (b, right) = faces
    assert left < a < b < right and abs(left + right + 1 - width) <= 2
    unit = (right - left + 1) / 9.5
    for pixels, expected in ((a - left + 1, 2), (b - a - 1, 4.5), (right - b + 1, 3)):
        assert abs(pixels - unit * expected) <= 2


@pytest.mark.native
def test_part3_is_centered_and_replayed_pixel_exactly(pytestconfig, tmp_path):
    import os

    import numpy as np
    from PIL import Image

    from ls_prepost_mcp.view_state import compare_png_pixels

    executable = pytestconfig.getoption("--native-executable")
    if not pytestconfig.getoption("--run-native") or os.name != "nt" or not executable:
        pytest.skip("G01 requires an opted-in Windows LS-PrePost batch executable")
    model = tmp_path / "solids.k"
    # Fit normalizes each selection independently. Give the targets different
    # silhouettes so that choosing the wrong part cannot pass by matching size.
    rows = CUBES.splitlines()
    for index in range(12, 20):
        node, x, y, z = rows[index].split(",")
        assert 9 <= int(node) <= 16
        rows[index] = ",".join([node, x, y, str(1.5 * float(z))])
    model.write_text("\n".join(rows).replace("Right cube", "Right prism") + "\n", encoding="ascii")
    service = Service(Settings(tmp_path, Path(executable), (), 120))
    args = dict(model=str(model), execute=True)
    camera = dict(view="front", projection="parallel", zoom_scale=2.0)
    saved = service.set_view(**args, **camera, center_on=RIGHT, save_preset_name="right")
    other = service.set_view(**args, **camera, center_on=dict(entity_type="part", predicate=dict(kind="ids", ids=[1])))
    replay = service.set_view(**args, restore_preset_name="right")
    runs = [saved, other, replay]
    assert all(r["status"] == "succeeded" for r in runs), [r.get("error") for r in runs]
    assert len({r["job_id"] for r in runs}) == 3
    selected, left, restored = [r["artifacts"][0]["path"] for r in runs]
    assert compare_png_pixels(selected, restored)["identical"]
    assert not compare_png_pixels(selected, left)["identical"]
    # Test the entire uniformly shaded face. 4.10 can use a colored gradient
    # background, so chroma alone cannot distinguish the face from empty space.
    colors = []
    for path, (dy, dz) in ((selected, (2, 3)), (left, (3, 3))):
        with Image.open(path) as im:
            rgb = np.asarray(im.convert("RGB"))
        height, width = rgb.shape[:2]
        face = rgb[height // 2, width // 2]
        assert np.ptp(face) > 48
        colors.append(tuple(face))
        mask = np.all(rgb == face, axis=2)
        y, x = np.nonzero(mask)
        assert len(y) > 0.05 * height * width
        assert 0 < x.min() < x.max() < width - 1 and 0 < y.min() < y.max() < height - 1
        assert abs(int(x.max() + x.min()) + 1 - width) <= 2
        assert abs(int(y.max() + y.min()) + 1 - height) <= 2
        w, h = int(x.max() - x.min() + 1), int(y.max() - y.min() + 1)
        assert len(y) == w * h
        assert abs(dz * w - dy * h) <= 6
    assert colors[0] != colors[1]
