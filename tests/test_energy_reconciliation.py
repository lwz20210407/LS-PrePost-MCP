"""Q06 printed precision, file pairing and both real host MCP routes."""

import asyncio
import csv
import json
from decimal import Decimal as D
from decimal import localcontext
from pathlib import Path

import pytest

from examples.workflows import energy_reconciliation as workflow


def test_energy_envelope_is_not_computed_from_already_rounded_binary_floats():
    # An independent exact-rational sum lies just outside the rounding interval.
    inputs = ["1.2345E+50", "4.7500E+45", "4.7501E+45", "1.0000E+00"]
    with localcontext() as context:
        context.prec = 10
        rows, summary = workflow.compare(([D(0)], [D(0)]), ([D("1.23454E+50")], list(map(D, inputs))),
                                         [1, 2, 3, 4], "kinetic_energy")
    assert not rows[0][-1]
    assert summary["outside"] == summary["first_outside"] == summary["largest_excess_row"] == 1
    assert D(summary["largest_excess"]) == D("0.99995")


def test_zero_is_exact_and_largest_gap_need_not_be_largest_excess():
    times = [D("0.0000"), D("1.0000"), D("2.0000")]
    global_values = list(map(D, ("2.00000E-20", "1.00005E+03", "2.00000E-03")))
    summed = list(map(D, ("0.0000E+00", "1.0000E+03", "2.0001E-03")))
    rows, summary = workflow.compare((times, times), (global_values, summed), [11], "internal_energy")
    assert [r[-1] for r in rows] == [False, True, False]
    assert summary["peak_row"] == 2 and summary["first_outside"] == 1
    assert summary["largest_excess_row"] == 3 and summary["outside"] == 2
    assert workflow.rounding(summed[0]) == D(0)


@pytest.mark.parametrize("left,right", [
    ([], []), (["0"], []), (["1.00000E-03"], ["1.0001E-03"]),
    (["0", "0"], ["0", "0"]), (["1.0000", "1.0001"], ["1.0000", "1.0001"]),
    (["1", "0"], ["1", "0"]), (["0"], ["1.0000E-30"]),
])
def test_no_nearest_time_guess_or_ambiguous_alignment(left, right):
    with pytest.raises(ValueError):
        workflow.pair_times(list(map(D, left)), list(map(D, right)))


@pytest.mark.parametrize("bad", ["NaN", "1.000D+00", "2.0", "9.0000E-125", "inf", "0.000E+00bad"])
def test_reject_unknown_print_formats(bad):
    with pytest.raises(ValueError):
        workflow.tokens(" time....... " + bad, "time", "glstat")


def test_only_match_the_requested_column():
    assert workflow.tokens(" eroded kinetic energy... 3.0000E-01\n kinetic energy..... 2.0000E-01\n",
                           "kinetic energy", "glstat") == [D(".20000")]
    assert workflow.tokens(" step time = 1.0000E-01  kinen= 2.0000E-01   old_kinen= 1.0000E-01",
                           "kinen", "matsum") == [D(".20000")]


def make_files(source):
    source.mkdir()
    header = "simulated file pair\n ls-dyna version fixture\n"
    g = header
    m = header
    for n in range(2):
        g += f"""
 dt of cycle {n + 1} is controlled by synthetic input
 time................... {n}.00000E+00
 time step.............. 1.00000E-03
 kinetic energy......... {3 + n}.00000E+00
 internal energy........ 4.00000E+00
 hourglass energy ...... 0.00000E+00
 total energy........... {7 + n}.00000E+00
 total energy / initial energy.. 1.00000E+00
 energy ratio w/o eroded energy. 1.00000E+00
 global x velocity...... 0.00000E+00
 time per zone cycle.(nanosec).. 20
"""
        m += f"""
 time = {n}.0000E+00
 mat.#= 90  inten= 4.0000E+00 kinen= 2.0000E+00 eroded_ie= 0.0000E+00 eroded_ke= 0.0000E+00
                         hgeng= 0.0000E+00
 mat.#= 11  inten= 0.0000E+00 kinen= {1+n}.0000E+00 eroded_ie= 0.0000E+00 eroded_ke= 0.0000E+00
                         hgeng= 0.0000E+00
"""
    (source / "glstat").write_text(g, encoding="ascii")
    (source / "matsum").write_text(m, encoding="ascii")


def test_mixed_source_titles_refused_before_launch(tmp_path):
    make_files(tmp_path / "source")
    other = tmp_path / "source" / "matsum"
    other.write_text(other.read_text().replace("file pair", "second deck"), encoding="ascii")
    with pytest.raises(ValueError, match="titles"):
        asyncio.run(workflow.run(tmp_path / "source", tmp_path / "out"))
    assert not (tmp_path / "out" / "summary.json").exists()


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_mcp_source_binding_and_all_material_records(tmp_path, profile):
    source, output = tmp_path / "source", tmp_path / "result"
    make_files(source)
    report = asyncio.run(workflow.run(source, output, profile))
    assert report["mat_numbers"] == [90, 11] and report["all_within_printed_precision"]
    assert len(report["jobs"]) == 6 and report["native_executed"] is False
    assert report == json.loads((output / "summary.json").read_bytes())
    with (output / "energy.csv").open(newline="", encoding="utf8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 6 and all(r["within_printed_precision"] == "True" for r in rows)
    record = report["jobs"]["matsum/kinetic_energy"]
    work = output / "work"
    job = work / "jobs" / record["job_id"] / "job.json"
    data = json.loads(job.read_bytes())
    local = work / "input" / "matsum"
    args = data["result"], work, local, report["sources"]["matsum"], "matsum", "kinetic_energy"
    assert workflow.read_export(*args)[2] == [90, 11]
    data["parameters"]["source"] = str(Path(source) / "matsum")
    job.write_text(json.dumps(data), encoding="utf8")
    with pytest.raises(ValueError, match="receipt"):
        workflow.read_export(*args)
