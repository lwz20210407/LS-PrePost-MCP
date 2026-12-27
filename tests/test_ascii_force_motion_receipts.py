"""The real R6.1.0 ASCII receipts distinguish raw group membership from printed totals."""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence/q06-honeycomb-ascii"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_honeycomb_originals_both_profiles_and_all_csv_rows():
    path = FOLDER / "observations.json"
    assert digest(path) == "0c1a04204cda626160af91d934881e4fe28a66f0412a0eeaad1816b0acf95ac9"
    assert digest(FOLDER / "report.md") == "2e0a0ba5fcba0a17721007af4ed4921f5a18a2737758135d227efd11cc4de2a4"
    data = json.loads(path.read_bytes())
    assert data["actual_git_revision"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0" and not data["working_tree_dirty"]
    assert data["native_executed"] is False and data["tests"] == dict(passed=63, skipped=0, failed=0, errors=0)
    assert data["license"] == "CC BY-NC-SA 4.0" and data["source_revision"] == "4cf0fd7e07d19320a2e9023fcc1de8ab66e848cd"
    assert len(data["source_identity"]) == 7
    for filename, record in data["source_identity"].items():
        assert digest(ROOT / filename) == record["sha256_lf"]
    assert {name: source["size"] for name, source in data["source"].items()} == {"nodfor": 38489779, "rbdout": 123063}
    groups = data["nodfor"]
    assert groups["groups"] == [6, 7, 5] and groups["member_counts"] == [314, 314, 3]
    assert groups["unique_nodes"] == 317 and groups["node_set_pairs"] == 631
    assert groups["rounded_member_sum_differences"] == 1182
    assert data["rbdout"]["reader_columns"] == 39 and data["rbdout"]["reader_values"] == 3939
    assert data["rbdout"]["clocks"] != groups["clocks"]
    jobs, manifests, rows = set(), set(), 0
    for series in data["profiles"].values():
        assert [x["checked"] for x in series] == [316131, 1002, 1503, 101, 101]
        assert [x["states"] for x in series] == [501, 501, 501, 101, 101]
        assert [x["selection"] for x in series] == [None, [6335], [6, 7, 5], [3], [3]]
        assert [x["column_key"] for x in series] == [["entity_id", "set_id"]] * 2 + [["entity_id"]] * 3
        assert [x["component"] for x in series] == ["z_force", "z_force", "z_total", "z_velocity", "c_rotation_acceleration"]
        for item in series:
            assert item["source_sha256"] == data["source"][item["database"]]["sha256"]
            assert item["checked"] == item["states"] * item["entities"]
            assert re.fullmatch("[0-9a-f]{32}", item["job_id"])
            jobs.add(item["job_id"])
            manifests.add(item["manifest_sha256"])
            rows += item["checked"]
    assert len(jobs) == len(manifests) == 10 and rows == data["csv_rows_compared"] == 637676
    for a, b in zip(data["profiles"]["full"], data["profiles"]["compact"], strict=True):
        assert a["csv_sha256"] == b["csv_sha256"] and a["labels"] == b["labels"]


def test_honeycomb_current_stdio_routing_keeps_every_real_row_and_column():
    current = FOLDER / "routing.json"
    assert digest(current) == "23c71652af35b588610922cd1ae59a6b3ec00edaafb102604e0c622ce29ebe1f"
    assert digest(FOLDER / "routing.md") == "8d8b31ba487318591f7a37d3d291d628295f7e0c55d078bd804f7d3278e85d59"
    new = json.loads(current.read_bytes())
    old = json.loads((FOLDER / "observations.json").read_bytes())
    assert new["actual_git_revision"] == "b946e7b515ffe656b47f4b25f36d8f148b241640"
    assert new["source_count"] == 1181 and new["source_snapshot_sha256"] == "56e84cec7e53f2d1d6753b0d173b2165d2ae8b1bf536475063dc1daefbe1212b"
    for key in ("tests", "native_executed", "working_tree_dirty", "source_revision", "source", "license",
                "license_blob", "csv_rows_compared", "nodfor", "rbdout"):
        assert new[key] == old[key]
    modules = new["source_identity"]
    assert set(modules) - set(old["source_identity"]) == {
        f"src/ls_prepost_mcp/{name}.py" for name in ("server", "compact_server", "service", "core/contracts")
    }
    assert all(modules[k] == v for k, v in old["source_identity"].items())
    for name, identity in modules.items():
        assert digest(ROOT / name) == identity["sha256_lf"]
    assert set(new["profiles"]) == {"full", "compact"}
    for key, size in (("job_id", 32), ("manifest_sha256", 64)):
        values = [item[key] for source in (old, new) for group in source["profiles"].values() for item in group]
        assert len(values) == len(set(values)) == 20
        assert all(re.fullmatch("[0-9a-f]{%d}" % size, value) for value in values)
    for profile, records in new["profiles"].items():
        for previous, current_item in zip(old["profiles"][profile], records, strict=True):
            assert current_item == dict(previous, job_id=current_item["job_id"], manifest_sha256=current_item["manifest_sha256"])
