"""Q12 public GLSTAT receipts plus component, precedence and missing-data controls."""

import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/decisions/evidence/q12-ascii-erosion/observations.json"
DATA = json.loads(FILE.read_bytes())
CASES = DATA["cases"]


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_public_glstat_sources_and_unchanged_product():
    assert digest(FILE) == "f373dabe9156f3b770195a400514e1de4550b792a178a172e7440f011dbe35dd"
    assert DATA["tree"] == "cd4ab932769eafbf6674f4cc09abb89bc15f295d"
    for name, expected in DATA["modules_sha256_lf"].items():
        assert digest(ROOT / "src/ls_prepost_mcp" / name) == expected
    assert DATA["profiles"] == ["full", "compact"]
    assert DATA["input_format"] == "ascii" and not DATA["native_check"] and not DATA["include_parts"]
    assert DATA["units"] == DATA["time_units"] == "as_stored"
    assert Counter(r["source"] for r in CASES) == {"aluminium": 5, "course": 12, "bilayer": 55}
    assert set(DATA["sources"]) == {"aluminium", "course", "bilayer"}
    assert len({r["git_blob"] for r in CASES}) == len({r["source_sha256"] for r in CASES}) == 72
    assert len({r["energy_csv_sha256"] for r in CASES}) == 72
    assert len({r[f"{p}_job"] for p in DATA["profiles"] for r in CASES}) == 144
    assert sum(r["states"] for r in CASES) == 37341


def test_nonzero_eroded_internal_energy_and_zero_counterexamples_are_distinct():
    positives = {}
    for row in CASES:
        counts = row["nonzero_components"]
        assert counts["eroded_kinetic_energy"] == counts["eroded_hourglass_energy"] == 0
        assert counts["eroded_internal_energy"] == row["nonzero_total"]
        if row["nonzero_total"]:
            assert row["source"] == "aluminium" and row["states"] == 1001
            assert row["peak_eroded_energy"] == row["final_eroded_energy"] > 0
            positives[row["path"]] = (
                row["first_nonzero_state"],
                row["nonzero_total"],
                row["peak_eroded_energy"],
            )
        else:
            assert row["first_nonzero_state"] is row["first_nonzero_time"] is None
            assert row["peak_eroded_energy"] == row["final_eroded_energy"] == 0
    assert positives == {
        "data/D12_Position13_3mm/glstat": (26, 976, 34000),
        "data/D12_Position15_3mm/glstat": (25, 977, 32767),
        "data/D12_Position30_3mm/glstat": (25, 977, 80547.1),
        "data/D16_Position15_3mm/glstat": (29, 973, 34782.2),
    }
    assert sum(r["nonzero_total"] for r in CASES) == 3903


def synthetic(tmp_path, text):
    p = tmp_path / "glstat"
    p.write_text(text, encoding="ascii")
    svc = Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,)))
    result = svc.check_energy(str(p), units="declared", time_units="declared", include_parts=False)
    assert result["status"] == "succeeded", result["error"]
    assert result["data"]["verdict"] == "metrics_only_no_thresholds"
    path = Path(result["artifacts"][0]["path"])
    with path.open(encoding="utf8", newline="") as f:
        return result["data"], list(csv.DictReader(f, strict=True))


def test_synthetic_erosion_preserves_recorded_total_and_never_readds_it_to_balance(tmp_path):
    summary, rows = synthetic(
        tmp_path,
        """\
time........ 0
total energy......... 10
external work........ 1
eroded kinetic energy....... 1
eroded internal energy...... 2
eroded hourglass energy..... 3
energy ratio w/o eroded energy... 99
time........ 1
total energy......... 12
external work........ 3
eroded energy........... 15
eroded kinetic energy....... 3
eroded internal energy...... 4
eroded hourglass energy..... 5
""",
    )
    assert [float(r["eroded_energy"]) for r in rows] == [6, 15]
    assert [float(r["balance_residual"]) for r in rows] == [0, 0]
    assert summary["energy_budget"]["peak_eroded_energy"] == 15
    assert summary["balance_residual"]["max_absolute_residual"] == 0


@pytest.mark.parametrize("missing", ["kinetic", "internal", "hourglass"])
def test_synthetic_incomplete_component_is_never_interpreted_as_zero(tmp_path, missing):
    names = ["kinetic", "internal", "hourglass"]
    source = ["time.... 0", "total energy.... 10"]
    source += [f"eroded {name} energy.... 0" for name in names]
    source += ["time.... 1", "total energy.... 10"]
    source += [f"eroded {name} energy.... 5" for name in names if name != missing]
    summary, rows = synthetic(tmp_path, "\n".join(source) + "\n")
    assert float(rows[0]["eroded_energy"]) == 0
    assert rows[1]["eroded_energy"] == rows[1][f"eroded_{missing}_energy"] == ""
    assert summary["energy_budget"]["final_eroded_energy"] is None
    assert summary["missing_samples"]["eroded_energy"] == 1
