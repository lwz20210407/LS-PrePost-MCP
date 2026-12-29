"""Preserve the fixed workbook and measured pre-peak scope of both Q07 MCP runs."""

import hashlib
import json
import math
import re
import subprocess
from pathlib import Path

from examples.workflows import fair_train_data as source
from examples.workflows.fair_train import OUTPUTS
from tests.compact_policy_evidence import assert_compact_direct_extension
from tests.server_policy_evidence import assert_server_extension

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
    archive = proof
    replay = FOLDER / "differentiation.json"
    assert digest(replay) == "2662a94ff6722166d74a17acbf36a0f08082d2e5bf681d34f8add0b54a9a3d6c"
    proof = json.loads(replay.read_bytes())
    assert proof["actual_revision"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert proof["tree"] == "6b55cee8228233ee0e76b9e879975bb0a9be640d"
    assert proof["file_count"] == 1180 and proof["prior_lf_sha256"] == digest(path)
    assert all(proof[k] == archive[k] for k in ("source", "archive_sha256", "licence"))
    before = archive["source_sha256_lf"]
    after = proof["source_sha256_lf"]
    assert len(before) == 6 and len(after) == 11
    assert {k for k in before if before[k] != after[k]} == {"src/ls_prepost_mcp/domain/results/curves.py"}
    for old, new in zip(archive["specimens"], proof["specimens"], strict=True):
        assert dict(old, captures=new["captures"]) == new
        assert set(old["captures"]) == {"compact", "full"}
        for item in old["captures"].values():
            assert re.fullmatch("[0-9a-f]{32}", item["job"])
    captures = [x for run in (archive, proof) for row in run["specimens"] for x in row["captures"].values()]
    assert len({x["job"] for x in captures}) == len({x["manifest_sha256"] for x in captures}) == 44
    assert len(set(archive["summaries_sha256"].values())) == 2
    historical = proof
    latest = FOLDER / "server-d58.json"
    assert digest(latest) == "f738de802a184fb29dc4fd55cbda20d5e22ea677a15b6cc294a545f6a74bad91"
    proof = json.loads(latest.read_bytes())
    assert proof["actual_revision"] == "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd"
    assert proof["tree"] == "44c2ceabddab922de1da85e5093cf109f612443e"
    assert proof["file_count"] == 1282 and proof["prior_lf_sha256"] == digest(path)
    assert proof["source_snapshot_sha256"] == "c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e"
    assert all(proof[k] == historical[k] for k in ("source", "archive_sha256", "licence"))
    now = proof["source_sha256_lf"]
    assert now.keys() == after.keys()
    assert {k for k in after if now[k] != after[k]} == {"src/ls_prepost_mcp/server.py"}
    server = "src/ls_prepost_mcp/server.py"
    blob = subprocess.check_output(["git", "show", historical["actual_revision"] + ":" + server], cwd=ROOT)
    assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == after[server]
    for old, measured in zip(historical["specimens"], proof["specimens"], strict=True):
        assert dict(old, captures=measured["captures"]) == measured
        captures.extend(measured["captures"].values())
    assert len(captures) == len({x["job"] for x in captures}) == len({x["manifest_sha256"] for x in captures}) == 66
    assert len(set(historical["summaries_sha256"].values())) == 2
    for name, checksum in proof["source_sha256_lf"].items():
        if name == "src/ls_prepost_mcp/server.py":
            # Canonical curve_ops avoids the legacy parser.
            assert_server_extension(ROOT / name, checksum)
        elif name == "src/ls_prepost_mcp/compact_server.py":
            # engineering_request.call sends curve_ops through execution="direct".
            assert_compact_direct_extension(ROOT / name, checksum)
        else:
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
