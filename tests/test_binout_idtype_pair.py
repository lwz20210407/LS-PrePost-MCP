"""Compare the archived diagnostics on both sides of the SCL idtype compatibility boundary."""

import csv
import hashlib
import json
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/q06-native-binout-refresh"


def load(name, stamp):
    raw = (EVIDENCE / name).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == stamp
    return json.loads(raw)


def test_paired_controls_preserve_native_rows_and_rejections():
    data = load("idtype-controls.json", "cb71d37f83c63ac01a2ec6a1d52cfb02011ae5a9907c5254d702954204154c6a")
    old = load("binary-56.json", "6eb2d52afbed0432aca11510d9597ba775794d83c917b4701de1a3e031c11140")
    assert data["native_executed"] is False and data["states"] == [38, 46]
    assert data["source"] == old["sources"]["bolt"] and data["plan"] == old["plan_sha256"]
    assert data["normalized_sha256"] == "67b1311cf3f91db1c05b7ab625f49b461a4125a91cbe4e15800d960ffea8c19e"
    assert {q["job"] for q in data["controls"].values()} == {
        "c8537edf4b454daaa54b1694f040a3a7", "2e0c302a3a3b424ab33f2167e0f90060",
    }
    raw = data["raw"]
    assert len(raw) == 6 and raw["rcforc_FORCE_Y_MASTER"] != raw["rcforc_FORCE_Y_SLAVE"]
    assert raw["spcforc_MOMENT_X_ID"] == [0, 0]
    assert sum(r["status"] == "refused" for run in old["runs"] for r in run["observations"]) == 24
    for version, check in data["controls"].items():
        assert check["historical_exe"] == "size_and_mtime_only"
        assert check["version"] == f"4.{version[1:]}.0.1"
        assert {check["observed_exe_at_replay"]} == {
            run["exe_sha256"] for run in old["runs"] if run["file_version"] == check["version"]
        }
        lines = check["csv_lines_crlf"]
        blob = ("\r\n".join(lines) + "\r\n").encode("ascii")
        assert hashlib.sha256(blob).hexdigest() == check["artifacts"]["diagnose.csv"]
        rows = list(csv.DictReader(lines, strict=True))
        assert len(rows) == 10
        unset = [int(r["type"]) for r in rows if r["case"].endswith("_None")]
        assert unset == check["retained_types"] == ([18, 18, 38, 38] if version == "413" else [0] * 4)
        typed = {r["case"]: r for r in rows if not r["case"].endswith("_None")}
        assert typed.keys() == check["results"].keys() == raw.keys()
        for case, row in typed.items():
            result = check["results"][case]
            samples = [float(row["v38"]), float(row["v46"])]
            if version == "413" and case.startswith("elout_"):
                assert row["ni_ok"] == row["n_ok"] == "0" and samples == [-777, -777]
                assert result == {"status": "count_failed"}
                continue
            assert row["t_ok"] == row["v_ok"] == "1" and row["n"] == "1000"
            assert samples == result["samples"]
            if version == "413" and case == "rcforc_FORCE_Y_MASTER":
                assert result["status"] == "master_repeats_slave"
                assert samples == raw["rcforc_FORCE_Y_SLAVE"] != raw[case]
            elif version == "413" and case.startswith("spcforc_"):
                assert result["status"] == "unchanged_initializer"
                assert samples == [-987.125, -987.125] != raw[case]
            else:
                assert result["status"] == "matched" and samples == raw[case]
