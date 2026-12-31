"""P09. Compare the current host findings with each original Keyword Check report."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from tests.export_notice_evidence import SERVICE_NAME, check_nonexport_service
from tests.mixed_pick_evidence import before_mixed_picks

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "docs/decisions/evidence/p09-coverage-audit"
MIXED = {
    ("unused_definition", 901, None), ("coincident_nodes", 301, 701),
    ("threshold_exceeded", 501, None), ("threshold_exceeded", 601, None),
}
EXPECTED = {
    "full": set(), "compact": MIXED, "clean": set(),
    "unused": {("unused_definition", 901, None)},
    "missing_material": {("dangling_references", 902, None), ("unused_definition", 1, None)},
    "duplicate_material": {("duplicate_ids", 1, None)},
    "missing_node": {("dangling_references", 90, None), ("solids_with_undefined_nodes", 1, None)},
    "inverted": {("inverted_or_degenerate_hexahedra", 1, None)},
    "coincident": {("coincident_nodes", 1, 70)},
    "stretched": {("threshold_exceeded", 5, None)},
}


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def originals():
    lookup = {}
    for mode, name in (("p09t1", "entry"), ("p09t2", "recipes")):
        old = json.loads((HERE / (name + ".json")).read_bytes())
        assert old["head"] == "b01da85d37537780e38dd9ed6b0ebbef50b1a003"
        for version in old["runs"]:
            assert version["cases"].keys() == EXPECTED.keys()
            for case, info in version["cases"].items():
                lookup[mode, case, version["version"]] = (
                    info["source"], info["job"], info["report_sha256"], info["check"], info["totals"],
                )
    nested = json.loads((HERE.parent / "p09-nested-check/replay-d55.json").read_bytes())
    for build in nested["builds"].values():
        for info in build["rows"]:
            label = info["profile"] + "-" + info["label"]
            lookup["nested", label, build["file_version"]] = (
                info["snapshot"], info["job"], info["findings"], info["check_status"], info["keyword_totals"],
            )
    assert len(lookup) == 120
    return lookup


def test_current_audit_preserves_exact_defect_ids_and_clean_controls():
    path = HERE / "readback-d81.json"
    assert digest(path) == "89797e957506f7533fe985972b85672628a14aa9a0cc74744f808c4a891c4ef0"
    report = json.loads(path.read_bytes())
    assert report["source"]["head"] == "76d4aff0815fcca9292c0b0eeda88cc1c5389560"
    assert report["source"]["tree"] == "51ad174a6f1248a015d1743a34d9b63bbb04b678"
    assert report["native_executed"] is report["solver_executed"] is False
    assert len(report["modules"]) == 28
    updated = HERE / "readback-d88.json"
    assert digest(updated) == "8016999d422f7c383139a1033b120cf102055659d8a6a0b3650db1005e9c9402"
    replay = json.loads(updated.read_bytes())
    assert replay["source"]["head"] == "8d347529ab5bb0f3a8c945791396e19cd263d5f5"
    assert replay["source"]["tree"] == "95ef8a989160443b20a71636855f0183eb29a328"
    assert replay["source"]["count"] == 1450
    assert replay["native_executed"] is replay["solver_executed"] is False
    assert replay["results"] == report["results"]
    assert replay["modules"].keys() == report["modules"].keys()
    assert {k for k, v in report["modules"].items() if replay["modules"][k] != v} == {
        "src/ls_prepost_mcp/domain/model/operations.py",
    }
    for module, sha in replay["modules"].items():
        if module == SERVICE_NAME:
            check_nonexport_service(ROOT / module, sha)
        else:
            assert hashlib.sha256(before_mixed_picks(ROOT / module)).hexdigest() == sha, module
    reference = originals()
    jobs = set()
    outcomes = Counter()
    for row in report["results"]:
        mode, name = row["mode"], row["name"]
        if mode == "nested":
            profile, label = name.split("-")
            assert profile in ("full", "compact") and label in ("clean", "defects")
            expected = MIXED if label == "defects" else set()
        else:
            expected = EXPECTED[name]
        assert set(row["versions"]) == {f"4.{n}.0.1" for n in range(10, 15)}
        for version, run in row["versions"].items():
            assert reference.pop((mode, name, version)) == (
                row["source"], run["job"], run["report"], run["status"], run["totals"],
            )
            assert re.fullmatch("[0-9a-f]{32}", run["job"]) and run["job"] not in jobs
            jobs.add(run["job"])
            issues = run["issues"]
            assert all(type(item[2]) is int and item[2] > 0 for item in issues)
            findings = [(kind, eid, other) for source, kind, eid, other in issues if source != "keyword_check"]
            assert len(findings) == len(expected) and set(findings) == expected
            assert run["status"] == ("failed" if expected else "passed")
            if not expected:
                assert not issues and not any(run["totals"].values())
            if name == "inverted" and version == "4.14.0.1":
                assert run["totals"]["error"] == 0
            outcomes[run["status"]] += 1
    assert not reference and len(jobs) == 120
    assert outcomes == {"passed": 30, "failed": 90}
