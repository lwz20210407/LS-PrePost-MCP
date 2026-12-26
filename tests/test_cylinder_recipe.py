"""Cylinder geometry, recording admission and synthetic stdio previews. No native process."""

import asyncio
import io
import json
import math
import tarfile

import numpy as np
import pytest

from examples.workflows import cylinder_recipe as user
from examples.workflows.record_to_recipe import COMPLETE_SHA256
from ls_prepost_mcp.engine import BatchEngine


def fixture():
    # Deliberately non-native stand-in operations. Never pass the stand-ins to an executable.
    code = b'$ synthetic\n$ test\nreset_fixture\nopenc command "para01.cfile" nodialog\nselect_fixture\nclear_fixture\ncells &radius &c_length &elerad &elelength\naccept_fixture\nac\nwrite_fixture\n\n'
    params = b"".join(
        f"parameter {key} {user.DEFAULTS[alias]}\n".encode() for alias, key in user.KEYS.items()
    )
    return code, params


def recording():
    return (
        b"$ test\nnew\nreset_fixture\nopenc\n"
        + fixture()[1]
        + b'select_fixture\nclear_fixture\ncells 75.0 200.0 190 80\naccept_fixture\nac\nwrite_fixture\nrunscript "complete.scl"\nexit\n'
    )


def fake_archive(tmp_path, monkeypatch):
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    file = tmp_path / "course.tar.gz"
    with tarfile.open(file, "w:gz") as archive:
        for name, entry in zip(user.FILES, fixture(), strict=True):
            monkeypatch.setitem(user.FILES, name, user.sha(entry))
            member = tarfile.TarInfo(name)
            member.size = len(entry)
            archive.addfile(member, io.BytesIO(entry))
        # No unrelated archive members can be materialized on disk.
        archive.addfile(tarfile.TarInfo("../never-written"))
    file.write_bytes(file.read_bytes().ljust(10986, b"\x00"))
    monkeypatch.setattr(user, "ARCHIVE", user.digest(file))
    return file


@pytest.mark.parametrize(
    "kwargs",
    [
        {"radius": True},
        {"radius": 0},
        {"length": -1},
        {"length": float("nan")},
        {"length": float("inf")},
        {"radius": "75"},
        {"around": True},
        {"along": 0},
        {"around": 2},
        {"along": 3.0},
        {"around": 4097},
        {"around": 400, "along": 251},
        {"length": 1e8},
    ],
)
def test_bounds(kwargs):
    with pytest.raises(ValueError):
        user.settings(**kwargs)


def test_source_and_dependency_are_pinned(tmp_path, monkeypatch):
    file = fake_archive(tmp_path, monkeypatch)
    original, params = user.inputs(file)
    assert not (tmp_path.parent / "never-written").exists()
    assert user.bind(params, user.DEFAULTS) == params
    expected = user.settings(radius=67.5, along=10)
    changed = user.bind(params, expected)
    assert changed == params.replace(b"75.0", b"67.5").replace(b" 80\n", b" 10\n")
    with pytest.raises(ValueError):
        user.bind(params + b"\n", expected)
    assert user.recipe(original, expected, True) == original.decode().replace("\nac\n", "\n")
    with pytest.raises(ValueError):
        user.recipe(original + b"exit\n", expected, False)
    file.write_bytes(file.read_bytes()[:-1] + b"1")
    with pytest.raises(ValueError, match="Archive"):
        user.inputs(file)


def test_expansion_recovered_and_only_view_noise_dropped():
    data = recording().replace(b"\nac\n", b"\nfront\nac\ntop\n")
    report = user.classify(data, fixture()[0], True)
    assert report["status"] == "recognized" and report["defaults"] == user.DEFAULTS
    assert report["classification"].count("view") == 3
    assert not report["unverified"]
    refused = user.classify(data, fixture()[0], False)
    assert refused["status"] == "needs_review" and len(refused["unverified"]) == 1


@pytest.mark.parametrize(
    "change",
    [
        (b"reset_fixture", b"open keyword extra.k"),
        (b"openc\n", b"openc command other.cfile\n"),
        (b"cells 75.0", b"cells 70.0"),
        (b"write_fixture", b"write_fixture; exit"),
        (b"parameter radius", b"parameter elsewhere"),
        (b"complete.scl", b"other.scl"),
        (b"\nac\n", b"\nmove 1 2 3\n"),
        (b"accept_fixture", b"accept_fixture\nmore"),
    ],
)
def test_unknown_lines_stop_execution(change):
    data = recording().replace(*change)
    result = user.classify(data, fixture()[0], True)
    assert result["status"] == "needs_review" and result["defaults"] is None and result["unverified"]


def test_no_script_switch_or_output_overwrite(tmp_path, monkeypatch):
    path = fake_archive(tmp_path, monkeypatch)
    unknown = tmp_path / "capture.cfile"
    raw = recording() + b"unrecognized line\n"
    unknown.write_bytes(raw)
    out = tmp_path / "out"
    monkeypatch.setattr(user, "connect", lambda *args: pytest.fail("Unknown recording reached MCP"))
    report = asyncio.run(user.run(path, out, recording=unknown, native_executable=tmp_path / "invalid"))
    assert report["status"] == "needs_review" and not report["executed"]
    assert (out / "recording.txt").read_bytes() == raw and (out / "summary.json").is_file()
    assert not (out / "recipe.json").exists()
    with pytest.raises(ValueError, match="new output"):
        asyncio.run(user.run(path, out))


def shell():
    params = user.settings(2.0, 6.0, 4, 2)
    ids = np.arange(11, 47, 3)
    xyz = np.array(
        [
            [x, 2 * math.cos(q * math.pi / 2), 2 * math.sin(q * math.pi / 2)]
            for x in (0.0, 3.0, 6.0)
            for q in range(4)
        ]
    )
    rings = ids.reshape(3, 4)
    faces = np.array(
        [
            [rings[i, j], rings[i, (j + 1) % 4], rings[i + 1, (j + 1) % 4], rings[i + 1, j]]
            for i in range(2)
            for j in range(4)
        ]
    )
    return params, ids, xyz, np.arange(99, 107), np.ones(8, dtype=int), faces


def test_numbering_independent_geometry():
    p, ids, xyz, elems, parts, faces = shell()
    result = user.validate_mesh(p, ids[::-1], xyz[::-1], elems[::-1], parts, faces[::-1])
    assert result["area"] == pytest.approx(48 * math.sqrt(2))
    assert result["normal"] == "outward" and result["shells"] == 8
    assert result["rings"] == 3 and result["boundary_edges"] == 8
    reversed_result = user.validate_mesh(p, ids, xyz, elems, parts, faces[:, ::-1])
    assert reversed_result["normal"] == "inward"


@pytest.mark.parametrize(
    "fault",
    [
        "radius",
        "reference",
        "missing",
        "duplicate",
        "parts",
        "other_layer",
        "id",
        "element",
        "reversed",
        "twist",
        "crossed",
        "collapsed",
        "seam",
        "nonfinite",
        "doubled",
    ],
)
def test_reject_inconsistent_shell(fault):
    p, ids, xyz, elems, parts, faces = shell()
    if fault == "radius":
        xyz[0, 1] += 0.01
    if fault == "reference":
        xyz[:, 0] += 3
    if fault == "missing":
        faces = faces[:-1]
    if fault == "duplicate":
        faces[0] = faces[5]
    if fault == "parts":
        parts[0] = 9
    if fault == "other_layer":
        faces[0, 2] = ids[9]
    if fault == "id":
        ids[0] = ids[1]
    if fault == "element":
        elems[1] = elems[0]
    if fault == "reversed":
        faces[5] = faces[5, ::-1]
    if fault == "twist":
        xyz[4:, 1:] = np.roll(xyz[4:, 1:], 1, axis=0)
    if fault == "crossed":
        faces[0, [0, 1]] = faces[0, [1, 0]]
    if fault == "collapsed":
        faces[0, 0] = faces[0, 1]
    if fault == "seam":
        faces[3, 1] = 123456
    if fault == "nonfinite":
        xyz[2, 2] = np.nan
    if fault == "doubled":
        xyz[4] = xyz[5]
    with pytest.raises(ValueError):
        user.validate_mesh(p, ids, xyz, elems, parts, faces)


@pytest.mark.parametrize("profile", ["compact", "full"])
def test_reviewed_recording_stdio_preview(tmp_path, monkeypatch, profile):
    monkeypatch.setattr(BatchEngine, "run", lambda *args: pytest.fail("Unexpected native execution"))
    path = fake_archive(tmp_path, monkeypatch)
    marker = tmp_path / "complete.scl"
    marker.write_bytes(b"simulated completion probe")
    from examples.workflows import record_to_recipe

    assert record_to_recipe.COMPLETE_SHA256 == COMPLETE_SHA256
    monkeypatch.setattr(record_to_recipe, "COMPLETE_SHA256", user.digest(marker))
    log = tmp_path / "session.cfile"
    log.write_bytes(recording())
    folder = tmp_path / "preview"
    result = asyncio.run(user.run(path, folder, recording=log, radius=60, length=125, profile=profile))
    assert result["status"] == "prepared" and not result["executed"] and result["strip_view"]
    assert result["recording"]["defaults"] == user.DEFAULTS
    assert result["parameters"] == user.settings(60, 125)
    assert result["counts"] == dict(nodes=15390, elements=15200, states=1)
    assert json.loads((folder / "summary.json").read_bytes()) == result
    assert (
        not (folder / "cylinder.k").exists() and (folder / "recording.txt").read_bytes() == log.read_bytes()
    )
    code = (folder / "test_replay.py").read_text("utf8")
    compile(code, "test_replay.py", "exec")
    assert str(tmp_path) not in code
    rendered = (folder / "work" / "jobs" / result["preview_job_id"] / "program.cfile").read_text("ascii")
    assert "\nac\n" not in rendered and "runscript" not in rendered


def test_published_recording_and_geometry_evidence():
    from pathlib import Path

    folder = Path(__file__).resolve().parents[1] / "docs" / "decisions" / "evidence" / "a07-cylinder"
    evidence = json.loads((folder / "verified.json").read_bytes())
    assert evidence["service_commit"] == "6101b1989e563b864760452e253db94e09db0b39"
    assert evidence["client_lf_sha256"] == user.sha(Path(user.__file__).read_text("utf8").encode())
    assert evidence["archive_sha256"] == user.ARCHIVE and evidence["source_files"] == user.FILES
    assert evidence["mode"] == "c -nographics" and evidence["channel"] == "run_script cfile"
    assert not evidence["optimizer"] and not evidence["solver"] and evidence["model_units"] == "as_stored"
    records = evidence["runs"]
    versions = ("4.10", "4.11", "4.12", "4.13")
    assert len(records) == 9
    keys = {(r["version"], r["case"]) for r in records}
    assert keys == {(v, c) for v in versions for c in ("direct", "replay")} | {("4.13", "length")}
    assert len({r[field] for field in ("job_id", "prepared_job_id", "preview_job_id") for r in records}) == 27
    cases = {
        "direct": user.DEFAULTS,
        "replay": user.settings(62.5, 150.0, 32, 16),
        "length": user.settings(70.0, 180.0),
    }
    assert len({r["mesh_sha256"] for r in records}) == 3
    assert len({r["recording_sha256"] for r in records if r["case"] != "direct"}) == 4
    for name, expected in cases.items():
        group = [r for r in records if r["case"] == name]
        assert len({r["mesh_sha256"] for r in group}) == len({r["bundle_sha256"] for r in group}) == 1
        n, m = expected["around"], expected["along"]
        area = 2 * n * expected["radius"] * math.sin(math.pi / n) * expected["length"]
        for case in group:
            direct = name == "direct"
            assert case["pid"] > 0 and case["parameters"] == expected
            assert case["profile"] == ("compact" if direct else "full")
            assert case["stub_lf_sha256"] == user.sha(user.SKELETON.encode())
            assert (case["recording_sha256"] is None) == direct
            assert (case["program_sha256"] == user.FILES["cylinder.cfile"]) == direct
            assert (case["parameter_sha256"] == user.FILES["para01.cfile"]) == direct
            assert (case["comparison_mesh_sha256"] == case["mesh_sha256"]) == (name != "length")
            metrics = case["geometry"]
            assert metrics["nodes"] == n * (m + 1) and metrics["shells"] == n * m
            assert metrics["boundary_edges"] == 2 * n and metrics["rings"] == m + 1
            assert metrics["part"] == 1 and metrics["normal"] == "outward"
            assert metrics["area"] == pytest.approx(area, rel=1e-5)
            assert 0 <= metrics["max_radius_error"] <= 2e-6 * expected["radius"]
            assert 0 <= metrics["max_axial_error"] <= 2e-6 * expected["length"]
            assert 0 <= metrics["max_edge_error"] < max(expected["length"], expected["radius"]) * 5e-6
    for v in versions:
        runs = [r for r in records if r["version"] == v]
        (direct,) = [r for r in runs if r["case"] == "direct"]
        assert len({r["executable_sha256"] for r in runs}) == 1
        assert all(
            r["recording_job_id"] == direct["comparison_job_id"] for r in runs if r["case"] != "direct"
        )


def test_stage_rejects_extra_keyword_card(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    path = tmp_path / "bad.k"
    path.write_text("*KEYWORD\n*NODE\n1,1.,1.,0.\n*CONTROL_TERMINATION\n1.0\n*END\n", encoding="ascii")
    with pytest.raises(ValueError, match="nodes and shells"):
        user.read_mesh(path, user.DEFAULTS)


def test_opt_in_generated_l2_was_rerun_separately():
    from pathlib import Path

    folder = Path(__file__).resolve().parents[1] / "docs" / "decisions" / "evidence" / "a07-cylinder"
    evidence = json.loads((folder / "verified.json").read_bytes())
    stub = evidence["generated_l2"]
    runs = evidence["runs"]
    (replay,) = [case for case in runs if case["version"] == "4.13" and case["case"] == "replay"]
    assert stub["version"] == "4.13" and stub["profile"] == "compact" and stub["pid"] > 0
    assert stub["job_id"] != stub["generated_from_job_id"]
    assert stub["job_id"] not in {r["job_id"] for r in runs}
    assert stub["recording_job_id"] is None
    for key in (
        "stub_lf_sha256",
        "parameters",
        "mesh_sha256",
        "bundle_sha256",
        "geometry",
        "executable_sha256",
    ):
        assert stub[key] == replay[key]
