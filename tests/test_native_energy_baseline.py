"""Historical calibration of Q12 before the extended GLSTAT channels."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence/q12-native-binout"
EXTRA = {
    "damping_energy",
    "sliding_energy",
    "spring_and_damper_energy",
    "eroded_kinetic_energy",
    "eroded_internal_energy",
    "eroded_hourglass_energy",
}


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_first_batch_explicitly_omitted_six_stored_glstat_fields():
    path = EVIDENCE / "baseline.json"
    assert digest(path) == "6c5d61c0eed43be1ca2248dccf9f258c93a9939606a5d810df908f06c4026fd8"
    data = json.loads(path.read_bytes())
    assert data["tree"] == "3585e058d232ad0d4891bda5f388fcd9694f3e8f"
    heart, bolt = (data["sources"][key] for key in ("heart", "bolt"))
    assert heart["nonzero_stored_samples"]["glstat"]["damping_energy"] == 160
    assert bolt["nonzero_stored_samples"]["glstat"]["sliding_energy"] == 967
    assert sum(row["native"]["sample_count"] for row in data["runs"]) == 91592
    for row in data["runs"]:
        native = row["native"]
        assert native["status"] == "verified_subset"
        assert row["status"] == "succeeded" and row["verdict"] == "metrics_only_no_thresholds"
        assert row["exact_f32_after_conversion"]
        assert set(native["branches"]["glstat"]["stored_components_not_compared"]) == EXTRA
        assert not EXTRA.intersection(native["branches"]["glstat"]["components"])
        assert native["branches"]["matsum"]["stored_components_not_compared"] == []
