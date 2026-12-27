"""Preserve the fixed workbook and measured pre-peak scope of both Q07 MCP runs."""

import hashlib
import json
import math
import re
from pathlib import Path

from examples.workflows import fair_train_data as source
from examples.workflows.fair_train import OUTPUTS

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence/q07-fair-train"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_published_pre_peak_data_and_both_interfaces():
    path = FOLDER / "observations.json"
    assert digest(path) == "6f9a2bcf9d60353d94ddf4b48f099a9aa44c7c5e23e201126fb05957b65a4715"
    proof = json.loads(path.read_bytes())
    assert proof["actual_revision"] == "923cc74ed340f41f0e1a19aa20fd43a9dbadaa25"
    assert proof["tree"] == "4407b279d0a6496501c90fb2c4e1e23aac3f4f27"
    assert proof["source"] == source.DOI and proof["archive_sha256"] == source.SHA256
    assert proof["licence"] == "CC BY 4.0" and proof["projected_files"] == 448
    for name, checksum in proof["source_sha256_lf"].items():
        assert digest(ROOT / name) == checksum
    rows = proof["specimens"]
    assert tuple(row["number"] for row in rows) == source.SPECIMENS
    assert sum(row["full_samples"] for row in rows) == 70571
    assert sum(row["selected_samples"] for row in rows) == 55736
    ids = set()
    manifests = set()
    for row in rows:
        assert set(row["captures"]) == {"compact", "full"}
        for profile in row["captures"].values():
            assert re.fullmatch("[0-9a-f]{32}", profile["job"])
            ids.add(profile["job"])
            manifests.add(profile["manifest_sha256"])
        assert row["marked_length_mm"] == 50 and row["area_mm2"] > 0
        assert row["full_samples"] - row["selected_samples"] == row["excluded_after_peak"] > 0
        assert row["interval_seconds"][1] > row["interval_seconds"][0]
        assert row["median_step_seconds"] > .019  # no 600-Hz filter claim on these samples
        assert math.isclose(row["peak_n"] / row["area_mm2"], row["peak_mpa"], rel_tol=1e-14)
        assert abs(row["peak_n"] - row["reported_peak_n"]) < .000493
        assert abs(row["peak_mpa"] - row["reported_uts_mpa"]) < .000454
        assert set(row["files_sha256"]) == set(row["independent_max_errors"]) == set(OUTPUTS)
        assert all(len(q) == 2 and 0 <= min(q) <= max(q) < 1.14e-13 for q in row["independent_max_errors"].values())
    assert len(ids) == len(manifests) == 22
    assert len({h for row in rows for h in row["files_sha256"].values()}) == 55
    assert len({row["workbook_sha256"] for row in rows}) == len({row["input_sha256"] for row in rows}) == 11
    assert len(set(proof["summaries_sha256"].values())) == 2
