"""Check all A08 shell-quality captures against the exact fixture and published templates."""
import hashlib
import json
from itertools import product
from pathlib import Path

from examples.workflows.shell_quality_reference import HEADERS

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence/a08-shell-quality"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_quality_records_and_rejections():
    group = json.loads((EVIDENCE / "observations.json").read_bytes())
    sources = json.loads((EVIDENCE / "sources.json").read_bytes())
    assert {s["case"] for s in sources} and len(sources) == 12
    assert len({s["sha256"] for s in sources}) == 10
    base = ROOT / "src/ls_prepost_mcp/native/recipes"
    assert group["templates_lf"] == {k: digest(base / k / "template.scl") for k in HEADERS}
    assert group["fixture_lf"] == digest(ROOT / "examples/native/quality/shells.k")
    runs = group["recipe_jobs"]
    extra = group["public_script_jobs"]
    assert len({r["job_id"] for r in runs + extra}) == len(runs) + len(extra) == 112
    versions = {f"4.{v}.0.1" for v in range(10, 14)}
    assert len(runs) == 64 and {c["file_version"] for c in group["captures"]} == versions
    assert {(r["version"], r["mode"], r["recipe"], r["status"]) for r in runs} == set(
        product(versions, ("c", "runc"), HEADERS, ("passed", "rejected")))
    assert sum(r.get("row_count", 0) for r in runs + extra) == 14286
    signatures = {}
    for r in runs:
        assert r["source_sha256"] == group["fixture_lf"] and r["kind"] == "recipe"
        if r["status"] == "rejected":
            invalid_edge = r["recipe"] in ("shell_corner_quality", "shell_warpage")
            assert r["part_id"] == (22 if invalid_edge else 999999)
            assert r["reason"] == ("Invalid edge length" if invalid_edge else "Missing or duplicate part")
            assert "sha256" not in r and "row_count" not in r
        else:
            assert r["part_id"] == 11 and len(r["sha256"]) == 64
            assert r["sha256"] == signatures.setdefault(r["recipe"], r["sha256"])
    assert len(extra) == 48
    index = {s["case"]: s for s in sources}
    assert {(r["case"], r["recipe"]) for r in extra} == set(product(index, HEADERS))
    for r in extra:
        src = index[r["case"]]
        assert r["source_sha256"] == src["sha256"] and r["part_id"] == src["params"]["part_id"]
        assert r["kind"] == "prepared_script" and r["status"] == "passed"
        assert r["version"] == "4.13.0.1" and r["mode"] == "c"
        assert dict(rows=r["row_count"], **r["reference"]) == src["measurements"][r["recipe"]]


def test_mcp_clients_reproduce_native_csv():
    jobs = json.loads((EVIDENCE / "observations.json").read_bytes())
    users = json.loads((EVIDENCE / "clients.json").read_bytes())
    assert len(users) == 4 and {j["recipe"] for j in users} == set(HEADERS)
    assert {(j["mode"], j["profile"]) for j in users} == {("c", "compact"), ("runc", "full")}
    assert len({j["job_id"] for j in users + jobs["recipe_jobs"] + jobs["public_script_jobs"]}) == 116
    for user in users:
        assert user["parameters"] == dict(part_id=11) and user["file_version"] == "4.13.0.1"
        assert user["status"] == "succeeded" and user["model_sha256"] == jobs["fixture_lf"]
        match, = (r for r in jobs["recipe_jobs"] if r["mode"] == user["mode"]
                  and r["version"] == user["file_version"] and r["recipe"] == user["recipe"]
                  and r["status"] == "passed")
        name = user["recipe"] + ".csv"
        assert user["sha256"] == {name: match["sha256"]}
        assert user["checks"] == {name: {k: match[k] for k in ("row_count", "sha256", "reference")}}
