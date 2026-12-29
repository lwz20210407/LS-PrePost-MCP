"""Bound the missing NODFOR evidence to specific readable members, not an entire archive."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence/q06-native-binout-refresh"


def test_source_screen_keeps_ascii_and_input_cards_out_of_binary_branch_counts():
    data = (FOLDER / "nodfor-sources-d100.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(data).hexdigest() == "fe8ec9b79eed3f6dfa2d4427c0901a8bdfcdfce4c3656559b9e164c2b4b98b4c"
    index = json.loads(data)
    rows = index["raw_binout"]
    assert len(rows) == len({(row["reference"], row["member"]) for row in rows}) == 53
    assert len({row["sha256"] for row in rows}) == 52
    assert index["nodfor_binout_matches"] == sum("nodfor" in row["branches"] for row in rows) == 0
    assert Counter(row["source"] for row in rows) == {
        "9AE52/editOpeniGame": 4, "DIKol1/PP_DISK": 16, "PallavME/binout-extraction-lassodyna": 6,
        "FEMU Taylor": 5, "Renumics/mesh2vec": 1, "VIVA+": 5, "VTTI": 9, "Data4Collar": 1,
        "ansys/pyansys-heart": 1, "qd-cae/qd-cae-python": 3, "vsk1729/crashmetrics": 1, "saudbinayed/binout": 1,
    }
    for row in rows:
        assert row["branches"] and row["branches"] == sorted(set(row["branches"]))
        assert row["size"] > 0 and re.fullmatch("[0-9a-f]{64}", row["sha256"])
        assert re.search(r"binout[0-9]*$", row["member"])
        if row["reference"].startswith("https://doi.org/"):
            assert 0 <= row["crc32"] < 2**32
        else:
            assert re.fullmatch(r"https://github.com/[^/]+/[^/]+/blob/[0-9a-f]{40}/.+", row["reference"])
    assert index["viva_index"]["binout_members"] == 153
    assert len(index["viva_controls"]) == 9
    assert {row["member"] for row in index["honeycomb"]} == {
        "ls-dyna-model/1.k", "ls-dyna-model/d3hsp", "ls-dyna-model/nodfor",
    }
    assert [row["member"] for row in index["input_cards"] if row["group"]] == ["plate/includes/plate_config.k"]
