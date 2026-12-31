"""Rotation migration uses only synthetic inputs in CI. No LS-PrePost process."""
import asyncio
import json
from pathlib import Path

import pytest
from PIL import Image

from examples.workflows import rotation_macro as rotate
from ls_prepost_mcp.native_macros import compile_macro

OLD = r"C:\archived-location\study\d3plot"
QUAT = "quat 0.500000 0.500000 0.500000 0.500000"


def sample():
    lines = ["*lsprepost macro command file", "*macro begin rotate", f'open d3plot "{OLD}"', "ac"]
    lines.extend(QUAT + (";" if i in {28, 52, 72} else "") for i in range(5, 73))
    return "\n".join([*lines, "*macro end", ""]).encode()


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    monkeypatch.setenv("LSPP_ALLOWED_ROOTS", str(tmp_path))
    macro = tmp_path / "example.cfile"
    macro.write_bytes(sample())
    monkeypatch.setattr(rotate, "SOURCE_SHA256", rotate.digest(macro.read_bytes()))
    model = tmp_path / "d3plot"
    model.write_bytes(b"mock header only")
    (tmp_path / "d3plot01").write_bytes(b"mock continuation")
    return macro, model, tmp_path / "result"


def test_general_parser_is_unchanged_and_migrator_pins_the_public_source(tmp_path):
    with pytest.raises(ValueError, match="line 28"):
        compile_macro(sample().decode(), {}, "rotate")
    with pytest.raises(ValueError, match="Unknown revision"):
        rotate.migration(sample(), tmp_path / "d3plot")


@pytest.mark.parametrize(("line", "replacement"), [
    (1, "*macro begin rotate"),
    (2, "*macro begin open"),
    (3, 'open d3plot "relative"'),
    (3, r'open d3plot "\\server\share\d3plot"'),
    (3, f'open d3plot "{OLD}"; exit'),
    (4, "exit"),
    (5, "quat 0.1 0.2 0.3 0.4"),
    (5, "quat 0.000000 0.000000 0.000000 0.000000"),
    (5, "quat NaN 0.500000 0.500000 0.500000"),
    (5, QUAT + ";"),
    (5, QUAT + "\t"),
    (5, QUAT + "\vexit"),
    (5, QUAT + "\nexit"),
    (28, QUAT),
    (52, QUAT + ";exit"),
    (72, QUAT + ";;"),
    (73, "*macro end;"),
])
def test_invalid_shape_fails_even_if_pinned(line, replacement, inputs, monkeypatch):
    _, model, output = inputs
    text = sample().decode().splitlines()
    text[line - 1] = replacement
    changed = "\n".join(text).encode()
    monkeypatch.setattr(rotate, "SOURCE_SHA256", rotate.digest(changed))
    with pytest.raises(ValueError):
        rotate.migration(changed, model)
    assert not output.exists()


def test_rejects_reusing_archived_model_as_text_before_any_probe(inputs, monkeypatch):
    macro, _, output = inputs
    old_input = rotate._input

    def guarded(path):
        assert path == macro
        return old_input(path)

    monkeypatch.setattr(rotate, "_input", guarded)
    with pytest.raises(ValueError, match="replacement"):
        asyncio.run(rotate.run(macro, OLD, output))
    assert not output.exists()


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_real_stdio_prepares_only_the_cleaned_program(profile, inputs):
    macro, model, output = inputs
    result = asyncio.run(rotate.run(macro, model, output, profile=profile))
    assert result == json.loads((output / "summary.json").read_bytes())
    assert not result["executed"] and result["status"] == "prepared"
    assert result["normalized_lines"] == [28, 52, 72] and result["removed_open_line"] == 3
    assert result["quaternions"] == 68 and set(result["input_sha256"]) == {"d3plot", "d3plot01"}
    job, = (output / "work/jobs").iterdir()
    assert job.name == result["prepared_job_id"]
    body = (job / "program.cfile").read_text(encoding="ascii")
    assert body.splitlines().count(QUAT) == 68
    assert ";" not in body and body.count("print png ") == 4
    assert all(b"archived-location" not in path.read_bytes() for path in output.rglob("*") if path.is_file())
    assert macro.read_bytes() == sample()
    with pytest.raises(FileExistsError):
        asyncio.run(rotate.run(macro, model, output))


def test_changed_model_blocks_dispatch(inputs, monkeypatch):
    macro, model, output = inputs
    original = rotate.prepared

    def change(*args):
        token = original(*args)
        (model.parent / "d3plot01").write_bytes(b"replacement")
        return token

    monkeypatch.setattr(rotate, "prepared", change)
    with pytest.raises((ValueError, ExceptionGroup)) as caught:
        asyncio.run(rotate.run(macro, model, output))
    problem = caught.value
    while isinstance(problem, ExceptionGroup):
        problem, = problem.exceptions
    assert isinstance(problem, ValueError) and "family changed" in str(problem)
    assert not (output / "summary.json").exists()


def test_reject_adaptive_family_and_outside_root(inputs, monkeypatch):
    macro, model, output = inputs
    (model.parent / "d3plotaa").write_bytes(b"adaptive")
    with pytest.raises(ValueError, match="Adaptive"):
        asyncio.run(rotate.run(macro, model, output))
    monkeypatch.setenv("LSPP_ALLOWED_ROOTS", str(output))
    with pytest.raises(PermissionError):
        asyncio.run(rotate.run(macro, model, output))
    assert not output.exists()


@pytest.mark.parametrize("mutation", ["none", "single_pixel", "missing", "same", "wrong_digest"])
def test_checks_complete_frame_and_artifact_set(tmp_path: Path, mutation):
    rows = []
    for i, name in enumerate(rotate.FRAMES):
        path = tmp_path / name
        pixels = Image.new("RGB", (96, 96), (10, 20, 30 + i * 50))
        if i == 1 and mutation in ("single_pixel", "same"):
            pixels = Image.new("RGB", pixels.size, (10, 20, 30))
            if mutation == "single_pixel":
                pixels.putpixel((0, 0), (240, 20, 30))
        pixels.save(path)
        rows.append(dict(path=str(path), size=path.stat().st_size, kind="png", validated=True,
                         sha256=rotate.digest(path.read_bytes())))
    if mutation == "none":
        assert len(rotate.inspect_frames(tmp_path, rows)) == 4
        return
    if mutation == "missing":
        rows.pop()
    if mutation == "wrong_digest":
        rows[2]["sha256"] = "0" * 64
    with pytest.raises(ValueError):
        rotate.inspect_frames(tmp_path, rows)
