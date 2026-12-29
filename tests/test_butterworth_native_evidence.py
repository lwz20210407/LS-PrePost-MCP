"""Current native claims must remain tied to the code and tests actually executed."""
import hashlib
import itertools
import json
import subprocess

import pytest

from tests.version_policy_evidence import before_binout_policy


def evidence(root, name="q07-filter-commands"):
    folder = root / "docs/decisions/evidence" / name
    return folder, json.loads((folder / "evidence.json").read_text(encoding="utf8"))


def test_butterworth_native_records_are_complete_and_strict(pytestconfig):
    folder, data = evidence(pytestconfig.rootpath, "q07-desktop-batch-refresh")
    assert data["native_executed"]
    assert len(data["runs"]) == 2
    prior = data["prior_evidence"]
    assert prior["path"] == "docs/decisions/evidence/q07-node-averaging-refresh/evidence.json"
    raw = (pytestconfig.rootpath / prior["path"]).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == prior["git_lf_sha256"]
    latest = json.loads(raw)
    assert {run["actual_git_revision"] for run in data["runs"]} == {"416606b28ef3892ebc00dad7c7cb814077178f52"}
    assert len(latest["runs"]) == 2
    for run in data["runs"]:
        old, = (r for r in latest["runs"] if r["executable"]["version"] == run["executable"]["version"])
        assert old["executable"] == run["executable"]
        assert {c["source_config_sha256"] for c in old["cases"]} == {c["source_config_sha256"] for c in run["cases"]}
        for field in ("product_source_identity", "test_source_identity"):
            a = {r["path"]: r["git_blob_id"] for r in run[field]}
            b = {r["path"]: r["git_blob_id"] for r in old[field]}
            assert a.keys() == b.keys()
            changed = {p for p in a if a[p] != b[p]}
            assert changed == ({"src/ls_prepost_mcp/engine/batch.py"} if field == "product_source_identity" else set())
    prior = latest["prior_evidence"]
    assert prior["path"] == "docs/decisions/evidence/q07-include-compatibility-refresh/evidence.json"
    raw = (pytestconfig.rootpath / prior["path"]).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == prior["git_lf_sha256"]
    previous = json.loads(raw)
    history = latest["runs"] + previous["runs"]
    baseline = previous["prior_evidence"]
    assert baseline["path"] == "docs/decisions/evidence/q07-butterworth-native/evidence.json"
    original = (pytestconfig.rootpath / baseline["path"]).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(original).hexdigest() == baseline["git_lf_sha256"]
    keys = [(r["actual_git_revision"], r["executable"]["version"], c["headless_job"]["job_id"])
            for r in data["runs"] + history for c in r["cases"]]
    assert len(set(keys)) == len(keys) == 120
    digests = {c["headless_job"]["engine_receipt_sha256"] for r in data["runs"] for c in r["cases"]}
    assert len(digests) == 40
    assert digests.isdisjoint(c["headless_job"]["engine_receipt_sha256"] for r in latest["runs"] for c in r["cases"])
    assert {r["executable"]["version"] for r in data["runs"]} == {"4.10", "4.13"}
    expected = set(itertools.product(
        ["short_impulse", "sine_mix", "offset_step", "impact_ringdown"], [60, 600], ["s", "ms"]))
    for run in data["runs"]:
        assert run["validity"] == "current" and run["passed"] == 20
        matching = [x for x in history if x["executable"]["version"] == run["executable"]["version"]]
        assert len(matching) == 2
        for previous in matching:
            assert set(run["test_ids"]) == set(previous["test_ids"])
            for section in ("test_source_identity", "product_source_identity"):
                assert {x["path"] for x in previous[section]} <= {x["path"] for x in run[section]}
        text = (folder / run["report"]).read_text(encoding="utf8")
        assert hashlib.sha256(text.encode()).hexdigest() == run["report_sha256"]
        assert run["passed"] == len(run["cases"]) == len(run["test_ids"])
        assert run["failed"] == run["skipped"] == 0 and run["full_record"]
        assert not run["working_tree_dirty"]
        assert run["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
        bw = [c for c in run["cases"] if "case" in c]
        assert {(c["case"], c["nominal_frequency_hz"], c["time_unit"]) for c in bw} == expected
        for case in run["cases"]:
            job = case["headless_job"]
            assert job["pid"] > 0 and job["returncode"] == 0
            assert job["timed_out"] is False and job["graphics"] is False
            assert case["actual_git_revision"] == run["actual_git_revision"]
            assert case["executable"] == run["executable"] and case["verdict"] == "agrees"
            comparison = case if "case" in case else case["comparisons"]["lsprepost"]
            assert comparison["rtol"] == 2e-5 and comparison["atol"] > 0
            assert case["trailing_option"] == 0
        assert run["product_source_identity"] and run["test_source_identity"]


@pytest.mark.parametrize("name, previous_name, revision, checksum, snapshot, changed", [
    ("q07-config-isolation-refresh", "q07-desktop-batch-refresh",
     "46faa7f5fd99313f903b0250a0740d05c4309f7f",
     "b032c4e8a1fcb87755901bb4e551c78e84e57cad3b8b6a71d757d663556cc269",
     "dfb83761a6d508b1b25195dcc258cdd768d0bc1721d6f5018e374dd1ce454fbe",
     "src/ls_prepost_mcp/engine/environment.py"),
    ("q07-version-selection-refresh", "q07-config-isolation-refresh",
     "28a911eff61df31a071fc56dd2dd4b21bf409e97",
     "224e469b6862736c1a44fa1baa60b91e4c3c5fd0abeb061801ffc9b572bbbbc8",
     "e8a0121c55aeeca91a478c6f019a9cd41edbdf454276e2679780366fdef11ef6",
     "src/ls_prepost_mcp/native/versions.py"),
    ("q07-differentiation-refresh", "q07-version-selection-refresh",
     "c7e5663c553718f81328e42108cf388ac7cf07bf",
     "c65638f45527b4d7662bf3c42db9b827878cf12e2337959272066bcb66a788b7",
     "82ac3fe02007a027ca8170915a4d91764c22061d2d87b148f4a9a1cc0cb42067",
     "src/ls_prepost_mcp/domain/results/curves.py"),
    ("q07-named-view-refresh", "q07-differentiation-refresh",
     "4d79ca460f6dce8b0ed78c5a3ecfb5897a417864",
     "d7afc5a1435e03b0a9a96de3b530af77dd2c79ca97fba47d0028eb1a0cb047cb",
     "91aa7c3cf63053c8399747cf163605b68cd9b92b2e2e391ca94871cc0a426ba0",
     "src/ls_prepost_mcp/native/versions.py"),
    ("q07-filter-commands", "q07-named-view-refresh",
     "ee5d35c810e1eec60c47a9795940f082dfe33741",
     "4e700921418cf2a1a4cd843ed5ca185ea16a685e3da2985b2d0431393b453548",
     "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1",
     "src/ls_prepost_mcp/native/commands.py"),
])
def test_config_isolation_refresh_preserves_each_input_result_and_mismatch(
        pytestconfig, name, previous_name, revision, checksum, snapshot, changed):
    root = pytestconfig.rootpath
    folder, data = evidence(root, name)
    previous, old = evidence(root, previous_name)

    def digest(path):
        return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()

    assert digest(folder / "evidence.json") == checksum
    path = previous / "evidence.json"
    assert data["prior_evidence"] == dict(path=path.relative_to(root).as_posix(), git_lf_sha256=digest(path),
                                          revision=revision)
    assert data["native_executed"] and len(data["runs"]) == 2
    assert {r["executable"]["version"] for r in data["runs"]} == {"4.13", "4.10"}
    receipts = {c["headless_job"]["engine_receipt_sha256"] for r in old["runs"] for c in r["cases"]}
    assert len(receipts) == 40
    for run in data["runs"]:
        before, = [r for r in old["runs"] if r["executable"] == run["executable"]]
        assert run["actual_git_revision"] == revision and run["validity"] == "current"
        assert run["source_snapshot_sha256"] == snapshot
        assert run["test_ids"] == before["test_ids"] and run["full_record"] and not run["working_tree_dirty"]
        assert run["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
        assert run["report_sha256"] == digest(folder / run["report"])
        assert run["passed"] == len(run["cases"]) == len(run["test_ids"]) == 20
        assert run["failed"] == run["skipped"] == 0 and sum(c["samples"] for c in run["cases"]) == 68180
        for field in ("product_source_identity", "test_source_identity"):
            earlier = {s["path"]: s["git_blob_id"] for s in before[field]}
            current = {s["path"]: s["git_blob_id"] for s in run[field]}
            assert earlier.keys() == current.keys() and len(current) == len(run[field])
            expected = {changed} if field == "product_source_identity" else set()
            assert {p for p in current if current[p] != earlier[p]} == expected
        for case, prior in zip(run["cases"], before["cases"], strict=True):
            assert case["actual_git_revision"] == revision and case["verdict"] == "agrees"
            # All samples, endpoints, coefficients, controls and failed alternative profiles stay comparable.
            assert dict(case, actual_git_revision=prior["actual_git_revision"], headless_job=prior["headless_job"]) == prior
            job = case["headless_job"]
            assert job["job_id"] == prior["headless_job"]["job_id"] and job["pid"] > 0
            assert not job["timed_out"] and not job["graphics"] and job["returncode"] == 0
            assert 1 <= job["worst_sample"] <= case["samples"] and 0 <= job["maximum_error_ratio"] <= 0.204391
            assert job["engine_receipt_sha256"] not in receipts
            receipts.add(job["engine_receipt_sha256"])
            if "comparisons" in case:
                assert case["comparisons"]["lsprepost"]["agrees"]
                assert all(not case["comparisons"][profile]["agrees"] for profile in ("constant", "odd"))
    assert len(receipts) == 80


def test_butterworth_current_evidence_is_bound_to_product_and_test_blobs(pytestconfig):
    root = pytestconfig.rootpath
    _, data = evidence(root)
    state = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=root,
                           capture_output=True, text=True)
    if state.returncode or state.stdout.strip() == "true":
        pytest.skip("Historical source binding requires a complete Git checkout")
    _, prior = evidence(root, "q07-desktop-batch-refresh")
    _, isolated = evidence(root, "q07-config-isolation-refresh")
    _, differential = evidence(root, "q07-differentiation-refresh")
    _, versioned = evidence(root, "q07-version-selection-refresh")
    units = data["units_identity"]
    assert units["path"] == "src/ls_prepost_mcp/units.py"
    blob = (root / units["path"]).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(blob).hexdigest() == units["sha256_lf"]
    revision = data["runs"][0]["actual_git_revision"]
    stored = subprocess.check_output(["git", "rev-parse", revision + ":" + units["path"]], cwd=root, text=True)
    assert stored.strip() == units["git_blob_id"]
    _, named = evidence(root, "q07-named-view-refresh")
    history = named["runs"] + differential["runs"] + versioned["runs"] + isolated["runs"] + prior["runs"]
    for run in data["runs"] + history:
        for source in run["product_source_identity"] + run["test_source_identity"]:
            historical = subprocess.check_output(
                ["git", "rev-parse", run["actual_git_revision"] + ":" + source["path"]], cwd=root, text=True)
            assert historical.strip() == source["git_blob_id"]
            if run in data["runs"]:
                if source["path"] == "src/ls_prepost_mcp/native/versions.py":
                    recorded = subprocess.check_output(["git", "cat-file", "blob", historical.strip()], cwd=root)
                    assert recorded == before_binout_policy(root / source["path"])
                else:
                    current = subprocess.run(["git", "hash-object", "--path=" + source["path"], source["path"]],
                                             cwd=root, check=True, capture_output=True, text=True)
                    assert current.stdout.strip() == source["git_blob_id"], source["path"]
