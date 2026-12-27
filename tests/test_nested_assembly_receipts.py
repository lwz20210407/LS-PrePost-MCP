"""P09 cross-check the raw nested assembly case against every published observation."""

import ast
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from tests.test_include_model_audit import assembly

ROOT = Path(__file__).resolve().parents[1]
OBS = ROOT / "docs/decisions/evidence/p09-nested-check/observations.json"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def test_nested_check_binds_exercised_entry_point_and_snapshot_producers():
    raw = OBS.read_bytes().replace(b"\r\n", b"\n")
    assert digest(raw) == "ff9a95d81bf14da0ca2bb78c2d91b751954dd0033eddbce17fe43ed7e4751c13"
    data = json.loads(raw)
    assert data["capture"] == dict(head="423dd785cc3643cf26fc22b4924ae9aa4aea6927",
                                   tree="1d4c0763199fe29c604d801498795a113d991e25",
                                   snapshot="1f5482d3c1b27231c126bbfc6c8f5de538436f3c88852ddb013c4adfc7e2448c",
                                   count=1208)
    assert data["solver"] is False and len(data["source_lf"]) == 7
    for relative, expected in data["source_lf"].items():
        body = (ROOT / relative).read_bytes().replace(b"\r\n", b"\n")
        if relative.endswith("model_target_tools.py"):
            # The shared module also contains the unrelated mesh and selection entry points.
            text = body.decode()
            fn, = (node for node in ast.walk(ast.parse(text))
                   if isinstance(node, ast.FunctionDef) and node.name == "check_model")
            body = ast.get_source_segment(text, fn).encode()
        assert digest(body) == expected, relative


def test_each_assembly_retains_inputs_findings_quality_and_native_job_identity(tmp_path):
    builds = json.loads(OBS.read_bytes())["builds"]
    assert set(builds) == {"410", "411", "412", "413", "414"}
    seen = set()
    for version, group in builds.items():
        assert group["file_version"] == f"4.{version[1:]}.0.1"
        assert all(re.fullmatch("[0-9a-f]{64}", group[k]) for k in ("executable", "binding", "report"))
        assert len(group["rows"]) == 4
        assert {(r["profile"], r["label"]) for r in group["rows"]} == {
            (p, case) for p in ("full", "compact") for case in ("clean", "defects")}
        for row in group["rows"]:
            assert re.fullmatch("[0-9a-f]{32}", row["job"]) and row["job"] not in seen
            seen.add(row["job"])
            assert all(re.fullmatch("[0-9a-f]{64}", row[k]) for k in ("manifest", "result", "findings"))
            assert datetime.fromisoformat(row["finished"]) >= datetime.fromisoformat(row["started"])
            assert row["returncode"] == 0 and row["source_modified"] is False and row["read_only"] is True
            dirty = row["label"] == "defects"
            _, expanded, originals = assembly(tmp_path, dirty)
            assert {p.name: digest(raw) for p, raw in originals.items()} == row["files"]
            assert digest(expanded) == row["snapshot"]
            assert row["ok"] is not dirty and row["nodes"] == 85 + int(dirty)
            assert row["shapes"] == [1, 1, 24] and row["hex_volume"] == 125
            assert row["shell_area"] == 1 and row["tet_volume"] == 1 / 6
            items = row["issues_by_id"]
            assert row["issues"] == len(items) == (6 if dirty else 0)
            assert row["totals"] == dict(warning=0, error=0, undefine=0, unref=2 if dirty else 0)
            if dirty:
                assert {(i["source"], i["kind"], i["entity_id"]) for i in items} == {
                    ("keyword_check", "unref", 901), ("keyword_check", "unref", 701),
                    ("check_model", "unused_definition", 901), ("exact_coordinates", "coincident_nodes", 301),
                    ("check_model", "threshold_exceeded", 501), ("check_model", "threshold_exceeded", 601)}
                pair, = (i for i in items if i["entity_id"] == 301)
                assert pair["other_id"] == 701 and pair["distance"] == 0.0
    assert len(seen) == 20
