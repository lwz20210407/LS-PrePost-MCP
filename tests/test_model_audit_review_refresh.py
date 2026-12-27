"""Recheck the reviewer controls after argument validation changed."""
import hashlib
import json
import re
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/p09-coverage-audit"


def test_both_profiles_reproduce_duplicate_and_limit_controls_after_contact_changes():
    for name, field, count, digest in (
        ("limits", "cases", 16, "7194d41fd1c0fb857840184800f10feaae04fac4fdc3c46d0ed371318d8f2141"),
        ("duplicates", "calls", 14, "6d97d7acfa0853efc4ae0238f2e4f8922415a528b9b34afb48d116e5bf3c369b"),
    ):
        before = json.loads((FOLDER / f"{name}-d59.json").read_bytes())
        raw = (FOLDER / f"{name}-d62.json").read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == digest
        audit = json.loads(raw)
        assert audit["head"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
        assert audit["snapshot"] == "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7"
        assert audit["native"] is False and audit["summary"] == before["summary"]
        assert len(audit[field]) == len(before[field]) == count
        for row, prior in zip(audit[field], before[field], strict=True):
            assert re.fullmatch(r"[a-f0-9]{64}", row.pop("receipt"))
            prior.pop("receipt")
            assert row == prior
