"""Verify a second public model with per-state beam IDs and a metadata-free clock."""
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
FILE = ROOT / "docs/decisions/evidence/q06-vtti-binout/thor.json"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load():
    assert digest(FILE) == "500d90fad8d4c73735a728bb1e99b91811e28b804df4a0012ef850ab0e7b5b11"
    return json.loads(FILE.read_bytes())


def test_thor_original_shards_and_executed_code():
    data = load()
    src = data["source"]
    assert src["doi"] == "10.15787/VTT1/D9UA9N" and src["license"] == "CC0 1.0"
    assert src["folder"] == 17 and src["member_checksum"] == "CRC32"
    prefix = "T2_Injury_Risk/TL5CMB2_last/THOR/results/"
    names = ["binout0000", "binout0001", "binout0002", "binout0003", "binout0009"]
    assert [s["path"] for s in src["sources"]] == [prefix + n for n in names]
    assert [s["uncompressed"] for s in src["sources"]] == [117474815, 47157186, 9147787, 395483, 1821803]
    assert all(0 <= s["crc32"] < 2**32 for s in src["sources"])
    assert len(src["compressed_ranges"]) == 9
    for i, chunk in enumerate(src["compressed_ranges"]):
        assert chunk["start"] == 2747539074 + 8388608 * i and chunk["size"] == 8388608
        assert chunk["url"] == "https://dataverse.vtti.vt.edu/api/access/datafile/1918"
    run = data["observations"]["host1"]
    assert run["head"] == "4c0127043e33faf7cd5dab0c10f45aeb9de580e9"
    assert run["tree"] == "9b52e042ae3f961409b79c5a68822c3cae0a5fd6"
    assert len(run["modules"]) == 7
    path = FILE.with_name("thor-d58.json")
    assert digest(path) == "2a27787ab5de3b053cd2ee89464b0b683e2deede5bb36b7c9c7519661729068b"
    replay = json.loads(path.read_bytes())
    assert replay["catalog"] == data["catalog"] and replay["branches"] == data["branches"]
    assert replay["source"] == data["source"]
    earlier = run
    observed = replay["observations"]["host1"]
    assert observed["catalog_count"] == earlier["catalog_count"]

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
    latest_path = FILE.with_name("thor-d68.json")
    assert digest(latest_path) == "e9784f37cd64bc02acb956cc614cada2ddb394e0c285755bad3ad1acf3a33537"
    newest = json.loads(latest_path.read_bytes())
    assert all(newest[k] == replay[k] for k in ("source", "catalog", "branches"))
    current = newest["observations"]["host1"]
    assert current["catalog_count"] == observed["catalog_count"]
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
    assert current["profiles"].keys() == observed["profiles"].keys()
    assert set(observed["profiles"]) == {"full", "compact"}
    ids, manifests = set(), set()
    for profile in observed["profiles"]:
        first, latest = earlier["profiles"][profile], observed["profiles"][profile]
        for row, before, fresh in zip(latest, first, current["profiles"][profile], strict=True):
            assert fresh == dict(row, job=fresh["job"], manifest=fresh["manifest"])
            assert row == dict(before, job=row["job"], manifest=row["manifest"])
            for record in (row, before, fresh):
                assert re.fullmatch("[0-9a-f]{32}", record["job"])
                assert re.fullmatch("[0-9a-f]{64}", record["manifest"])
                ids.add(record["job"])
                manifests.add(record["manifest"])
    assert len(ids) == len(manifests) == 36
    assert set(data["catalog"]) == set(data["branches"]) and run["catalog_count"] == 12
    for branch, owner in [("elout/beam", "binout0002"), ("rwforc/transducer", "binout0000")]:
        assert data["catalog"][branch] == [owner] and data["branches"][branch] == 7603


def test_thor_mcp_profiles_match_every_state_and_reject_the_missing_id():
    profiles = load()["observations"]["host1"]["profiles"]
    assert set(profiles) == {"full", "compact"}
    assert all(len(records) == 6 for records in profiles.values())
    jobs, manifests = set(), set()
    for left, right in zip(profiles["full"], profiles["compact"], strict=True):
        for row in (left, right):
            assert re.fullmatch("[a-f0-9]{32}", row["job"])
            assert re.fullmatch("[a-f0-9]{64}", row["manifest"])
            jobs.add(row["job"])
            manifests.add(row["manifest"])
        assert left.keys() == right.keys()
        assert all(left[name] == right[name] for name in left.keys() - {"job", "manifest"})
    assert len(jobs) == len(manifests) == 12
    rows = profiles["full"]
    assert [r["component"] for r in rows] == ["axial", "shear_s", "shear_t", "moment_s", "axial", "cycle"]
    assert [r.get("nonzero") for r in rows] == [22806, 15204, 15204, 0, None, 7603]
    assert sum(r.get("count", 0) for r in rows) == 76030
    for i, row in enumerate(rows):
        if i == 4:
            assert row["status"] == "failed" and row["selection"] == [50000009]
            assert row["error"] == {"type": "ValueError", "message": "entity_ids not stored in this database: [50000009]"}
            assert "csv_sha256" not in row
            continue
        assert row["status"] == "succeeded" and row["times"] == 7603
        assert re.fullmatch("[a-f0-9]{64}", row["csv_sha256"])
        if i == 5:
            assert row["owner"] == "binout0000" and row["columns"] is row["ids"] is None
            assert row["min"] == 1 and row["max"] == 1520580
            continue
        assert row["owner"] == "binout0002" and row["columns"] == ([8, 2, 0] if i == 0 else [8, 2])
        assert row["ids"] == row["selection"] == [50000000 + c for c in row["columns"]]
        assert row["count"] == len(row["columns"]) * 7603
        if i == 3:
            assert row["min"] == row["max"] == 0
        else:
            assert row["min"] < 0 < row["max"]
