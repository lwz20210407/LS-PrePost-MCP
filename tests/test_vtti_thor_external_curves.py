"""Independent VTTI operator-exported XY references for two force types and one moment."""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/decisions/evidence/q06-vtti-binout/external-curves.json"


def digest(file):
    return hashlib.sha256(file.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load():
    assert digest(FILE) == "b826760abb8f9944536a384d60063670c4e9124852a0a5284c31cc5c803565e3"
    return json.loads(FILE.read_bytes())


def test_thor_author_curves_have_consecutive_plot_save_commands():
    data = load()
    assert data["doi"] == "10.15787/VTT1/D9UA9N" and data["license"] == "CC0 1.0"
    assert data["head"] == "4c0127043e33faf7cd5dab0c10f45aeb9de580e9"
    assert data["tree"] == "9b52e042ae3f961409b79c5a68822c3cae0a5fd6"
    assert len(data["modules"]) == 7
    for path, expected in data["modules"].items():
        assert digest(ROOT / path) == expected
    prefix = "T2_Injury_Risk/TL5CMB2_last/THOR/results/"
    assert data["cfile"]["path"] == prefix + "lspost.cfile"
    assert [m["path"] for m in data["source"]] == [prefix + f"binout{i:04d}" for i in [0, 1, 2, 3, 9]]
    expected = [
        ("necktensile", "jntforc/joints", "z_force", 50000000, 31),
        ("neckmoment", "jntforc/joints", "y_moment", 50000000, 33),
        ("fright", "deforc", "z_force", 50524359, 48),
    ]
    for row, (name, route, component, entity, line) in zip(data["curves"], expected, strict=True):
        assert row["request"] == f'binaski plot "binout0000" {route} 1 1 {entity} {component} ;'
        assert row["xy_csv"]["path"] == prefix + name + ".csv"
        assert row["command_line"] == line and row["save_line"] == line + 1
        assert row["component"] == component and row["id"] == row["stored_ids"][row["column"]] == entity
        assert row["database"] == route.partition("/")[0] and row["branch"] == (route.partition("/")[2] or None)
        assert row["shard"] == ("binout0009" if row["branch"] else "binout0003")


def test_thor_xy_decimal_roundtrip_and_main_profiles():
    rows = load()["curves"]
    assert [r["rows"] for r in rows] == [761, 761, 761]
    assert [r["nonzero"] for r in rows] == [760, 760, 761]
    assert [r["half_ties_value"] for r in rows] == [4, 16, 2]
    assert [r["max_print_value"] for r in rows] == [4.84375e-8, 3.75e-7, 5e-9]
    seen = set()
    for row in rows:
        assert row["first"][0] == 0 and row["last"][0] > 0.75 and row["minimum"] < 0 < row["maximum"]
        assert row["max_print_time"] < 5e-12
        assert re.fullmatch("[a-f0-9]{64}", row["csv_sha256"])
        assert set(row["profiles"]) == {"full", "compact"}
        for capture in row["profiles"].values():
            assert re.fullmatch("[a-f0-9]{32}", capture["job"])
            assert re.fullmatch("[a-f0-9]{64}", capture["manifest"])
            assert re.fullmatch("[a-f0-9]{64}", capture["wire"])
            seen.add(capture["job"])
    assert len(seen) == 6
