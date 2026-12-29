"""P06.4 independent readback of the direct correction and explicit edit workflow."""

import hashlib
import json
import math
import re
from datetime import datetime
from pathlib import Path

ARCHIVE = Path(__file__).parents[1] / "docs/decisions/evidence/p06-bidirectional-replay/explicit-d59.json"
PROGRAMS = [
    "67ea20eb33b1045720493c09108ce71583a9feb0741c4e2864079e79b2149f10",
    "ea4f7ae376939c3fa752a1db01f545a2c11ca423a7ebaaa6d81184bc70fa1ec7",
]


def load():
    raw = ARCHIVE.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "3fb3822939f30eb66b413fce065c86c01429fa8d48ad96d9afee63ef397ac5bb"
    data = json.loads(raw)
    assert data["head"] == "648be4db083f78f8b7304190093100e4593787ae"
    assert data["snapshot"] == "4cd698456e62e7d08a9dc6a5798407cd0c23349a9f89732956d5642c51e00e47"
    return data


def test_native_vectors_and_explicit_copy_checks():
    data = load()
    vectors = data["vectors"]
    assert vectors["after"] == []
    assert [r["node"] for r in vectors["before"]] == [38, *range(101, 110)]
    for row in vectors["before"]:
        assert row["side"] == ("B" if row["node"] == 38 else "A")
        assert math.hypot(*row["vector"]) == row["depth"]
        assert abs(row["depth"] - 0.4) < 0.000011
        assert row["vector"] == [0, 0, row["depth"] * (1 if row["side"] == "B" else -1)]
    for row in data["observations"]:
        assert row["source"] == "b861085db240dc94558d2f0dd8df151805b3caf8106003a41a4de94dadab3ec8"
        assert row["output"] == "86762707480d87084203a559b7e126f60baeb2192ee779b91fbfc7fea34d2a30"
        assert row["move"] == 27 and not row["separate_names"]
        assert row["reported_max_error"] == (0.0 if row["workflow"] else 3.3306690738754696e-16)


def test_all_five_versions_and_distinct_sequential_checks():
    data = load()
    versions = data["versions"]
    assert set(versions) == {"410", "411", "412", "413", "414"}
    for key in ("sha256", "private_config"):
        assert len({v[key] for v in versions.values()}) == 5
    expected = {
        (f"4.{v[1:]}.0.1", p, w)
        for v in versions for p in ("full", "compact")
        for w in ((False, True) if v in ("413", "414") else (False,))
    }
    cases = data["observations"]
    assert len(cases) == 14 and {(r["version"], r["profile"], r["workflow"]) for r in cases} == expected
    timings, ids = [], set()
    for item in cases:
        for phase, count in (("before", 10), ("after", 0)):
            stage = item["stages"][phase]
            assert stage["count"] == count
            assert [s["program_sha256"] for s in stage["passes"]] == (PROGRAMS if count else PROGRAMS[:1])
            for run in stage["passes"]:
                assert run["file_version"] == item["version"] and run["count"] == count
                assert run["max_depth"] == (0.399997 if count else 0)
                for name in ("manifest", "log_sha256", "commands"):
                    assert re.fullmatch(r"[0-9a-f]{64}", run[name])
                assert re.fullmatch(r"[0-9a-f]{32}", run["job_id"])
                ids.add(run["job_id"])
                timings.append((datetime.fromisoformat(run["start"]), datetime.fromisoformat(run["end"])))
    timings.sort()
    assert len(timings) == len(ids) == 42
    assert all(a < b for a, b in timings)
    assert all(first[1] <= second[0] for first, second in zip(timings, timings[1:]))


def test_delivered_files_have_distinct_names_and_match_the_verified_geometry():
    old = load()
    raw = ARCHIVE.with_name("explicit-d62.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "7d452c192740c40508ff29736718fede7072da40ce716e497403b9ebbb1ed7fb"
    current = json.loads(raw)
    assert current["head"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
    assert current["snapshot"] == "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7"
    assert current["versions"] == old["versions"] and current["vectors"] == old["vectors"]
    baseline = [r for r in old["observations"] if not r["workflow"]]
    jobs = {p["job_id"] for row in old["observations"] for stage in row["stages"].values() for p in stage["passes"]}
    timings = []
    assert len(baseline) == len(current["observations"]) == 10
    for row, previous in zip(current["observations"], baseline, strict=True):
        assert row["separate_names"] and not row["workflow"]
        for name in ("profile", "version", "source", "output", "move", "reported_max_error"):
            assert row[name] == previous[name]
        for step, count in (("before", 10), ("after", 0)):
            stage = row["stages"][step]
            assert stage["count"] == count
            assert [p["program_sha256"] for p in stage["passes"]] == (PROGRAMS if count else PROGRAMS[:1])
            for run in stage["passes"]:
                assert run["job_id"] not in jobs and re.fullmatch("[0-9a-f]{32}", run["job_id"])
                jobs.add(run["job_id"])
                assert run["file_version"] == row["version"] and run["count"] == count
                assert run["max_depth"] == (0.399997 if count else 0)
                for name in ("manifest", "log_sha256", "commands"):
                    assert re.fullmatch(r"[0-9a-f]{64}", run[name])
                timings.append((datetime.fromisoformat(run["start"]), datetime.fromisoformat(run["end"])))
    timings.sort()
    assert len(jobs) == 72 and len(timings) == 30 and all(a < b for a, b in timings)
    assert all(a[1] <= b[0] for a, b in zip(timings, timings[1:]))
