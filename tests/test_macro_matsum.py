"""Host and captured-layout regression tests for the A05/Q06 MATSUM example. No LS-PrePost launch."""

import asyncio
import csv
import hashlib
import json
from pathlib import Path

import pytest

from examples.workflows import macro_matsum as mm


def test_template_binds_only_an_integer_and_two_fixed_names():
    params, rendered = mm.template(101)
    assert params == {"first": "plot1.csv", "second": "plot2.csv", "part": 101}
    assert rendered.count("ascii matsum plot ") == 2
    assert rendered.count(" 101\n") == 3
    assert 'xyplot 1 savefile ms_csv "plot2.csv" 1 all' in rendered and "&" not in rendered


@pytest.mark.parametrize("uid", [0, -1, True, 1.0, "100", "1\nexit", 2_000_000_001])
def test_id_cannot_introduce_commands_or_change_identity(uid):
    with pytest.raises(ValueError):
        mm.template(uid)


def test_example_rejects_a_changed_source_before_creating_a_workspace(tmp_path):
    model = tmp_path / "input" / "matsum"
    model.parent.mkdir()
    model.write_bytes(b"time = 0\n")
    output = tmp_path / "out"
    with pytest.raises(ValueError, match="reviewed MATSUM"):
        asyncio.run(mm.run(model, output, 1))
    assert not output.exists()


def test_only_the_pinned_rigid_block_can_have_zero_internal_energy_and_requires_a_companion():
    key = (2, "internal_energy")
    zero = [(i, 0.0) for i in range(201)]
    start = {key: zero, (2, "kinetic_energy"): [(i, 201 - i) for i in range(201)]}
    assert mm.compare_curve(start, key, zero, "Drop_E2E")["samples"] == 201
    for sample, data in [("Crimping", start), ("Drop_E2E", {key: zero, (2, "kinetic_energy"): zero})]:
        with pytest.raises(ValueError, match="constant"):
            mm.compare_curve(data, key, zero, sample)
    with pytest.raises(ValueError):
        mm.compare_curve(start, key, zero[:-1] + [(200, 1e-30)], "Drop_E2E")


@pytest.mark.parametrize(
    "mutation",
    [
        "good",
        "title",
        "title_too_short",
        "field",
        "id",
        "axis",
        "extra_column",
        "truncated",
        "shifted",
        "duplicate",
        "nonfinite",
        "tiny_drift",
        "stale_hash",
    ],
)
def test_paired_csv_content_is_checked_even_when_file_hashes_are_valid(tmp_path, monkeypatch, mutation):
    """Stub just the independent process receipt. Check two physical files and the chart identities."""
    directory = tmp_path / "batch"
    directory.mkdir()
    source = tmp_path / "input" / "matsum"
    source.parent.mkdir()
    title = "A" * 59 + "B plus the full source suffix"
    source.write_text(" " + title + "  \n", encoding="ascii")
    histories = {
        (20, "internal_energy"): [(0.0, 0.0), (0.25, 3.5)],
        (20, "kinetic_energy"): [(0.0, 0.0), (0.25, 1.5)],
    }
    info = {"mat_id": 20, "sample": "test", "version": "4.13"}
    artifacts = []
    for name, field in zip(mm.FILENAMES, mm.FIELDS, strict=True):
        path = directory / name
        header = [title[:60], field]
        labels = ["Time", "20", ""]
        rows = [[f"{t:.10e}", f"{v:.10e}", ""] for t, v in histories[20, field]]
        if field == "kinetic_energy":
            if mutation == "title":
                header[0] = "A" * 60
            if mutation == "title_too_short":
                header[0] = title[:59]
            if mutation == "field":
                header[1] = "internal_energy"
            if mutation == "id":
                labels[1] = "2"
            if mutation == "axis":
                labels[0] = "State"
            if mutation == "extra_column":
                rows[1].append("")
            if mutation == "truncated":
                rows.pop()
            if mutation == "shifted":
                rows[1][0] = "2.6000000000e-01"
            if mutation == "duplicate":
                rows[1][0] = rows[0][0]
            if mutation == "nonfinite":
                rows[1][1] = "nan"
            if mutation == "tiny_drift":
                rows[1][1] = "1.5000000001e+00"
        with path.open("w", encoding="ascii", newline="") as stream:
            csv.writer(stream).writerows([header, labels, *rows])
        artifacts.append(
            dict(
                path=str(path), kind="text", validated=True, size=path.stat().st_size, sha256=mm.digest(path)
            )
        )
    if mutation == "stale_hash":
        artifacts[1]["sha256"] = "0" * 64
    monkeypatch.setattr(mm, "validate_run", lambda *_: directory)
    args = ({"artifacts": artifacts}, tmp_path, info, None, None, histories)
    if mutation == "good":
        assert [(item["code"], item["samples"]) for item in mm.verify_exports(*args)] == [(1, 2), (2, 2)]
    else:
        with pytest.raises(ValueError):
            mm.verify_exports(*args)


def test_other_id_cannot_share_a_numerically_indistinguishable_series():
    rows = [(0.0, 0.0), (1.0, 1.0)]
    histories = {(1, "internal_energy"): rows, (2, "kinetic_energy"): rows}
    with pytest.raises(ValueError, match="another component"):
        mm.compare_curve(histories, (1, "internal_energy"), rows, "example")


def test_frozen_evidence_distinguishes_compiled_exports_from_process_status_and_global_balance():
    path = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/a05-macro-matsum/runs.json"
    data = json.loads(path.read_bytes())
    rows = data["runs"]
    assert len(rows) == len({r["job_id"] for r in rows}) == 7
    assert set(mm.AUDITED) == {r["source_sha256"] for r in rows}
    assert data["template_sha256"] == hashlib.sha256(mm.MACRO.encode("ascii")).hexdigest()
    assert {r["version"] for r in rows if r["sample"] == "Bolt_B_Explicit"} == {
        "4.10",
        "4.11",
        "4.12",
        "4.13",
    }
    assert all(r["version"] == "4.13" for r in rows if r["sample"] != "Bolt_B_Explicit")
    assert {r["mat_id"] for r in rows if r["sample"] == "Drop_E2E"} == {1, 2}
    repeat = data["repeat"]
    (block,) = [r for r in rows if r["sample"] == "Drop_E2E" and r["mat_id"] == 2]
    assert repeat["job_id"] not in {r["job_id"] for r in rows}
    assert repeat["example_status"] == "curves_verified" and repeat["profile"] == "compact"
    assert repeat["curves"] == block["curves"] and repeat["bundle_sha256"] == block["bundle_sha256"]
    assert sum(sum(row["negative_checks"].values()) for row in rows) == data["negative_checks"] == 84
    for row in [*rows, repeat]:
        assert (
            hashlib.sha256(mm.template(row["mat_id"])[1].encode("ascii")).hexdigest() == row["command_sha256"]
        )
        assert data["source_files"][row["sample"]]["sha256"] == row["source_sha256"]
        assert mm.AUDITED[row["source_sha256"]] == row["sample"]
        assert row["process_status"] == "unverified" and row["job_status"] == "succeeded"
        assert row["curve_status"] == "verified"
        assert [(v["code"], v["component"]) for v in row["curves"]] == list(enumerate(mm.FIELDS, 1))
        assert all(
            v["samples"] == v["exact_float32_print_pairs"] == row["queries"][v["component"]]["count"]
            for v in row["curves"]
        )
    assert sum(c["samples"] for r in rows for c in r["curves"]) == 9074
    paired = data["paired_ascii"]["drop_e2e_full"]
    assert paired["time"]["within_print_envelope"] == 201 and paired["cross_index_overlaps"] == 0
    assert paired["kinetic_energy"]["outside_count"] == 134
    assert paired["internal_energy"]["outside_count"] == 2
    assert data["paired_ascii"]["mismatch"]["time"]["outside_count"] == 76
    assert data["native_macro_exec"] is False and data["tutorial_macro_count"] == 0
