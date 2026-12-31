"""Archived five-build P06 translation through the two MCP entry profiles."""
import ast
import hashlib
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "docs/decisions/evidence/p06-direct-translation/observations.json"
REV = "d51793f69de4d1d9583213d4cfa2b663af6d2208"


def test_two_mcp_profiles_repeat_a_single_explicit_translation_on_five_builds():
    raw = RAW.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "13751501ab9fd3f19205048c1ec0c42a7bab28805288f62addb4935be54cd21b"
    data = json.loads(raw)
    assert data["capture"] == dict(head=REV, tree="16b391224304c4fc7207ba75297a7f4e58b4cd15",
                                   snapshot="2b9bbd97f91ad04e5c709dff618d5ebae3e9fd325b534221389f560878666dba", count=1212)
    assert data["solver"] is False and len(data["source_lf"]) == 8
    for file, digest in data["source_lf"].items():
        buf = subprocess.check_output(["git", "show", f"{REV}:{file}"], cwd=ROOT, timeout=30).replace(b"\r\n", b"\n")
        if file.endswith("model_target_tools.py"):
            text = buf.decode()
            buf = "\n".join(ast.get_source_segment(text, n) for n in ast.walk(ast.parse(text))
                            if isinstance(n, ast.FunctionDef) and n.name in ("mesh_ops", "check_model")).encode()
        assert hashlib.sha256(buf).hexdigest() == digest
    jobs, intervals = set(), []
    assert set(data["builds"]) == {"410", "411", "412", "413", "414"}
    for key, build in data["builds"].items():
        assert build["build"] == f"4.{key[1:]}.0.1" and set(build["profiles"]) == {"full", "compact"}
        for run in build["profiles"].values():
            assert run["source"] == run["backup"] != run["candidate"]
            assert run["part"] == 2 and run["vector"] == [0, 0, .6]
            assert run["moved"] == list(range(101, 128)) and run["max_error"] == 0 < run["tolerance"]
            before, after = run["before"], run["after"]
            assert before["host"] == 9 and before["maximum"] == .399997
            assert [(v["side"], v["node"]) for v in before["nodes"]] == [("B", 38)] + [("A", i) for i in range(101, 110)]
            assert all(v["depth"] > 0 for v in before["nodes"])
            assert after["host"] == after["maximum"] == 0 and not after["nodes"]
            assert len(before["native"]) == 2 and len(after["native"]) == 1
            for item in before["native"] + after["native"]:
                assert item["job"] not in jobs and re.fullmatch("[a-f0-9]{32}", item["job"])
                assert re.fullmatch("[a-f0-9]{64}", item["manifest"])
                jobs.add(item["job"])
                intervals.append((datetime.fromisoformat(item["start"]), datetime.fromisoformat(item["end"])))
    assert len(jobs) == 30 and all(a < b for a, b in intervals)
    intervals.sort()
    assert all(left[1] <= right[0] for left, right in zip(intervals, intervals[1:]))
