"""Named SPCFORC evidence binds real Native receipts and preserves finite scope."""
import hashlib
import json
import re
import subprocess
from collections import Counter
from io import BytesIO
from pathlib import Path

from ls_prepost_mcp.domain.results.ascii_spcforc import read
from tests.history_columns_evidence import check_history_source
from tests.results_help_evidence import checked_source
from tools.current_ascii_evidence import read_current_ascii_evidence, read_historical_ascii_evidence

ROOT = Path(__file__).resolve().parents[1]


def record():
    return read_current_ascii_evidence(ROOT, "spcforc_native")


def _source_blobs(revision, paths):
    """Resolve the exact 33 committed paths in one process, including each blob ID and payload."""
    assert len(paths) == 33 and all(re.fullmatch(r"[A-Za-z0-9_./-]+", path) for path in paths)
    assert all(not Path(path).is_absolute() and ".." not in Path(path).parts for path in paths)
    queries = "".join(f"{revision}:{path}\n" for path in paths).encode("ascii")
    raw = subprocess.check_output(["git", "cat-file", "--batch"], cwd=ROOT, input=queries, timeout=15)
    stream = BytesIO(raw)
    blobs = {}
    for path in paths:
        oid, kind, size = stream.readline().decode("ascii").split()
        assert kind == "blob" and re.fullmatch("[0-9a-f]{40}", oid)
        content = stream.read(int(size))
        assert len(content) == int(size) and stream.read(1) == b"\n"
        blobs[path] = (oid, content.replace(b"\r\n", b"\n"))
    assert not stream.read()
    return blobs


def test_current_named_native_evidence_binds_recorded_product_and_test_lf():
    evidence = record()
    assert evidence["task_status"] == "partial" and evidence["verification_level"] == "limited L2"
    assert evidence["capture_working_tree_dirty"] is False
    assert evidence["current_source_snapshot"]["before_after_equal"] is True
    assert evidence["historical_counts_added_to_current"] is False
    revision = evidence["actual_capture_revision"]
    assert revision == "b01da85d37537780e38dd9ed6b0ebbef50b1a003"
    snapshot = evidence["current_source_snapshot"]
    assert snapshot["file_count"] == 1254
    assert snapshot["sha256"] == "e8a4f69b9a48e6a93efd3c418a75587a222155c2be985eaf2e379cc3020b6938"
    assert snapshot["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    host_file = ROOT / "docs/decisions/evidence/q06-view-policy-refresh/spcforc-native/host-d68.json"
    raw_host = host_file.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw_host).hexdigest() == "03b88769872e7ddf8d5be5698da8f5d0fac503be6b7eabace58df55b52cc53e4"
    host = json.loads(raw_host)
    assert host["head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741" and host["task"] == "Q06"
    assert host["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert host["native_executed"] is host["solver_executed"] is False
    assert host["prior_audit"] == "243fa7e751e21e77f592aab489c582ff578555ea3b1161a5cded541e7c3ff847"
    index = json.loads((ROOT / "docs/decisions/evidence/q06-current.json").read_bytes())
    assert host["archive"] == index["current"]["spcforc_native"]
    changed = set()
    groups = {"product_source_identity": 30, "test_source_identity": 1, "supporting_source_identity": 2}
    paths = {row["path"] for group in groups for row in evidence[group]}
    assert paths == host["source"].keys()
    blobs = _source_blobs(revision, sorted(paths))
    for group, count in groups.items():
        assert len(evidence[group]) == len({row["path"] for row in evidence[group]}) == count
        for source in evidence[group]:
            path = Path(source["path"])
            assert not path.is_absolute() and ".." not in path.parts
            raw = checked_source(ROOT / path)
            oid, original = blobs[source["path"]]
            assert len(source["git_blob_id"]) == 40 and source["git_blob_id"] == oid
            assert hashlib.sha256(original).hexdigest() == source["sha256_lf"], source["path"]
            if source["path"] == "src/ls_prepost_mcp/native_results.py":
                # SPCFORC never reads the native field table. Keep the D68 bytes bound separately.
                check_history_source(ROOT / path, host["source"][source["path"]])
                assert host["source"][source["path"]] == source["sha256_lf"]
            else:
                assert hashlib.sha256(raw).hexdigest() == host["source"][source["path"]]
            if raw != original:
                changed.add(source["path"])
            if source["path"] == "src/ls_prepost_mcp/native/versions.py":
                assert b"def require_named_view(" in raw
            else:
                assert b"require_named_view" not in raw
    assert sum(src["path"] == "src/ls_prepost_mcp/native/versions.py"
               for src in evidence["product_source_identity"]) == 1

    assert len(host["source"]) == 33
    assert changed == {"src/ls_prepost_mcp/" + name for name in (
        "post_tools.py", "service.py", "core/validation.py", "domain/model/includes.py", "native/commands.py",
        "native_results.py",
    )}
    counts = Counter()
    fresh, archived, native = set(), set(), set()
    rows = Counter()
    for new, old in zip(host["verified"], evidence["current_cases"], strict=True):
        assert new["previous"] == old["host_job_id"] and new["status"] == old["host_status"]
        assert new["kind"] == old["kind"] and new["jobs"] == [j["job_id"] for j in old["native_jobs"]]
        assert re.fullmatch("[0-9a-f]{32}", new["host"]) and re.fullmatch("[0-9a-f]{64}", new["manifest"])
        archived.add(new["previous"])
        fresh.add(new["host"])
        native.update(new["jobs"])
        counts[new["kind"]] += 1
        if new["kind"] == "missing_moments":
            assert new["host_status"] == new["status"] == "failed" and not new["jobs"]
            assert "reader_csv" not in new
            continue
        assert new["host_status"] == "succeeded" and re.fullmatch("[0-9a-f]{64}", new["reader_csv"])
        if new["kind"] == "positive":
            assert new["status"] == "succeeded" and new["reader_csv"] == old["reader_csv_sha256"]
            rows[old["batch"]] += new["samples"]
        else:
            assert new["status"] == "failed" and "samples" not in new
            assert new["error"] == {
                "wrong_code": "SPCFORC native response has a different database/component/node/state count",
                "wrong_uid": "Native force response belongs to another user ID",
            }[new["kind"]]
    assert len(fresh) == len(archived) == 26 and len(native) == 34 and fresh.isdisjoint(native | archived)
    assert rows == {"owned_named": 72, "public_named": 4004}
    assert counts == {"positive": 18, "wrong_uid": 2, "wrong_code": 2, "missing_moments": 4}


def test_current_native_positives_and_real_rejections_are_not_combined_with_history():
    evidence = record()
    cases = evidence["current_cases"]
    assert len(cases) == evidence["current_host_request_count"] == 26
    assert len({case["host_job_id"] for case in cases}) == 26
    natives = [job["job_id"] for case in cases for job in case["native_jobs"]]
    assert len(natives) == len(set(natives)) == evidence["current_native_cpp_count"] == 34
    assert sum(case["cpp_count"] for case in cases) == 34
    assert sum(case["host_status"] == "succeeded" for case in cases) == 18
    assert sum(case["host_status"] == "failed" for case in cases) == 8
    faults = [case for case in cases if case["kind"] in ("wrong_code", "wrong_uid")]
    assert len(faults) == 4 and all(case["cpp_count"] == 1 and case["host_status"] == "failed" for case in faults)
    missing = [case for case in cases if case["kind"] == "missing_moments"]
    assert len(missing) == 4 and all(case["cpp_count"] == 0 and case["host_status"] == "failed" for case in missing)
    assert {case["profile"] for case in cases} == {"4.13", "4.10"}
    own = [case for case in cases if case["batch"] == "owned_named" and case["kind"] == "positive"]
    assert len(own) == 12 and all(case["exact_native_points"] is True for case in own)
    public = evidence["public_numeric_counts"]
    assert public["compared_time_value_pairs"] == 4004
    assert public["native_pairs_all_exact"] is False
    assert public["reader_matches_independent_literal_reference_exactly"] is True
    assert public["written_zero_moment_values"] == 2000 and public["nonzero_moment_values"] == 0


def test_committed_owned_native_fixture_matches_the_measured_independent_hand_oracle():
    import json

    evidence = record()
    for asset in evidence["owned_reproduction_assets"]:
        path = ROOT / asset["repository_path"]
        assert hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == asset["sha256"]
    fixture = ROOT / "tests/data/spcforc-native/spcforc"
    oracle = json.loads((fixture.parent / "hand-oracle.json").read_text(encoding="utf8"))
    for component in evidence["named_component_mapping"]:
        parsed = read(fixture, component)
        assert parsed["time"] == oracle["time"] and parsed["ids"] == [13, 29]
        for index, node in enumerate(parsed["ids"]):
            assert [row[index] for row in parsed["values"]] == oracle["candidates"][f"{node}/{component}"]
    assert evidence["admission"]["native_source_max_bytes"] == 64 * 1024**2
    assert evidence["admission"]["host_source_max_bytes"] == 256 * 1024**2


def test_new_spcforc_capture_preserves_the_original_profile_and_job_provenance():
    data = record()
    old = read_historical_ascii_evidence(ROOT, "spcforc_native_before_abcf220")
    assert old["actual_capture_revision"] == "26dc4eaff90f7409a2a01b53ffdade7920154c47"
    assert old["current_source_snapshot"]["file_count"] == 728
    previous = read_historical_ascii_evidence(ROOT, "spcforc_native_before_7839b8b")
    assert previous["actual_capture_revision"] == "abcf22023311222e9d8dcf0f75d475f5fe6831ae"
    assert previous["current_source_snapshot"]["file_count"] == 741
    assert previous["current_source_snapshot"]["sha256"] == "dcc4c8b6f8e1c2170039b92489b64cb3e8e3f96e56380502656da7c39b4ff2dd"
    last = read_historical_ascii_evidence(ROOT, "spcforc_native_before_6101b19")
    assert last["actual_capture_revision"] == "7839b8b50921f477218a1d172d1c2895240c6ed4"
    assert last["current_source_snapshot"]["file_count"] == 744
    assert last["current_source_snapshot"]["sha256"] == "f9c4569b0c477d0475404160e0bb58438be74a28f6d0d2e8241030a7c1cad392"
    retired = read_historical_ascii_evidence(ROOT, "spcforc_native_before_416606b")
    assert retired["actual_capture_revision"] == "6101b1989e563b864760452e253db94e09db0b39"
    assert retired["current_source_snapshot"]["file_count"] == 814
    assert retired["current_source_snapshot"]["sha256"] == "86947fe726fc97f3d6d2ec9bf506fa0b42d2e6f8586d0ff412b35d420426897f"
    link = retired["superseded_native_capture"]
    assert link["path"] == "docs/decisions/evidence/q06-force-refresh/spcforc-native/evidence.json"
    assert link["sha256_lf"] == "f763c03ecaed9968ff58ad3ebcab0c8f598b42f6a78eed61187aa6793dd41908"
    for key in ("profile_observations", "public_sources", "tolerances", "historical_test_evidence",
                "current_host_outcomes", "named_component_mapping", "admission", "owned_reproduction_assets"):
        assert retired[key] == last[key]
    for field in ("test_source_identity", "supporting_source_identity"):
        assert {s["path"]: s["sha256_lf"] for s in retired[field]} == {s["path"]: s["sha256_lf"] for s in last[field]}
    before = {s["path"]: s["sha256_lf"] for s in last["product_source_identity"]}
    now = {s["path"]: s["sha256_lf"] for s in retired["product_source_identity"]}
    assert before.keys() == now.keys()
    assert {path for path in now if now[path] != before[path]} == {"src/ls_prepost_mcp/native/commands.py"}
    for current_case, prior_case in zip(retired["current_cases"], last["current_cases"], strict=True):
        for key in ("batch", "profile", "ordinal", "component", "kind", "host_status", "cpp_count",
                    "printed_node_ids", "corpus_id", "controls", "exact_native_points", "host_error"):
            assert current_case.get(key) == prior_case.get(key)
    desktop = read_historical_ascii_evidence(ROOT, "spcforc_native_before_96193f8")
    assert desktop["actual_capture_revision"] == "416606b28ef3892ebc00dad7c7cb814077178f52"
    assert desktop["current_source_snapshot"]["file_count"] == 923
    assert desktop["current_source_snapshot"]["sha256"] == "ba45c443e8e8ec36b676b7aa91ea3e40841928330bac2a2bd6c92b2047701856"
    link = desktop["superseded_native_capture"]
    assert link["path"] == "docs/decisions/evidence/q06-commands-refresh/spcforc-native/evidence.json"
    assert link["sha256_lf"] == "4792c901775f2553aafeb68cfd45517b6c4f243a0810868fd9266309eb793544"
    for key in ("profile_observations", "public_sources", "tolerances", "historical_test_evidence",
                "current_host_outcomes", "named_component_mapping", "admission", "owned_reproduction_assets"):
        assert desktop[key] == retired[key]
    for field in ("test_source_identity", "supporting_source_identity"):
        assert {s["path"]: s["sha256_lf"] for s in desktop[field]} == {s["path"]: s["sha256_lf"] for s in retired[field]}
    before = {s["path"]: s["sha256_lf"] for s in retired["product_source_identity"]}
    now = {s["path"]: s["sha256_lf"] for s in desktop["product_source_identity"]}
    assert before.keys() == now.keys()
    assert {path for path in now if now[path] != before[path]} == {"src/ls_prepost_mcp/engine/batch.py", "src/ls_prepost_mcp/engine/jobs.py", "src/ls_prepost_mcp/engine/windows_job.py", "src/ls_prepost_mcp/runner.py"}
    for current_case, prior_case in zip(desktop["current_cases"], retired["current_cases"], strict=True):
        for key in ("batch", "profile", "ordinal", "component", "kind", "host_status", "cpp_count",
                    "printed_node_ids", "corpus_id", "controls", "exact_native_points", "host_error"):
            assert current_case.get(key) == prior_case.get(key)
    database = read_historical_ascii_evidence(ROOT, "spcforc_native_before_20131ff")
    assert database["actual_capture_revision"] == "96193f8e751803798e18cda395880a4608af084b"
    assert database["current_source_snapshot"]["file_count"] == 1049
    assert database["current_source_snapshot"]["sha256"] == "ed08ff321a57eb7c93a89650eaaa1a4977bca536499a5934aacf1e2fb02b2327"
    link = database["superseded_native_capture"]
    assert link["path"] == "docs/decisions/evidence/q06-desktop-batch-refresh/spcforc-native/evidence.json"
    assert link["sha256_lf"] == "08d291a76637e07b1ad6f19bc7c368ee4566512d0409478e85ea590b468aa89d"
    for key in ("profile_observations", "public_sources", "tolerances", "historical_test_evidence",
                "current_host_outcomes", "named_component_mapping", "admission", "owned_reproduction_assets"):
        assert database[key] == desktop[key]
    for field in ("test_source_identity", "supporting_source_identity"):
        assert {s["path"]: s["sha256_lf"] for s in database[field]} == {s["path"]: s["sha256_lf"] for s in desktop[field]}
    before = {s["path"]: s["sha256_lf"] for s in desktop["product_source_identity"]}
    now = {s["path"]: s["sha256_lf"] for s in database["product_source_identity"]}
    assert before.keys() == now.keys()
    assert {path for path in now if now[path] != before[path]} == {"src/ls_prepost_mcp/core/native_log.py", "src/ls_prepost_mcp/engine/environment.py", "src/ls_prepost_mcp/results_target_tools.py"}
    for current_case, prior_case in zip(database["current_cases"], desktop["current_cases"], strict=True):
        for key in ("batch", "profile", "ordinal", "component", "kind", "host_status", "cpp_count",
                    "printed_node_ids", "corpus_id", "controls", "exact_native_points", "host_error"):
            assert current_case.get(key) == prior_case.get(key)
    inventory = read_historical_ascii_evidence(ROOT, "spcforc_native_before_28a911e")
    assert inventory["actual_capture_revision"] == "20131ff2fbde4a017b1e871f561f9405f9fcb234"
    assert inventory["current_source_snapshot"]["file_count"] == 1101
    assert inventory["current_source_snapshot"]["sha256"] == "8aa794538b025f4505905ad3e89b9a03ebfa4a333ae306bd610fc4ce2f6401eb"
    link = inventory["superseded_native_capture"]
    assert link["path"] == "docs/decisions/evidence/q06-database-refresh/spcforc-native/evidence.json"
    assert link["sha256_lf"] == "3d0bd5f46e2b48253b827d968ac6efbf0104ec7a2b31f2105b7a86dd98db6996"
    for key in ("profile_observations", "public_sources", "tolerances", "historical_test_evidence",
                "current_host_outcomes", "named_component_mapping", "admission", "owned_reproduction_assets"):
        assert inventory[key] == database[key]
    for field in ("test_source_identity", "supporting_source_identity"):
        assert {s["path"]: s["sha256_lf"] for s in inventory[field]} == {s["path"]: s["sha256_lf"] for s in database[field]}
    before = {s["path"]: s["sha256_lf"] for s in database["product_source_identity"]}
    now = {s["path"]: s["sha256_lf"] for s in inventory["product_source_identity"]}
    assert before.keys() == now.keys()
    assert {path for path in now if now[path] != before[path]} == {"src/ls_prepost_mcp/post_tools.py"}
    for current_case, prior_case in zip(inventory["current_cases"], database["current_cases"], strict=True):
        for key in ("batch", "profile", "ordinal", "component", "kind", "host_status", "cpp_count",
                    "printed_node_ids", "corpus_id", "controls", "exact_native_points", "host_error"):
            assert current_case.get(key) == prior_case.get(key)
    versioned = read_historical_ascii_evidence(ROOT, "spcforc_native_before_8efc07c")
    assert versioned["actual_capture_revision"] == "28a911eff61df31a071fc56dd2dd4b21bf409e97"
    assert versioned["current_source_snapshot"]["file_count"] == 1122
    assert versioned["current_source_snapshot"]["sha256"] == "e8a0121c55aeeca91a478c6f019a9cd41edbdf454276e2679780366fdef11ef6"
    link = versioned["superseded_native_capture"]
    assert link["path"] == "docs/decisions/evidence/q06-inventory-refresh/spcforc-native/evidence.json"
    assert link["sha256_lf"] == "589d0a5fd7f0eebbb2640df2bf950989ec2e189e2b73520a3e7cb10cf711d8c6"
    for key in ("profile_observations", "public_sources", "tolerances", "historical_test_evidence",
                "current_host_outcomes", "named_component_mapping", "admission", "owned_reproduction_assets"):
        assert versioned[key] == inventory[key]
    for field in ("test_source_identity", "supporting_source_identity"):
        assert {s["path"]: s["sha256_lf"] for s in versioned[field]} == {s["path"]: s["sha256_lf"] for s in inventory[field]}
    before = {s["path"]: s["sha256_lf"] for s in inventory["product_source_identity"]}
    now = {s["path"]: s["sha256_lf"] for s in versioned["product_source_identity"]}
    assert before.keys() == now.keys()
    assert {path for path in now if now[path] != before[path]} == {"src/ls_prepost_mcp/native/versions.py"}
    for current_case, prior_case in zip(versioned["current_cases"], inventory["current_cases"], strict=True):
        for key in ("batch", "profile", "ordinal", "component", "kind", "host_status", "cpp_count",
                    "printed_node_ids", "corpus_id", "controls", "exact_native_points", "host_error"):
            assert current_case.get(key) == prior_case.get(key)
    motion = read_historical_ascii_evidence(ROOT, "spcforc_native_before_b946e7b")
    assert motion["actual_capture_revision"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0"
    assert motion["current_source_snapshot"]["file_count"] == 1143
    assert motion["current_source_snapshot"]["sha256"] == "1669a0fcb2cbe0920f6168fcc19581925b271e0d70bd0d6f9d7e634be4d6423a"
    link = motion["superseded_native_capture"]
    assert link["path"] == "docs/decisions/evidence/q06-version-selection-refresh/spcforc-native/evidence.json"
    assert link["sha256_lf"] == "c49f71cdc56ea9576d3c64a55bfc0a2d6efb64cb22d385860665adf32e4e33de"
    for key in ("profile_observations", "public_sources", "tolerances", "historical_test_evidence",
                "current_host_outcomes", "named_component_mapping", "admission", "owned_reproduction_assets"):
        assert motion[key] == versioned[key]
    for field in ("test_source_identity", "supporting_source_identity"):
        assert {s["path"]: s["sha256_lf"] for s in motion[field]} == {s["path"]: s["sha256_lf"] for s in versioned[field]}
    before = {s["path"]: s["sha256_lf"] for s in versioned["product_source_identity"]}
    now = {s["path"]: s["sha256_lf"] for s in motion["product_source_identity"]}
    assert before.keys() == now.keys()
    assert {path for path in now if now[path] != before[path]} == {"src/ls_prepost_mcp/core/contracts.py", "src/ls_prepost_mcp/results_target_tools.py"}
    for current_case, prior_case in zip(motion["current_cases"], versioned["current_cases"], strict=True):
        for key in ("batch", "profile", "ordinal", "component", "kind", "host_status", "cpp_count",
                    "printed_node_ids", "corpus_id", "controls", "exact_native_points", "host_error"):
            assert current_case.get(key) == prior_case.get(key)
    routing = read_historical_ascii_evidence(ROOT, "spcforc_native_before_4c01270")
    assert routing["actual_capture_revision"] == "b946e7b515ffe656b47f4b25f36d8f148b241640"
    assert routing["current_source_snapshot"]["file_count"] == 1181
    assert routing["current_source_snapshot"]["sha256"] == "56e84cec7e53f2d1d6753b0d173b2165d2ae8b1bf536475063dc1daefbe1212b"
    link = routing["superseded_native_capture"]
    assert link["path"] == "docs/decisions/evidence/q06-force-motion-refresh/spcforc-native/evidence.json"
    assert link["sha256_lf"] == "6259e8c4187477033a57b337fc13aea5b02a019766c4665468787aa401a92e12"
    for key in ("profile_observations", "public_sources", "tolerances", "historical_test_evidence",
                "current_host_outcomes", "named_component_mapping", "admission", "owned_reproduction_assets"):
        assert routing[key] == motion[key]
    for field in ("test_source_identity", "supporting_source_identity"):
        assert {s["path"]: s["sha256_lf"] for s in routing[field]} == {s["path"]: s["sha256_lf"] for s in motion[field]}
    before = {s["path"]: s["sha256_lf"] for s in motion["product_source_identity"]}
    now = {s["path"]: s["sha256_lf"] for s in routing["product_source_identity"]}
    assert before.keys() == now.keys()
    assert {path for path in now if now[path] != before[path]} == {"src/ls_prepost_mcp/core/contracts.py"}
    for current_case, prior_case in zip(routing["current_cases"], motion["current_cases"], strict=True):
        for key in ("batch", "profile", "ordinal", "component", "kind", "host_status", "cpp_count",
                    "printed_node_ids", "corpus_id", "controls", "exact_native_points", "host_error"):
            assert current_case.get(key) == prior_case.get(key)
    tooling = read_historical_ascii_evidence(ROOT, "spcforc_native_before_b01da85")
    assert tooling["actual_capture_revision"] == "4c0127043e33faf7cd5dab0c10f45aeb9de580e9"
    assert tooling["current_source_snapshot"]["file_count"] == 1200
    assert tooling["current_source_snapshot"]["sha256"] == "b3701ed10dea9bfa74dff7ef0e65046f6b611e335f162c47b56d29c5e41c4be5"
    link = tooling["superseded_native_capture"]
    assert link["path"] == "docs/decisions/evidence/q06-routing-refresh/spcforc-native/evidence.json"
    assert link["sha256_lf"] == "ace7d20cc18a933d17bf82d4be382ee444e42d6de66d0784410222264c6bf4b4"
    for key in ("profile_observations", "public_sources", "tolerances", "historical_test_evidence",
                "current_host_outcomes", "named_component_mapping", "admission", "owned_reproduction_assets"):
        assert tooling[key] == routing[key]
    for field in ("test_source_identity", "supporting_source_identity"):
        assert {s["path"]: s["sha256_lf"] for s in tooling[field]} == {s["path"]: s["sha256_lf"] for s in routing[field]}
    before = {s["path"]: s["sha256_lf"] for s in routing["product_source_identity"]}
    now = {s["path"]: s["sha256_lf"] for s in tooling["product_source_identity"]}
    assert before.keys() == now.keys()
    assert {path for path in now if now[path] != before[path]} == {"src/ls_prepost_mcp/post_tools.py"}
    for current_case, prior_case in zip(tooling["current_cases"], routing["current_cases"], strict=True):
        for key in ("batch", "profile", "ordinal", "component", "kind", "host_status", "cpp_count",
                    "printed_node_ids", "corpus_id", "controls", "exact_native_points", "host_error"):
            assert current_case.get(key) == prior_case.get(key)
    link = data["superseded_native_capture"]
    assert link["path"] == "docs/decisions/evidence/q06-post-tools-refresh/spcforc-native/evidence.json"
    assert link["sha256_lf"] == "1d3007706cdc7e8ad716bb58c90bd31f80b997d9b106aaba78886b88079a7d4f"
    for key in ("profile_observations", "public_sources", "tolerances", "historical_test_evidence",
                "current_host_outcomes", "named_component_mapping", "admission", "owned_reproduction_assets"):
        assert data[key] == tooling[key]
    for field in ("test_source_identity", "supporting_source_identity"):
        assert {s["path"]: s["sha256_lf"] for s in data[field]} == {s["path"]: s["sha256_lf"] for s in tooling[field]}
    before = {s["path"]: s["sha256_lf"] for s in tooling["product_source_identity"]}
    now = {s["path"]: s["sha256_lf"] for s in data["product_source_identity"]}
    assert before.keys() == now.keys()
    assert {path for path in now if now[path] != before[path]} == {"src/ls_prepost_mcp/native/versions.py"}
    for current_case, prior_case in zip(data["current_cases"], tooling["current_cases"], strict=True):
        for key in ("batch", "profile", "ordinal", "component", "kind", "host_status", "cpp_count",
                    "printed_node_ids", "corpus_id", "controls", "exact_native_points", "host_error"):
            assert current_case.get(key) == prior_case.get(key)
    for newer, prior in ((data, tooling), (tooling, routing), (routing, motion), (motion, versioned), (versioned, inventory), (inventory, database), (database, desktop), (desktop, retired), (retired, last), (last, previous), (previous, old)):
        assert newer["superseded_native_capture"]["actual_git_revision"] == prior["actual_capture_revision"]
        assert newer["superseded_native_capture"]["included_in_current_counts"] is False
    assert data["profile_observations"] == previous["profile_observations"]
    assert data["public_sources"] == previous["public_sources"]
    assert data["tolerances"] == previous["tolerances"]
    assert data["historical_test_evidence"] == previous["historical_test_evidence"]
    assert data["public_sources"] == old["public_sources"]
    assert data["tolerances"] == old["tolerances"]
    assert data["historical_test_evidence"] == old["historical_test_evidence"]
    prior = {p["version"]: p for p in old["profile_observations"]}
    current = {p["version"]: p for p in data["profile_observations"]}
    assert set(current) == {"4.10", "4.13"}
    assert current["4.10"]["executable_sha256"] != prior["4.10"]["executable_sha256"]
    assert current["4.13"]["executable_sha256"] == prior["4.13"]["executable_sha256"]
    assert current["4.10"]["policy"] == "regression_subset" and current["4.13"]["policy"] == "primary"
    assert current["4.10"]["resource_conflict"] is True
    assert current["4.10"]["fixed_file_version"] == "4.9.0.1"
    for version, profile in current.items():
        assert profile["file_version"] == profile["product_version"] == version + ".0.1"
        assert profile["version_source"] == "file_version_resource" and profile["batch"] is True
        assert profile["configured_label_conflict"] is profile["resource_string_conflict"] is False
        assert re.fullmatch("[0-9a-f]{64}", profile["readonly_configuration_sha256"])
        cases = [case for case in data["current_cases"] if case["profile"] == version]
        assert len(cases) == 13 and sum(len(case["native_jobs"]) for case in cases) == 17

    def ids(evidence):
        cases = evidence["current_cases"]
        return {c["host_job_id"] for c in cases} | {job["job_id"] for c in cases for job in c["native_jobs"]}

    assert len(ids(data)) == len(ids(old)) == 60 and ids(data).isdisjoint(ids(old))
    assert len(ids(previous)) == 60 and ids(previous).isdisjoint(ids(old) | ids(data))
    assert len(ids(last)) == 60 and ids(last).isdisjoint(ids(old) | ids(previous) | ids(data))
    assert len(ids(retired)) == 60
    assert ids(retired).isdisjoint(ids(old) | ids(previous) | ids(last) | ids(data))
    assert len(ids(desktop)) == 60
    assert ids(desktop).isdisjoint(ids(old) | ids(previous) | ids(last) | ids(retired) | ids(data))
    assert len(ids(database)) == 60
    assert ids(database).isdisjoint(ids(old) | ids(previous) | ids(last) | ids(retired) | ids(desktop) | ids(data))
    assert len(ids(inventory)) == 60
    assert ids(inventory).isdisjoint(ids(old) | ids(previous) | ids(last) | ids(retired) | ids(desktop) | ids(database) | ids(data))
    assert len(ids(versioned)) == 60
    assert ids(versioned).isdisjoint(ids(old) | ids(previous) | ids(last) | ids(retired) | ids(desktop) | ids(database) | ids(inventory) | ids(data))
    assert len(ids(motion)) == 60
    assert ids(motion).isdisjoint(ids(old) | ids(previous) | ids(last) | ids(retired) | ids(desktop) | ids(database) | ids(inventory) | ids(versioned) | ids(data))
    assert len(ids(routing)) == 60
    assert ids(routing).isdisjoint(ids(old) | ids(previous) | ids(last) | ids(retired) | ids(desktop) | ids(database) | ids(inventory) | ids(versioned) | ids(motion) | ids(data))
    assert len(ids(tooling)) == 60
    assert ids(tooling).isdisjoint(ids(old) | ids(previous) | ids(last) | ids(retired) | ids(desktop) | ids(database) | ids(inventory) | ids(versioned) | ids(motion) | ids(routing) | ids(data))
    for field in ("capture_receipt_sha256", "raw_file_index_sha256"):
        assert len({x["independent_readback"][field] for x in (data, tooling, routing, motion, versioned, inventory, database, desktop, retired, last)}) == 10
    assert data["independent_readback"]["capture_receipt_sha256"] != last["independent_readback"]["capture_receipt_sha256"]
    assert data["independent_readback"]["raw_file_index_sha256"] != last["independent_readback"]["raw_file_index_sha256"]


def test_spcforc_independent_readback_binds_real_outputs_including_wrong_target_rejections():
    data = record()
    audit = data["independent_readback"]
    assert audit["producer_imported"] is audit["project_imported"] is False
    assert audit["native_jobs_created"] == 0 and audit["all_readback_checks_passed"] is True
    assert data["public_numeric_counts"]["nonzero_force_values"] == 1934
    assert data["public_numeric_counts"]["written_zero_force_values"] == 70
    assert data["public_numeric_counts"]["max_native_time_absolute_error"] > 0
    for batch in data["current_batches"]:
        assert batch["actual_git_revision"] == data["actual_capture_revision"]
        assert batch["all_final_guards_true"] is True and all(batch["final_guards"].values())
        assert batch["final_guard_count"] == len(batch["final_guards"]) >= 12
    for case in data["current_cases"]:
        assert len(case["native_jobs"]) == case["cpp_count"]
        assert re.fullmatch("[0-9a-f]{64}", case["host_manifest_sha256"])
        for job in case["native_jobs"]:
            assert set(job["output_sha256"]) == {"curve.csv", "curve.xy"}
            hashes = [job["manifest_sha256"], job["process_receipt_sha256"], job["commands_sha256"]]
            assert all(re.fullmatch("[0-9a-f]{64}", value) for value in hashes + list(job["output_sha256"].values()))
        if case["kind"] in ("wrong_code", "wrong_uid"):
            control, = case["controls"]
            assert case["exact_native_points"] is True
            assert (control["code"] != control["requested_code"]) == (case["kind"] == "wrong_code")
            assert (control["node"] != control["requested_node"]) == (case["kind"] == "wrong_uid")
