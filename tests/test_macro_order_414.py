"""Additional 4.14 run of the same A05 controls, separate from the original four releases."""

import hashlib
import json
import re
from pathlib import Path
from uuid import UUID

from examples.workflows import macro_order

EVIDENCE = Path("docs/decisions/evidence/a05-macro-order")
PRIOR = Path(macro_order.__file__).parents[2] / EVIDENCE / "runs.json"
SUPPLEMENT = Path(__file__).resolve().parents[1] / EVIDENCE / "runs-414.json"


def lf_sha(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_same_macro_order_observations_on_additional_windows_build():
    prior, extra = (json.loads(p.read_bytes()) for p in (PRIOR, SUPPLEMENT))
    assert lf_sha(SUPPLEMENT) == "66e10266b53123762b832b618a569dc4cff8ca0f3fb2b34b60fe906704999d8f"
    assert lf_sha(PRIOR) == extra["preceding_sha256_lf"]
    for key in ("base_commit", "model", "model_sha256", "source_sha256", "client_sha256_lf", "selections"):
        assert extra[key] == prior[key]
    (batch,) = extra["batches"]
    assert batch["profile"] == "compact" and batch["policy"] == "best_effort"
    assert batch["file_version"] == "4.14.0.1" and batch["trace_build"] == "2027 R1 (v4.14)"
    assert batch["executable_sha256"] == "7d3e6c93b531e439df1514922acadfc4d410831f83faa2c5a4bef1aecc427cd2"
    expected = {(r["order"], r["export_name"]): r for r in prior["batches"][-1]["runs"]}
    assert len(expected) == 6
    for row in batch["runs"]:
        old = expected.pop((row["order"], row["export_name"]))
        assert row["status"] == "succeeded"
        for key in ("position", "ready_sha256", "selection_sha256"):
            assert row[key] == old[key]
        for key in ("trace_sha256", "export_sha256"):
            assert re.fullmatch("[0-9a-f]{64}", row[key])
    assert not expected
    ids = [
        UUID(r[k])
        for b in [*prior["batches"], batch]
        for r in b["runs"]
        for k in ("macro_job_id", "prepared_job_id", "native_job_id")
    ]
    assert len(ids) == len(set(ids)) == 90
