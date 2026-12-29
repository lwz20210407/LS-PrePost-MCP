"""Independent VTTI operator-exported XY references for two force types and one moment."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

from tests.compact_policy_evidence import assert_compact_direct_extension
from tests.export_notice_evidence import SERVICE_NAME, check_nonexport_service
from tests.results_help_evidence import check_entry_source
from tests.server_policy_evidence import assert_server_extension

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
    path = FILE.with_name("external-curves-d58.json")
    assert digest(path) == "9ccb4706a3be5430295683a68e068acd4b4f35bab9c18a9b5b588fb584a9e61b"
    earlier, observed = data, json.loads(path.read_bytes())
    assert all(observed[k] == earlier[k] for k in ("doi", "license", "archive", "cfile", "source"))

    assert observed["head"] == "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd"
    assert observed["tree"] == "44c2ceabddab922de1da85e5093cf109f612443e"
    assert observed["receipt"] != earlier["receipt"]
    assert observed["modules"].keys() == earlier["modules"].keys()
    assert {k for k, v in earlier["modules"].items() if observed["modules"][k] != v} == {
        "src/ls_prepost_mcp/domain/results/lasso_backend.py", "src/ls_prepost_mcp/server.py",
    }
    for name, token in earlier["modules"].items():
        if token != observed["modules"][name]:
            blob = subprocess.check_output(["git", "show", earlier["head"] + ":" + name], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == token
        if name == "src/ls_prepost_mcp/server.py":
            # Canonical extract_database avoids the legacy parser.
            assert_server_extension(ROOT / name, observed["modules"][name])
        else:
            blob = subprocess.check_output(["git", "show", observed["head"] + ":" + name], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == observed["modules"][name]
    latest_path = FILE.with_name("external-curves-d68.json")
    assert digest(latest_path) == "4bb9a9535bc0e33aedaecc09f8bdda7fb5c3218413dca34957a3e67bfa1e255b"
    newest = json.loads(latest_path.read_bytes())
    assert all(newest[k] == observed[k] for k in ("doi", "license", "archive", "cfile", "source"))
    current = newest
    assert current["head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert current["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert current["receipt"] not in (earlier["receipt"], observed["receipt"])
    assert current["modules"].keys() == observed["modules"].keys()
    assert {k for k, v in current["modules"].items() if observed["modules"][k] != v} == {
        "src/ls_prepost_mcp/domain/results/lasso_backend.py", "src/ls_prepost_mcp/server.py",
        "src/ls_prepost_mcp/service.py",
    }
    for name, token in current["modules"].items():
        if name == "src/ls_prepost_mcp/compact_server.py":
            # The two-profile capture used direct extract_database calls.
            assert_compact_direct_extension(ROOT / name, token)
        elif name == "src/ls_prepost_mcp/results_target_tools.py":
            # Bind the recorded implementation and verify the exact subsequent help-only changes.
            blob = subprocess.check_output(["git", "show", current["head"] + ":" + name], cwd=ROOT)
            assert hashlib.sha256(blob).hexdigest() == token
            check_entry_source(ROOT / name, token)
        elif name == SERVICE_NAME:
            check_nonexport_service(ROOT / name, token)
        else:
            assert digest(ROOT / name) == token, name
    captures = []
    for row, prior, latest in zip(observed["curves"], earlier["curves"], current["curves"], strict=True):
        assert latest == dict(row, profiles=latest["profiles"])
        assert latest["profiles"].keys() == row["profiles"].keys()
        assert row == dict(prior, profiles=row["profiles"])
        assert row["profiles"].keys() == prior["profiles"].keys() == {"full", "compact"}
        for record in (row, prior, latest):
            captures.extend(record["profiles"].values())
    for key, width in (("job", 32), ("manifest", 64), ("wire", 64)):
        assert len({x[key] for x in captures}) == 18
        assert all(re.fullmatch("[0-9a-f]{%s}" % width, x[key]) for x in captures)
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
