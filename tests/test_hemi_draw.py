"""Q01/Q12 rejection cases for the original/copy boundary and printed-time pairing."""

import csv
import hashlib
import struct

import numpy as np
import pytest

from examples.workflows import hemi_draw_energy as energy
from examples.workflows import hemi_draw_source as raw
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service


def tiny_family(tmp_path, monkeypatch):
    source = tmp_path / "original"
    source.mkdir()
    words = b"VTK fixture".ljust(40) + struct.pack("<4i", 0, 0, -971, 53450000) + b"payload"
    files = {"hemi_draw.d3plot": words, "hemi_draw.d3plot01": b"continuation",
             "hemi_draw.k": b"*KEYWORD\n*END", "hemi_draw.glstat": b"example"}
    for name, value in files.items():
        (source / name).write_bytes(value)
    pins = {name: (len(value), hashlib.sha256(value).hexdigest()) for name, value in files.items()}
    monkeypatch.setattr(raw, "INPUTS", pins)
    return source, files


def test_compatibility_copy_only_changes_the_explicit_type_marker(tmp_path, monkeypatch):
    source, files = tiny_family(tmp_path, monkeypatch)
    original = raw.read_inputs(source)
    main = raw.copy_for_lasso(tmp_path / "copy", original)
    content = main.read_bytes()
    assert original == files == raw.read_inputs(source)
    assert [i for i, (a, b) in enumerate(zip(files["hemi_draw.d3plot"], content, strict=True)) if a != b] == [44]
    assert content[44:48] == struct.pack("<i", 1)
    assert main.with_name("d3plot01").read_bytes() == files["hemi_draw.d3plot01"]
    with pytest.raises(FileExistsError):
        raw.copy_for_lasso(main.parent, original)
    main.write_bytes(content[:-1] + b"!")
    with pytest.raises(ValueError, match="copy changed"):
        raw.check_copy(main, original)
    assert raw.read_inputs(source) == files


def test_ambiguous_family_or_wrong_source_cannot_create_copy(tmp_path, monkeypatch):
    source, files = tiny_family(tmp_path, monkeypatch)
    (source / "hemi_draw.d3plot02").write_bytes(b"unexpected")
    with pytest.raises(ValueError, match="unexpected plot family"):
        raw.read_inputs(source)
    bad = dict(files)
    bad["hemi_draw.d3plot01"] = b"x" + files["hemi_draw.d3plot01"][1:]
    with pytest.raises(ValueError, match="Unrecognized"):
        raw.copy_for_lasso(tmp_path / "copy", bad)
    assert not (tmp_path / "copy").exists()


def test_trailing_record_padding_requires_both_end_markers():
    row = np.zeros(81314, dtype="<f4")
    row[-3] = row[-1] = -999999.
    assert raw.block(row, 0, 1).shape == (1, 81311)
    for position in [-3, -2, -1]:
        bad = row.copy()
        bad[position] = 42.
        with pytest.raises(ValueError, match="trailer"):
            raw.block(bad, 0, 1)


def printed_row(time):
    return {"time": time, "kinetic_energy": "2.00000E+00", "internal_energy": "3.00000E+00",
            "total_energy": "6.00000E+00"}


def plot(*times):
    return dict(timesteps=np.asarray(times), global_kinetic_energy=np.full(len(times), 2.),
                global_internal_energy=np.full(len(times), 3.), global_total_energy=np.full(len(times), 5.))


def test_compare_only_unique_printed_instants_and_keep_distinct_total_definitions():
    rows = [printed_row("0.00000E+00"), printed_row("5.00000E-01"), printed_row("1.00000E+00")]
    observed = energy.overlap(rows, plot(0., 1.000001, 1.001))
    assert observed == dict(pairs=[[1, 1], [2, 3]], unpaired_plot_states=[3], unequal_total_energy_states=[1, 2])
    collision = energy.overlap(rows, plot(0., .99999999, 1.000001))
    assert collision == dict(pairs=[[1, 1]], unpaired_plot_states=[2, 3], unequal_total_energy_states=[1])
    with pytest.raises(ValueError, match="Ambiguous"):
        energy.overlap(rows + [rows[-1]], plot(1.))
    rows[2]["internal_energy"] = "3.00001E+00"
    with pytest.raises(ValueError, match="internal energy differs"):
        energy.overlap(rows, plot(1.))


def glstat_fixture():
    return b"".join(f" {name} .......  1.00000E+00{' wall# 1' if key == 'stonewall_energy' else ''}\n".encode()
                    for name, key in energy.LABELS.items())


def test_glstat_guard_does_not_substitute_an_energy_ratio_for_an_energy():
    text = glstat_fixture()
    row, = energy.read_glstat(text + b" total energy / initial energy.. 1.40000E+01\n")
    assert row["total_energy"] == "1.00000E+00"
    with pytest.raises(ValueError, match="Incomplete"):
        energy.read_glstat(text.replace(b" total energy ", b" total energy / initial energy "))
    with pytest.raises(ValueError, match="Repeated"):
        energy.read_glstat(text + b" total energy ...  3.00000E+00\n")
    with pytest.raises(ValueError, match="Repeated"):
        energy.read_glstat(text.replace(b" wall# 1", b""))


def test_workpiece_mises_matches_normal_and_pure_shear_states():
    stress = np.array([[4., 4., 4., 0., 0., 0.], [0., -7., 0., 0., 0., 0.], [0., 0., 0., 5., 0., 0.]])
    np.testing.assert_allclose(raw.mises(stress), [0., 7., 5 * np.sqrt(3)], rtol=1e-14, atol=0)


def test_hemi_draw_checks_defined_and_blank_sliding_ratio_cells(tmp_path, monkeypatch):
    source = tmp_path / "hemi_draw.glstat"
    lines = []
    for t in range(121):
        values = dict(time=t, kinetic_energy=2, internal_energy=3 if t else 0,
                      total_energy=6 if t else 2, sliding_energy=-1.5)
        for label, key in energy.LABELS.items():
            suffix = " wall# 1" if key == "stonewall_energy" else ""
            lines.append(f" {label} .......  {values.get(key, 0):.5E}{suffix}\n")
    data = {source.name: "".join(lines).encode("ascii")}
    source.write_bytes(data[source.name])
    record = (source.stat().st_size, hashlib.sha256(source.read_bytes()).hexdigest())
    monkeypatch.setitem(energy.INPUTS, source.name, record)
    work = tmp_path / "work"
    client = Service(Settings(work, allowed_roots=(tmp_path,)))
    job = JobResult.model_validate(client.check_energy(
        str(source), units="as_stored", time_units="as_stored", input_format="ascii", include_parts=False,
    ))
    arrays = plot(*range(0, 128, 4))
    arrays["global_internal_energy"][0] = 0
    arrays["global_total_energy"][0] = 2
    observed = energy.verify_energy(job, work, data, arrays)
    assert observed["ratios"]["max_sliding_energy_ratio"] == .5

    # Corrupt a single row after the artifact check to exercise the independent comparison.
    files = energy.artifact_paths(job, work, {"energy_balance.csv": "csv", "summary.json": "json"})
    monkeypatch.setattr(energy, "artifact_paths", lambda *_: files)
    path = files["energy_balance.csv"]
    with path.open(encoding="utf8", newline="") as stream:
        header, *rows = csv.reader(stream)
    column = header.index("sliding_ratio")
    for index, value, message in [(0, "0", "Undefined energy ratio"), (1, "0", "differs from the source")]:
        previous = rows[index][column]
        rows[index][column] = value
        with path.open("w", encoding="utf8", newline="") as stream:
            csv.writer(stream).writerows([header, *rows])
        with pytest.raises(ValueError, match=message):
            energy.verify_energy(job, work, data, arrays)
        rows[index][column] = previous
