"""Offline cross-check of four host recipes and independent LS-PrePost keyword re-exports."""
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from tests.test_shell_patch_recipes import cases

DATA = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/p08-shell-replay/observations.json"
EXPECTED = {
    "detach_shells": (12, 4, {"101": [1, 10, 11, 4], "103": [4, 11, 12, 7]}),
    "smooth_shells": (9, 4, {}),
    "array_elements": (17, 6, {"105": [10, 11, 13, 12], "106": [14, 15, 17, 16]}),
    "offset_shells": (13, 5, {"105": [10, 11, 13, 12]}),
}


def test_candidate_shell_recipes_and_independent_native_exports():
    raw = DATA.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "3419fde68bc2e239e1408e402d90d552ca1dced76be9b20ab262dbc2e620c58a"
    data = json.loads(raw)
    assert set(data) == {"410", "411", "412", "413", "414"}
    assert len({v["exe"] for v in data.values()}) == 5
    outputs, jobs, times, inputs = {}, set(), [], set()
    for name, v in data.items():
        assert v["context"] == ["b01da85d37537780e38dd9ed6b0ebbef50b1a003",
                                "b6c8b9bf9fcf1ba85445f0dd9cf2046b42ec1f77",
                                "e8a4f69b9a48e6a93efd3c418a75587a222155c2be985eaf2e379cc3020b6938", 1254]
        assert v["native"] is True and v["build"] == name
        assert set(v["profiles"]) == {"compact", "full"}
        for profile, result in v["profiles"].items():
            assert set(result) == set(cases()) == set(EXPECTED)
            for operation, row in result.items():
                inputs.add(row["model"])
                assert profile == row["profile"] and operation == row["operation"]
                assert row["parameters"] == dict(cases()[operation], units="mm")
                assert re.fullmatch(f"mesh:{operation}@[a-f0-9]{{64}}", row["reference"])
                assert outputs.setdefault(operation, row["output"]) == row["output"]
                export = row["export"]
                assert export["engine_status"] == "unverified" and export["validated"] is True
                assert export["exit_code"] == 0 and export["source_modified"] is False
                nodes, shells, changed = EXPECTED[operation]
                assert row["verified"] == export["verified"] == dict(
                    nodes=nodes, shells=shells, max_error=0., dangling=False, changed_elements=changed)
                for digest in (export["artifact"], export["manifest"], row["recipe_receipt"], row["output"]):
                    assert re.fullmatch("[a-f0-9]{64}", digest)
                for job in (row["host"], export["job"]):
                    assert re.fullmatch("[a-f0-9]{32}", job) and job not in jobs
                    jobs.add(job)
                times.append((datetime.fromisoformat(export["start"]), datetime.fromisoformat(export["end"])))
    assert len(inputs) == 1 and len(set(outputs.values())) == 4
    assert len(jobs) == 80 and len(times) == 40
    times.sort()
    assert all(lo < hi for lo, hi in times)
    assert all(hi <= lo for (_, hi), (lo, _) in zip(times, times[1:]))
