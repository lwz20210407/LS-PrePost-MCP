"""Reconcile the five recorded dense corrections with the six independent contact probes."""
import json
import re
from pathlib import Path

from tests.test_dense_correction_replay import dense_input, read, sha

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/decisions/evidence/p06-dense-correction/five-builds.json"
EXPECTED = {
    "unit": (4, 1, .99999), "large": (9, 4, 10.1234), "tiny": (4, 1, 4e-5),
    "rounded": (4, 1, 9.95e-6), "dense": (144, 121, .12499), "gap": (0, 0, 0.),
}


def test_five_builds_keep_native_and_analytic_depths_separate():
    blob = FILE.read_bytes().replace(b"\r\n", b"\n")
    assert sha(blob) == "d7954580a7999980f8ccd3c911f1dce3caa1771769711c5663068449708f7c27"
    observations = json.loads(blob)
    assert observations["check"] == "2b639fafde8049342b796d389fd52a68b3f0bb22"
    assert observations["correction"] == read()["head"] == "648be4db083f78f8b7304190093100e4593787ae"
    assert observations["vectors"] == read()["vectors"]
    dump = "".join(f"{r['node']:10d}" + "".join(f"{v:16.6f}" for v in r["vector"]) + "\r\n"
                   for r in observations["vectors"]).encode("ascii")
    ids = set()
    runs = observations["runs"]
    assert set(runs) == {"410", "411", "412", "413", "414"}
    for key, result in runs.items():
        c, cases = result["correction"], result["cases"]
        assert c["version"] == f"4.{key[1:]}.0.1"
        assert c["profile"] == ("full" if key in {"410", "412", "413"} else "compact")
        assert set(cases) == set(EXPECTED) | {"cidzero"}
        assert cases["cidzero"]["status"] == "failed" and cases["cidzero"]["jobs"] == []
        for label, (na, nb, peak) in EXPECTED.items():
            check = cases[label]
            assert check["status"] == "succeeded" and check["count"] == na + nb
            assert check["peak"] == peak and check["sides"] == {"A": na, "B": nb}
            assert check["truncated"] is (na + nb > 100)
            assert len(check["jobs"]) == (2 if na + nb else 1)
            assert not check["jobs"][0]["raw"]
            for run in check["jobs"]:
                if peak:
                    text, = run["maximum"]
                    assert float(text.split(":")[-1]) == peak
                else:
                    assert not run["maximum"]
        assert (c["moved"], c["nodes"], c["solids"]) == (288, 626, 265)
        before, after = (c["stages"][stage] for stage in ("before", "after"))
        direct = cases["dense"]["jobs"][-1]
        assert before["control"]["job"] == direct["job"]
        assert before["control"]["dump"] == before["dump"] == direct["raw"] == sha(dump)
        assert before["deck"] == cases["dense"]["input"] == sha(dense_input()) != after["deck"]
        assert before["geometric_depth"] == .125 and before["native_depth"] == .12499
        assert before["exact_depth_match"] is False
        assert before["native_count"] == 265 and after["native_count"] == 0
        for name, total, count in (("a_to_b", 288, 144), ("b_to_a", 338, 121)):
            for stage, n in ((before, count), (after, 0)):
                direction = stage["directions"][name]
                assert direction["searched"] == direction["total"] == total
                assert direction["count"] == n
        assert [j["phase"] for j in c["jobs"]] == ["before", "before", "after"]
        jobs = c["jobs"] + [j for case in cases.values() for j in case["jobs"]]
        for job in jobs:
            assert job["exit_code"] == 0 and job["engine_status"] == "unverified"
            assert re.fullmatch("[a-f0-9]{64}", job["manifest"])
            for field in ("prepared", "job"):
                assert re.fullmatch("[a-f0-9]{32}", job[field]) and job[field] not in ids
                ids.add(job[field])
    assert len(ids) == 140
