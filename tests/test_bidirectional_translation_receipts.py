"""Archived five-build P06 translation through the two MCP entry profiles."""
import hashlib
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "docs/decisions/evidence/p06-bidirectional-replay/observations.json"
REV = "b01da85d37537780e38dd9ed6b0ebbef50b1a003"


def test_bidirectional_translation_keeps_native_counts_and_partial_reverse_coverage():
    raw = RAW.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "47bb3135faa7e4d2b26161cda1d81ecf06fe24f94127bed5b39226bc259a51ad"
    data = json.loads(raw)
    assert data["capture"] == dict(head=REV, tree="b6c8b9bf9fcf1ba85445f0dd9cf2046b42ec1f77",
                                   snapshot="e8a4f69b9a48e6a93efd3c418a75587a222155c2be985eaf2e379cc3020b6938", count=1254)
    assert data["solver"] is False and len(data["source_lf"]) == 8
    for file, digest in data["source_lf"].items():
        buf = subprocess.check_output(["git", "show", f"{REV}:{file}"], cwd=ROOT, timeout=30).replace(b"\r\n", b"\n")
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
            assert before["reverse"] == 1 and after["reverse"] == 0
            assert before["reverse_check"]["complete"] is False
            assert before["reverse_check"]["coverage"]["unsearched_slave_nodes"] == 32
            assert after["reverse_check"]["complete"] is True
            assert after["reverse_check"]["coverage"]["separated_by_bounds"] == 32
            for phase in (before, after):
                for direction, side, total, outside in [("a_to_b", "A", 26, 0), ("b_to_a", "B", 50, 32)]:
                    detail = phase["directions"][direction]
                    assert detail["total"] == total and detail["outside"] == outside
                    assert detail["searched"] == total - outside
                    pairs = phase["comparison"][direction]
                    assert len(pairs) == detail["count"]
                    assert sorted(x["node"] for x in pairs) == sorted(
                        x["node"] for x in phase["nodes"] if x["side"] == side)
                    assert all(abs(x["native_minus_host"]) <= 1.1e-5 for x in pairs)
            assert len(before["native"]) == 2 and len(after["native"]) == 1
            for item in before["native"] + after["native"]:
                assert item["job"] not in jobs and re.fullmatch("[a-f0-9]{32}", item["job"])
                assert re.fullmatch("[a-f0-9]{64}", item["manifest"])
                jobs.add(item["job"])
                intervals.append((datetime.fromisoformat(item["start"]), datetime.fromisoformat(item["end"])))
    assert len(jobs) == 30 and all(a < b for a, b in intervals)
    intervals.sort()
    assert all(left[1] <= right[0] for left, right in zip(intervals, intervals[1:]))
