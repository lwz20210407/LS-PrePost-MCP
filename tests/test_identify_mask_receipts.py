"""Reconstruct both Identify masks, including zero stress in live and deleted solids."""
import hashlib
import json
import re
import struct
from pathlib import Path

BASE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def evidence():
    raw = (BASE / "g04-paired-identify/solid-masks-79.json").read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == "09e50cd9b34b7480c4b04e412b39b99a3186454e8942bf8438941dd63fa87522"
    return json.loads(raw)


def test_stored_deletion_flags_distinguish_live_and_deleted_zero_stress():
    record = evidence()
    family = record["family_sha256"]
    assert family == "2892505469e226bce7befdbaec2de459d118d4650ae12d28a57c7bb56726a4da"
    assert family in (BASE / "q03-serial-tensors/observations-d34b.json").read_text(encoding="utf8")
    first, last = (record["values"][str(state)] for state in (1, 16))
    assert first["time"] == 0 and last["time"] == 70.02789652944806
    assert first["sxx_sha256"] == sha(bytes(5664 * 8))
    for data in (first, last):
        start = data is first
        dead = [i for lo, hi in data["deleted_id_ranges"] for i in range(lo, hi + 1)]
        assert dead == sorted(set(dead)) and all(1 <= i <= 5664 for i in dead)
        assert data["deleted"] == len(dead) == (0 if start else 614)
        assert data["deleted_sha256"] == sha(struct.pack(f"<{len(dead)}q", *dead))
        assert data["alive_zero"] == (5664 if start else 0)
        alive = [[i, 0.0] for i in range(1, 91)] if start else data["active_sample"]
        assert [i for i, _ in alive] == sorted(set(range(1, 5665)).difference(dead))[:90]
        assert all((v == 0.0) is start for _, v in alive)
        expected = {"alive": [[i, True, v] for i, v in alive]}
        if not start:
            expected["deleted"] = [[i, False, 0.0] for i in dead]
        expected["all"] = sorted(expected["alive"] + expected.get("deleted", []))
        assert data["states"].keys() == expected.keys()
        for mode, rows in expected.items():
            raw = json.dumps(rows, separators=(",", ":"), allow_nan=False).encode()
            assert data["states"][mode] == dict(rows=len(rows), first=rows[0], last=rows[-1], sha256=sha(raw))


def test_host_runs_are_independent_and_unavailable_attributes_stay_unknown():
    record = evidence()
    prior, current = record["captures"]
    assert prior["head"] == "a6dde2a55e0040b92b77af25596cbc47468134ff"
    assert current["head"] == "ecfc14c6f4c1d07c3f37e2a2da76cbe507d22858"
    entries, fields = [], {}
    for capture, states in ((prior, [16]), (current, [1, 16])):
        assert [(r["state"], r["profile"]) for r in capture["responses"]] == [
            (s, p) for s in states for p in ("full", "compact")
        ]
        for result in capture["responses"]:
            state = result["state"]
            assert result["field"]["status"] == "succeeded"
            assert fields.setdefault(state, result["npz"]) == result["npz"]
            masks = ["all", "alive"] if state == 1 else ["all", "alive", "deleted"]
            assert [item["mask"] for item in result["selectors"]] == masks
            assert all(item["status"] == "partial" for item in result["selectors"])
            entries.extend([result["field"], *result["selectors"]])
    assert fields[1] != fields[16]
    refusal = record["ambiguous_thor"]
    assert refusal["status"] == "failed" and refusal["state"] == 60
    assert refusal["error"] == dict(type="ResultsError", message="Part result IDs must be unique positive stored integers")
    entries.append(refusal)
    for key, length in (("job", 32), ("sha256", 64)):
        assert len(entries) == len({row[key] for row in entries}) == 23
        assert all(re.fullmatch(f"[a-f0-9]{{{length}}}", row[key]) for row in entries)
