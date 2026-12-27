"""P01/P09: distinguish a partial vehicle from the assembly with its load-cell wall."""
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

FILE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/p01-f250/observations.json"


def test_two_profiles_resolve_the_wall_but_refuse_unapplied_coordinate_transforms():
    raw = FILE.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "bae975028af53e22d80e01a15b100f6a89eaf54af2d2b8c3d42b84a59212f7e1"
    data = json.loads(raw)
    assert data["head"] == "648be4db083f78f8b7304190093100e4593787ae"
    assert data["native"] is data["solver"] is False
    assert data["source"]["digest"] == "5cab905ed3f82d6236a881c37a9b5b6ce5b195c587b468a7efe705c2069ccf70"
    assert {a["name"]: a["size"] for a in data["source"]["members"]} == {
        name: row["bytes"] for name, row in data["members"].items()
    }
    assert all(re.fullmatch("[0-9a-f]{64}", row["sha256"]) for row in data["members"].values())
    independent = data["independent"]
    assert independent == dict(instances=1, translation=[450, 0, 330], truck_nodes=734101, wall_nodes=512,
                               missing_alone=128, resolved_by_wall=128, shared=581)
    assert len(data["calls"]) == 8
    calls = {(c["profile"], c["model"], c["tool"]): c for c in data["calls"]}
    for row in calls.values():
        assert row["seconds"] > 0 and re.fullmatch("[a-f0-9]{64}", row["reply"])
        assert row["reply"] == calls["full", row["model"], row["tool"]]["reply"]
    for profile in ("full", "compact"):
        cases = {}
        for name in data["members"]:
            res = calls[profile, name, "model_info"]
            assert res["status"] == "succeeded"
            cases[name] = res["observed"]
        body, wall, assembly = (cases[name] for name in ("F250_ver.1.key", "128_125_lcwall.key", "Combine.key"))
        assert body["dangling"] == wall["parts"] == 128 and wall["dangling"] == assembly["dangling"] == 0
        assert body["conflicts"] == assembly["conflicts"] == 581
        assert body["conflict_preview"] == assembly["conflict_preview"] == 200
        assert body["parts"] + wall["parts"] == assembly["parts"] == 868
        assert Counter(body["elements"]) + Counter(wall["elements"]) == assembly["elements"]
        assert assembly["elements"]["*ELEMENT_SHELL"] == 694722 and assembly["elements"]["*ELEMENT_SOLID"] == 25903
        assert sum(body["joints"].values()) == sum(assembly["joints"].values()) == 45 and not wall["joints"]
        refusal = calls[profile, "Combine.key", "check_model"]
        assert refusal["status"] == "failed" and refusal["reason"] == "unapplied INCLUDE_TRANSFORM at line 6"
