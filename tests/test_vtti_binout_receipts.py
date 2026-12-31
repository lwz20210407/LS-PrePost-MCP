"""Two host MCP profiles, before and after the state-directory fix, on four original VTTI shards."""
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
FOLDER = ROOT / "docs/decisions/evidence/q06-vtti-binout"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def read():
    path = FOLDER / "observations.json"
    assert digest(path) == "50bdbf69b73608405d907bc8d5b2f51542dc33f3d0c5aea0a34e219152da0e22"
    assert digest(FOLDER / "report.md") == "160060b8708d0243e6af246ae05f1a06e0fef218d93096ddfde58be04e386f73"
    return json.loads(path.read_bytes())


def test_vtti_keeps_the_clock_only_branch_and_prior_catalogue_error():
    data = read()
    assert data["native_executed"] is False
    assert data["source"]["doi"] == "10.15787/VTT1/D9UA9N" and data["source"]["license"] == "CC0 1.0"
    inputs = data["source"]["sources"]
    assert [r["uncompressed"] for r in inputs] == [60142219, 28798760, 9255242, 926881]
    assert {Path(r["path"]).name: r["sha256"] for r in inputs} == data["original_sha256"]
    assert len(data["catalog"]) == len(data["state_counts"]) == 14
    assert data["catalog"]["rwforc/transducer"] == ["binout0000"]
    assert data["state_counts"]["rwforc/transducer"] == 6945
    old, current = (data["runs"][k] for k in ("red35", "green35b"))
    assert old["head"] == "455b0de94d1d8b710aef1577393015beb697bf86" and old["catalog_count"] == 6958
    assert current["head"] == "65c6664aa31bd18ea0d82a476e1b49158b7da6cd" and current["catalog_count"] == 14
    assert old["modules"].keys() == current["modules"].keys()
    assert {k for k, v in old["modules"].items() if current["modules"][k] != v} == {
        "src/ls_prepost_mcp/domain/results/mpp_shards.py"
    }
    path = FOLDER / "observations-d58.json"
    assert digest(path) == "e1a9ca22b4ca258521f0e4d92783dcb06e96090f23815e32a922090e5f9ea3d4"
    replay = json.loads(path.read_bytes())
    for key in ("task", "source", "original_sha256", "catalog", "state_counts", "native_executed"):
        assert replay[key] == data[key]
    assert replay["source_file_count"] == 258 and set(replay["runs"]) == {"m1"}
    fresh = replay["runs"]["m1"]
    assert fresh["head"] == "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd"
    assert fresh["tree"] == "44c2ceabddab922de1da85e5093cf109f612443e"
    assert fresh["modules"].keys() == current["modules"].keys()
    assert {k for k, v in current["modules"].items() if fresh["modules"][k] != v} == {
        "src/ls_prepost_mcp/domain/results/lasso_backend.py", "src/ls_prepost_mcp/server.py",
    }
    for name, checksum in current["modules"].items():
        if checksum != fresh["modules"][name]:
            blob = subprocess.check_output(["git", "show", current["head"] + ":" + name], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == checksum
        if name == "src/ls_prepost_mcp/server.py":
            # Canonical extract_database avoids the legacy parser.
            assert_server_extension(ROOT / name, fresh["modules"][name])
        else:
            blob = subprocess.check_output(["git", "show", fresh["head"] + ":" + name], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == fresh["modules"][name]
    newest = FOLDER / "observations-d68.json"
    assert digest(newest) == "0e38bf62eae19103dff182a4e507e2622dd4cd08626623b8c57529868bfeec2b"
    d68 = json.loads(newest.read_bytes())
    assert set(d68) == set(replay)
    for key in replay.keys() - {"capture_sha256", "auditor_sha256", "runs"}:
        assert d68[key] == replay[key]
    last = d68["runs"]["m1"]
    assert last["head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert last["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert last["modules"].keys() == fresh["modules"].keys()
    assert {k for k, v in last["modules"].items() if v != fresh["modules"][k]} == {
        "src/ls_prepost_mcp/domain/results/lasso_backend.py", "src/ls_prepost_mcp/server.py",
        "src/ls_prepost_mcp/service.py",
    }
    assert last["profiles"].keys() == fresh["profiles"].keys() and last["catalog_count"] == 14
    for name, token in last["modules"].items():
        if name == "src/ls_prepost_mcp/compact_server.py":
            # The two-profile capture used direct extract_database calls.
            assert_compact_direct_extension(ROOT / name, token)
        elif name == "src/ls_prepost_mcp/results_target_tools.py":
            # Bind the recorded implementation and verify the exact subsequent help-only changes.
            blob = subprocess.check_output(["git", "show", last["head"] + ":" + name], cwd=ROOT)
            assert hashlib.sha256(blob).hexdigest() == token
            check_entry_source(ROOT / name, token)
        elif name == SERVICE_NAME:
            check_nonexport_service(ROOT / name, token)
        else:
            assert digest(ROOT / name) == token
    for profile, rows in last["profiles"].items():
        for new_item, prior_item in zip(rows, fresh["profiles"][profile], strict=True):
            assert new_item == dict(prior_item, job=new_item["job"], manifest=new_item["manifest"])
    assert fresh["catalog_count"] == 14 and set(fresh["profiles"]) == {"full", "compact"}
    ids, signatures = set(), set()
    for report in (old, current, fresh, last):
        for items in report["profiles"].values():
            for item in items:
                assert re.fullmatch("[0-9a-f]{32}", item["job"])
                assert re.fullmatch("[0-9a-f]{64}", item["manifest"])
                ids.add(item["job"])
                signatures.add(item["manifest"])
    assert len(ids) == len(signatures) == 88
    for profile, items in fresh["profiles"].items():
        for seen, previous in zip(items, current["profiles"][profile], strict=True):
            assert seen == dict(previous, job=seen["job"], manifest=seen["manifest"])


def test_vtti_raw_symbols_match_every_profile_and_select_the_correct_owner():
    data = read()
    jobs, manifests = set(), set()
    for name, run in data["runs"].items():
        assert set(run["profiles"]) == {"full", "compact"}
        for profile, records in run["profiles"].items():
            old = data["runs"]["red35"]["profiles"][profile]
            assert len(records) == 11
            assert sum(r.get("count", 0) for r in records) == (52090 if name == "red35" else 59035)
            assert [r["component"] for r in records[:2]] == ["cycle", "x_force"]
            assert records[1]["status"] == "failed" and "csv_sha256" not in records[1]
            if name == "red35":
                for row in records[:2]:
                    assert row["status"] == "failed" and row["error"] == "ResultsError"
                    assert row["message_length"] == 201624 and "csv_sha256" not in row
            else:
                assert records[0]["count"] == records[0]["times"] == 6945
                assert records[0]["ids"] is None and records[0]["min"] == 1 and records[0]["max"] == 1388945
                assert records[1]["error"] == "MissingComponentError" and records[1]["message_length"] == 64
            assert records[7]["ids"] == [50, 50] and records[7]["count"] == 13890
            assert records[9]["ids"] == [50800002, 50700002] and records[9]["columns"] == [1, 0]
            assert records[10]["nonzero"] == 0 and records[10]["count"] == 695
            assert all(r["nonzero"] > 0 for r in records[2:10])
            for i, row in enumerate(records):
                jobs.add(row["job"])
                manifests.add(row["manifest"])
                assert re.fullmatch("[0-9a-f]{32}", row["job"])
                if row["status"] == "succeeded":
                    branch = "/".join(filter(None, [row["database"], row["branch"]]))
                    assert data["catalog"][branch] == [row["owner"]]
                    assert data["state_counts"][branch] == row["times"]
                    assert row["count"] == row["times"] * len(row["ids"] or [None])
                    assert row["csv_sha256"] == run["profiles"]["full"][i]["csv_sha256"]
                if i >= 2:
                    assert row["status"] == "succeeded"
                    assert row == dict(old[i], job=row["job"], manifest=row["manifest"])
    assert len(jobs) == len(manifests) == 44
