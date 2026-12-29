"""Bind the two save_model MCP profiles to before-save, raw reopen and no-job rejection receipts."""
import hashlib
import json
import re
from pathlib import Path

from tests.compact_policy_evidence import assert_compact_direct_extension
from tests.embedded_registry_evidence import before_registry_guards
from tests.export_notice_evidence import (
    SERVICE_NAME,
    SERVICE_PATH,
    check_nonexport_service,
    service_before_notice,
)
from tests.version_policy_evidence import assert_version_extension

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "docs/decisions/evidence/p11-save-stdio/reopen-guard.json"
BUILDS = {f"4.{n}.0.1" for n in range(10, 15)}
TOOLS = {"compact": "lspp_run_operation", "full": "save_model"}
TYPOS = ["expected_count", "expected_part_id", "output_dir"]
COUNTS = {"nodes": 1946, "elements": 1341}
PARTS = [10, 20, 100]
PERSIST = "src/ls_prepost_mcp/domain/model/persist.py"
OLD_SAVE = "6cff650411a689c48f1d9b041dbb93cb195143f276e560ba5e206ff865b02fc1"
TARGET = "src/ls_prepost_mcp/model_target_tools.py"
BEFORE = "55da875f57854c63ef6683b8ee482973a3c32b0c09f7aa0829fa03799dafa353"


def _digest(path):
    if path == SERVICE_PATH:
        return hashlib.sha256(service_before_notice(path)).hexdigest()
    return hashlib.sha256(before_registry_guards(path)).hexdigest()


def _current():
    path = RECORD.with_name("exclusive-save.json")
    assert _digest(path) == "40a66d93b9f53a86ad7ee61a7ef56785c63e0ae3a8cc38d38014deb7fbf6865d"
    return json.loads(path.read_bytes())


def _schema():
    path = RECORD.with_name("save-schema.json")
    assert _digest(path) == "1468cf7eaee808219ac13b93065e37a6eadf9c46676621484ef558f893a21130"
    return json.loads(path.read_bytes())


def read():
    blob = RECORD.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(blob).hexdigest() == "e4df7973f2e541f3dfa70cf5df0e3ec1b99b75c6e4cb58fda597e0bcafbaf0c2"
    return json.loads(blob)


def test_save_model_stdio_five_builds_bind_source_and_preserve_previous_failure():
    record = read()
    assert record["actual_git_revision"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert record["source_tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert record["source_count"] == 1333
    assert record["source_snapshot_sha256"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    assert record["plan_sha256"] == "4ea12462b33d13d719195edd84bccfc1fe2e92c68bbffba299fcaaa4bf2dc7a0"
    assert len(record["source_identity"]) == 14
    for path, checksum in record["source_identity"].items():
        if path == "src/ls_prepost_mcp/compact_server.py":
            assert_compact_direct_extension(ROOT / path, checksum)
            continue
        if path == PERSIST:
            assert checksum == OLD_SAVE == _schema()["source_identity"][path]
            assert _current()["source_identity"][path] == _digest(ROOT / path)
            continue
        if path == TARGET:
            assert checksum == BEFORE
            assert _current()["source_identity"][path] == _digest(ROOT / path)
            continue
        if path == SERVICE_NAME:
            check_nonexport_service(ROOT / path, checksum)
            continue
        content = before_registry_guards(ROOT / path)
        assert hashlib.sha256(content).hexdigest() == checksum, path
    prior = record["prior"]
    assert prior["head"] == "8efc07c5290709cfabffbe11b0b29e7fccf75ac0"
    assert prior["native_executed"] is False
    assert set(prior["observations"]) == {"c413", "f413"}
    for profile, rows in prior["observations"].items():
        assert [r["parameter"] for r in rows] == TYPOS
        assert all(r["input_rejected_before_dispatch"] is (profile == "c413") for r in rows)
    groups = record["groups"]
    assert len(groups) == 10
    assert {(g["version"], g["profile"]) for g in groups} == {(v, p) for v in BUILDS for p in TOOLS}
    assert len({g["executable_sha256"] for g in groups}) == len(BUILDS)
    for build in BUILDS:
        pair = [g for g in groups if g["version"] == build]
        assert len({(g["config_sha256"], g["executable_sha256"]) for g in pair}) == 1
    assert len({g["schema_sha256"] for g in groups}) == 2


def test_save_model_stdio_unknown_arguments_create_no_jobs_or_outputs():
    _check_unknown_arguments(read())


def _check_unknown_arguments(record):
    for group in record["groups"]:
        fields = group["unknown_fields"]
        assert [r["field"] for r in fields] == TYPOS
        for row in fields:
            assert row["tool"] == TOOLS[group["profile"]]
            assert row["error"] is True and row["unexpected_output"] is False
            assert row["jobs_before"] == row["jobs_after"] == 0
            assert all(re.fullmatch(r"[0-9a-f]{64}", row[k]) for k in ("response_sha256", "trace_sha256"))


def test_save_model_stdio_completes_raw_reopen_or_refuses_before_writing():
    _verify_native_counts(read(), dict(COUNTS, nodes=1947), [10, 20, 101])


def _verify_native_counts(record, wrong_counts, wrong_parts):
    source = record["input_tree"]
    assert source["tree"] == "9d281ffdfffe187de61f688095cf96dcd63c35aa75169aa5234becc6e1f86528"
    assert set(source["files"]) == {"mainboltaexpl.k", "bolted_connection_a.k", "control_explicit.k", "includes.k"}
    ids = []
    receipts = []
    for group in record["groups"]:
        assert [r["case"] for r in group["requests"]] == ["valid", "count", "part"]
        for row in group["requests"]:
            ids.append(row["job_id"])
            kind = row["case"]
            expected_counts = wrong_counts if kind == "count" else COUNTS
            expected_parts = wrong_parts if kind == "part" else PARTS
            assert row["parameters"] == dict(expected_counts=expected_counts, expected_part_ids=expected_parts)
            assert row["expected"] == dict(counts=expected_counts, part_ids=expected_parts)
            expected_phases = {"before_save"}
            if kind == "valid":
                expected_phases.add("after_reopen")
                assert row["status"] == "succeeded" and row["differences"] == []
                assert row["saved_files"] == source["files"]
            else:
                assert row["status"] == "failed" and row["saved_files"] == {}
                expected = expected_counts if kind == "count" else expected_parts
                actual = COUNTS if kind == "count" else PARTS
                field = "counts" if kind == "count" else "part_ids"
                assert row["differences"] == [dict(phase="before_save", field=field, expected=expected, actual=actual)]
            assert {o["phase"] for o in row["observations"]} == expected_phases
            for obs in row["observations"]:
                ids.append(obs["job_id"])
                receipts.append(obs["engine_sha256"])
                assert obs["status"] == "succeeded" and obs["engine_status"] == "unverified"
                assert obs["returncode"] == 0 and obs["graphics"] is False and obs["pid"] > 0
                assert obs["raw_reopen"] is (obs["phase"] == "after_reopen")
                assert obs["counts"] == dict(COUNTS, states=1) and obs["part_ids"] == PARTS
    assert len(ids) == len(set(ids)) == 70
    assert len(receipts) == len(set(receipts)) == 40
    return set(ids), set(receipts)


def test_zero_count_and_empty_part_expectations_are_preserved_and_checked_before_writing():
    blob = RECORD.with_name("zero-counts.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(blob).hexdigest() == "936d99bb4d1e909ef830eccb87ce0b46831036747abb4dd5f5c9b3b7338115b2"
    latest, old = json.loads(blob), read()
    assert latest["actual_git_revision"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert latest["source_tree"] == "a65b482710788d1c2250d84d62d5384235b52ff0"
    assert latest["source_snapshot_sha256"] == "bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496"
    assert latest["plan_sha256"] == "61d9b9feeb6a4e52c780c2de874b9e5a7d2879c33a95e4743bb7d09a6aff90eb"
    assert latest["source_count"] == 1349 and latest["input_tree"] == old["input_tree"]
    assert latest["prior"] == old["prior"]
    before, after = old["source_identity"], latest["source_identity"]
    assert after.keys() - before.keys() == {"src/ls_prepost_mcp/domain/model/tree.py"}
    assert {key for key in before if before[key] != after[key]} == {"src/ls_prepost_mcp/compact_server.py"}
    for name, expected in after.items():
        if name == PERSIST:
            assert expected == OLD_SAVE == _schema()["source_identity"][name]
            assert _current()["source_identity"][name] == _digest(ROOT / name)
        elif name == TARGET:
            assert expected == BEFORE
            assert _current()["source_identity"][name] == _digest(ROOT / name)
        else:
            assert _digest(ROOT / name) == expected
    prior = {(g["version"], g["profile"]): g for g in old["groups"]}
    for group in latest["groups"]:
        first = prior.pop((group["version"], group["profile"]))
        for key in ("executable_sha256", "config_sha256", "schema_sha256"):
            assert group[key] == first[key]
    assert not prior
    _check_unknown_arguments(latest)
    original, engines = _verify_native_counts(old, dict(COUNTS, nodes=1947), [10, 20, 101])
    jobs, receipts = _verify_native_counts(latest, dict(nodes=0, elements=0), [])
    assert jobs.isdisjoint(original) and receipts.isdisjoint(engines)


def test_before_and_after_model_check_change_are_separate_equivalent_runs():
    before = RECORD.with_name("pre-model-check.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(before).hexdigest() == "717e804d2b743e3a2d64c1d30ffce8e10c4751846904e09d8ded2826115e15f1"
    old, new = json.loads(before), read()
    previous = RECORD.with_name("observations.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(previous).hexdigest() == "c41a0991821ece0a020ecccf3f7fc2c52b0595a0f780a7444fda766b5da7e3f5"
    last = json.loads(previous)
    assert last["actual_git_revision"] == "b946e7b515ffe656b47f4b25f36d8f148b241640"
    assert last["source_tree"] == "f3fdeb79e4812d94d75025cc13fa8c25a0e22401"
    assert last["source_count"] == 1181
    assert old["actual_git_revision"] == "c7e5663c553718f81328e42108cf388ac7cf07bf"
    assert old["source_tree"] == "6b55cee8228233ee0e76b9e879975bb0a9be640d"
    assert old["source_count"] == 1180
    capture = RECORD.with_name("assembly-entry.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(capture).hexdigest() == "c5a2a44535c0501cacc45aa5ff8fafbb70d33ed8fcae7b97aa4113ea9bb62a8d"
    assembly = json.loads(capture)
    assert assembly["actual_git_revision"] == "565bf203fb9d52a31c2a74469a995b75749d2b52"
    assert assembly["source_tree"] == "1b8766b823bb8d0c540e29963d7f20186c2da3e8"
    assert assembly["source_count"] == 1226
    assert assembly["source_snapshot_sha256"] == "1c7846ba41f1a3025375a80cb9d035d254c9bf37e3156708bb9abc7cdcbbeaf4"
    assert len(assembly["source_identity"]) == 14
    policy = "src/ls_prepost_mcp/native/versions.py"
    assert_version_extension(ROOT / policy, assembly["source_identity"][policy])
    guard = RECORD.with_name("output-guard.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(guard).hexdigest() == "2763a0cbbe3f314c8d8352e4f44bd6d42037e9d708dd03fe91cf45de88ac61f7"
    output = json.loads(guard)
    assert output["actual_git_revision"] == "648be4db083f78f8b7304190093100e4593787ae"
    assert output["source_tree"] == "5539dd7f3ac035c7c8cfbe19e358713a4439050a"
    assert output["source_count"] == 1286
    assert output["source_snapshot_sha256"] == "4cd698456e62e7d08a9dc6a5798407cd0c23349a9f89732956d5642c51e00e47"
    assert output["plan_sha256"] == "44c3d563fb0e14fde68998619806e40e691d5788cfbf757407fb8b1a465d41ff"
    a, b = assembly["source_identity"], output["source_identity"]
    guard = RECORD.with_name("argument-guard.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(guard).hexdigest() == "8c1d38c6a7299c872030567a0832c3e406055c76abfe1b56a64e81321fcfaa55"
    arguments = json.loads(guard)
    assert arguments["actual_git_revision"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
    assert arguments["source_tree"] == "84fa9528b71db30271b98daa337c49fe61ac10dc"
    assert arguments["source_count"] == 1295
    assert arguments["source_snapshot_sha256"] == "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7"
    assert arguments["plan_sha256"] == "bd7eb4ed1b61607e3382efd1333a1b06388ab9483039b649ef36b56a036a9dc3"
    live = arguments["source_identity"]
    current = new["source_identity"]
    assert current.keys() == live.keys()
    assert {path for path in live if live[path] != current[path]} == {
        "src/ls_prepost_mcp/domain/model/deck.py", "src/ls_prepost_mcp/domain/model/persist.py",
        "src/ls_prepost_mcp/embedded.py", "src/ls_prepost_mcp/model_save.py", "src/ls_prepost_mcp/service.py",
    }
    assert b.keys() == live.keys()
    assert {path for path in b if b[path] != live[path]} == {
        "src/ls_prepost_mcp/server.py", "src/ls_prepost_mcp/model_target_tools.py",
    }
    assert a.keys() == b.keys()
    assert {path for path in a if a[path] != b[path]} == {
        policy, "src/ls_prepost_mcp/server.py", "src/ls_prepost_mcp/model_target_tools.py",
        "src/ls_prepost_mcp/domain/model/persist.py",
    }
    for key in ("task", "input_tree", "prior", "auditor_sha256"):
        assert old[key] == last[key] == assembly[key] == output[key] == arguments[key] == new[key]
    for former, recent in ((old, last), (last, assembly)):
        prior_modules, current_modules = former["source_identity"], recent["source_identity"]
        assert current_modules.keys() == prior_modules.keys()
        assert {path for path in prior_modules if current_modules[path] != prior_modules[path]} == {
            "src/ls_prepost_mcp/model_target_tools.py"
        }
    ids, receipts = [], []
    for record in (old, last, assembly, output, arguments, new):
        for group in record["groups"]:
            for request in group["requests"]:
                ids.append(request.pop("job_id"))
                receipts.append(request.pop("result_sha256"))
                for check in request["observations"]:
                    ids.append(check.pop("job_id"))
                    receipts.append(check.pop("engine_sha256"))
                    receipts.append(check.pop("reply_sha256"))
                    assert check.pop("pid") > 0
    assert len(ids) == len(set(ids)) == 420
    assert len(receipts) == len(set(receipts)) == 660
    assert old["groups"] == last["groups"] == assembly["groups"] == output["groups"] == arguments["groups"] == new["groups"]


def test_both_save_schemas_preserve_reopen_diagnostics_across_the_five_builds():
    current = _schema()
    previous = json.loads(RECORD.with_name("zero-counts.json").read_bytes())
    assert current["actual_git_revision"] == "5e3412a86e86a682b83b30334c798104d2e32ad5"
    assert current["source_tree"] == "75dc6a763e2188c69f6e2e7442d1053b79d3720c"
    assert current["source_count"] == 1367 and current["source_snapshot_sha256"] == (
        "d052d1b8054efedda0d7fae17d925ae77aa2d01fc28a3ccb81575c962405ae82"
    )
    assert current["plan_sha256"] == "bca5ee10ce50cb30fd8d9eda8950c127a59acc4546d3aad19108e5a0408e5a77"
    assert current["auditor_sha256"] == "eb85c91536be903e101813991df03114efde9f0b70953fcbd4adc9f16d0d9c4b"
    assert current["prior"] == previous["prior"] and current["input_tree"] == previous["input_tree"]
    before, after = previous["source_identity"], current["source_identity"]
    assert len(after) == 19 and after.keys() - before.keys() == {
        "src/ls_prepost_mcp/" + n for n in (
            "operation_registry.py", "domain/model/includes.py", "data/operations.json", "workflow_runtime.py",
        )
    }
    assert {k for k in before if before[k] != after[k]} == {TARGET}
    for name, token in after.items():
        assert (OLD_SAVE if name == PERSIST else _digest(ROOT / name)) == token, name
    _check_unknown_arguments(current)
    ids, engines = _verify_native_counts(current, dict(nodes=0, elements=0), [])
    for old, wrong, parts in ((previous, dict(nodes=0, elements=0), []), (read(), dict(COUNTS, nodes=1947), [10, 20, 101])):
        prior_ids, prior_engines = _verify_native_counts(old, wrong, parts)
        assert ids.isdisjoint(prior_ids) and engines.isdisjoint(prior_engines)
    _check_output_and_groups(previous, current, schema_changed=True)


def _check_output_and_groups(previous, current, *, schema_changed):
    old_groups = {(g["version"], g["profile"]): g for g in previous["groups"]}
    assert len(old_groups) == 10
    assert len({g["schema_sha256"] for g in current["groups"]}) == 2
    for group in current["groups"]:
        prior = old_groups.pop((group["version"], group["profile"]))
        assert (group["schema_sha256"] != prior["schema_sha256"]) is schema_changed
        for key in ("config_sha256", "executable_sha256"):
            assert group[key] == prior[key]
        for row in group["requests"]:
            folder = f"jobs/{row['job_id']}/deck"
            assert row["source_unchanged"] is True
            assert row["output"] == (folder + "/mainboltaexpl.k" if row["case"] == "valid" else None)
            for obs in row["observations"]:
                assert obs["elapsed_seconds"] > 0
                reopened = obs["phase"] == "after_reopen"
                assert obs["raw_reopen"] is reopened
                expected = dict(cwd=folder, load_name="mainboltaexpl.k", normalized=False)
                assert obs["input_open"] == (expected if reopened else None)
    assert not old_groups


def test_exclusive_publish_preserves_both_save_interfaces_and_five_builds():
    current, previous = _current(), _schema()
    assert current["actual_git_revision"] == "a6dde2a55e0040b92b77af25596cbc47468134ff"
    assert current["source_tree"] == "be2ab9229f102e3fc7f9c220a7ad6f9c835c8a5b"
    assert current["source_count"] == 1381 and current["source_snapshot_sha256"] == (
        "29726996091591bd0f262cab244e1126d9ae3facea7c022f40c761a635c75734"
    )
    assert current["plan_sha256"] == "ef6668138e1e8f8e94ee451c0ae850a803c0036ebf7d4ba398ad7f7d98e2cf23"
    for key in ("input_tree", "task", "auditor_sha256", "prior"):
        assert current[key] == previous[key]
    before, after = previous["source_identity"], current["source_identity"]
    assert len(after) == 19 and before.keys() == after.keys()
    assert {name for name in after if after[name] != before[name]} == {PERSIST}
    assert before[PERSIST] == OLD_SAVE
    for name, token in after.items():
        assert _digest(ROOT / name) == token, name
    _check_unknown_arguments(current)
    _check_output_and_groups(previous, current, schema_changed=False)
    ids, engines = _verify_native_counts(current, dict(nodes=0, elements=0), [])
    zero = json.loads(RECORD.with_name("zero-counts.json").read_bytes())
    for old in (previous, zero, read()):
        counts = dict(COUNTS, nodes=1947) if old["source_count"] == 1333 else dict(nodes=0, elements=0)
        parts = [10, 20, 101] if old["source_count"] == 1333 else []
        prior_ids, prior_engines = _verify_native_counts(old, counts, parts)
        assert ids.isdisjoint(prior_ids) and engines.isdisjoint(prior_engines)
