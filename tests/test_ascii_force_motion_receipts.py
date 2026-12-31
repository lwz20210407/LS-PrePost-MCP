"""The real R6.1.0 ASCII receipts distinguish raw group membership from printed totals."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

from tests.compact_policy_evidence import assert_compact_direct_extension
from tests.results_help_evidence import check_entry_source
from tests.server_policy_evidence import assert_server_extension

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
        check_entry_source(ROOT / filename, record["sha256_lf"])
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
    latest = FOLDER / "routing-d58.json"
    assert digest(latest) == "f15bac80663fba9f5c34a3443db491abfb5cd675673b5bf992d03484bb6a1bed"
    measured = json.loads(latest.read_bytes())
    assert measured["actual_git_revision"] == "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd"
    assert measured["tree"] == "44c2ceabddab922de1da85e5093cf109f612443e"
    assert measured["source_count"] == 1282 and measured["source_snapshot_sha256"] == "c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e"
    for key in ("tests", "native_executed", "working_tree_dirty", "source_revision", "source", "license",
                "license_blob", "csv_rows_compared", "nodfor", "rbdout"):
        assert measured[key] == new[key]
    bound = measured["source_identity"]
    assert bound.keys() == modules.keys()
    assert {k for k in modules if modules[k] != bound[k]} == {"src/ls_prepost_mcp/server.py"}
    for name, identity in modules.items():
        if bound[name] != identity:
            path = new["actual_git_revision"] + ":" + name
            blob = subprocess.check_output(["git", "show", path], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == identity["sha256_lf"]
        if name == "src/ls_prepost_mcp/server.py":
            # Canonical extract_database avoids the legacy parser.
            assert_server_extension(ROOT / name, bound[name]["sha256_lf"])
        else:
            blob = subprocess.check_output(["git", "show", measured["actual_git_revision"] + ":" + name], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == bound[name]["sha256_lf"]
    current = FOLDER / "routing-d68.json"
    assert digest(current) == "7c05f2cf14f7d2c0d79f3462998776437791e76f9a1061d949a3d06a32f5f1d5"
    fresh = json.loads(current.read_bytes())
    assert fresh["actual_git_revision"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert fresh["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4" and fresh["source_count"] == 1333
    assert fresh["source_snapshot_sha256"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    for key in ("tests", "native_executed", "working_tree_dirty", "source_revision", "source", "license",
                "license_blob", "csv_rows_compared", "nodfor", "rbdout"):
        assert fresh[key] == measured[key]
    active = fresh["source_identity"]
    assert active.keys() == bound.keys()
    assert {k for k, v in active.items() if v != bound[k]} == {
        "src/ls_prepost_mcp/server.py", "src/ls_prepost_mcp/service.py",
    }
    for name, token in active.items():
        if name == "src/ls_prepost_mcp/compact_server.py":
            # test_ascii_force_motion_stdio requests direct execution.
            assert_compact_direct_extension(ROOT / name, token["sha256_lf"])
        else:
            check_entry_source(ROOT / name, token["sha256_lf"])
    assert fresh["profiles"].keys() == measured["profiles"].keys()
    for profile, results in fresh["profiles"].items():
        for row, previous in zip(results, measured["profiles"][profile], strict=True):
            assert row == dict(previous, job_id=row["job_id"], manifest_sha256=row["manifest_sha256"])
            assert re.fullmatch("[0-9a-f]{32}", row["job_id"])
            assert re.fullmatch("[0-9a-f]{64}", row["manifest_sha256"])
    assert set(measured["profiles"]) == {"full", "compact"}
    for key in ("job_id", "manifest_sha256"):
        values = [item[key] for run in (old, new, measured, fresh) for group in run["profiles"].values() for item in group]
        assert len(values) == len(set(values)) == 40
    for profile in ("full", "compact"):
        for row, before in zip(measured["profiles"][profile], new["profiles"][profile], strict=True):
            assert row == dict(before, job_id=row["job_id"], manifest_sha256=row["manifest_sha256"])
            assert re.fullmatch("[0-9a-f]{32}", row["job_id"])
            assert re.fullmatch("[0-9a-f]{64}", row["manifest_sha256"])
    assert set(new["profiles"]) == {"full", "compact"}
    for key, size in (("job_id", 32), ("manifest_sha256", 64)):
        values = [item[key] for source in (old, new) for group in source["profiles"].values() for item in group]
        assert len(values) == len(set(values)) == 20
        assert all(re.fullmatch("[0-9a-f]{%d}" % size, value) for value in values)
    for profile, records in new["profiles"].items():
        for previous, current_item in zip(old["profiles"][profile], records, strict=True):
            assert current_item == dict(previous, job_id=current_item["job_id"], manifest_sha256=current_item["manifest_sha256"])
