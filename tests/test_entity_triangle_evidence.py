"""G04 host evidence stays tied to its recorded product code and scope."""
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREVIOUS = ROOT / "docs/decisions/evidence/g04-entity-query-refresh"
DIRECTORY = ROOT / "docs/decisions/evidence/g04-result-surface-refresh"


def record():
    return json.loads((DIRECTORY / "evidence.json").read_text(encoding="utf8"))


def test_triangle_replay_preserves_original_baseline_and_clean_source():
    old = DIRECTORY.parent / "g04-keyword-triangles"
    raw = (old / "evidence.json").read_bytes().replace(b"\r\n", b"\n")
    report = (old / "report.md").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "ffe631a2bc0da86ba8f73083c007279506226cb2e3d51d1d5d1719b59e731d17"
    assert hashlib.sha256(report).hexdigest() == "8f7f32e3f41caabc8f715d1b9178235f8ff559e60062e533fbd59dbf24b4c088"
    current = record()
    assert current["baseline"] == json.loads(raw)["baseline"]
    for group, passed, skipped in (("clean_run", 46, 1), ("sdk_absence_simulation", 1, 30)):
        run = current[group]
        assert run["actual_git_revision"] == current["actual_git_revision"]
        assert run["before_manifest_sha256"] == run["after_manifest_sha256"]
        assert (run["passed"], run["skipped"], run["errors"], run["failed"]) == (passed, skipped, 0, 0)


def test_triangle_host_record_has_current_portable_product_and_test_sources():
    mesh = DIRECTORY.parent / "g04-mesh-identity"
    owners = DIRECTORY.parent / "g04-endpoint-owners"
    _check_replay(mesh, DIRECTORY, "src/ls_prepost_mcp/domain/model/operations.py",
                  "ce81fce07c8b75bfe745ef0b769fbaea2a6fd576", 1071,
                  "0a3252ab879a43a625939459a7797843544ebe7a38526b65b38ce1012515576a")
    _check_replay(owners, mesh, "src/ls_prepost_mcp/entity_query.py",
                  "76a39ca33175919c4687caa6ad59f5d7af8fdf6f", 1085,
                  "661546d1b1a26d7c31dd4fd0714c3be929608a397f340b525e379f302bf44638")
    inventory = DIRECTORY.parent / "g04-set-inventory"
    raw = (inventory / "evidence.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "3fcf43b892fad9e0a047af52f5e813438557d659b82a021afd9da2424eb00588"
    current = _check_replay(inventory, owners, "src/ls_prepost_mcp/domain/model/operations.py",
                            "0e1c2ddb6ad22bdf036c151be5ca2b97acb51a27", 1107,
                            "29f755c5d77ae2f93974393747385c033665ee97c4da4a9a92c92545432fe808")
    previous = json.loads((owners / "evidence.json").read_bytes())
    assert current["sdk_absence_simulation"]["job_id"] != previous["sdk_absence_simulation"]["job_id"]
    scope = DIRECTORY.parent / "g04-part-scope"
    raw = (scope / "evidence.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "0af42bda01375130e40f15ca9ce05b6269249fa1879ce90cb86c2032f23d3bb3"
    changed = {"src/ls_prepost_mcp/domain/model/operations.py", "src/ls_prepost_mcp/domain/model/selectors.py",
               "src/ls_prepost_mcp/entity_query.py"}
    current = _check_replay(scope, inventory, changed, "612b716bdc6fc79ab7f228a440b8d74fa89a3c64", 1116,
                            "85f36d1c03402f719fd277fe48f967d5066e4ff84140e69efca63fed4d9668bb")
    predicate = DIRECTORY.parent / "g04-feature-predicate"
    raw = (predicate / "evidence.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "47dd1d3acdf544fe86a86daa3c7ff2ce413f7edf7a3d23c32b645e41cd52287f"
    changed = {"src/ls_prepost_mcp/core/contracts.py", "src/ls_prepost_mcp/domain/model/selectors.py"}
    current = _check_replay(predicate, scope, changed, "8efc07c5290709cfabffbe11b0b29e7fccf75ac0", 1143,
                            "1669a0fcb2cbe0920f6168fcc19581925b271e0d70bd0d6f9d7e634be4d6423a")
    segment = DIRECTORY.parent / "g04-segment-scope"
    raw = (segment / "evidence.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "d1711d88b0cac8a7cae2e56f2bed82f544bf5123cd09c62c085f31daf634506e"
    changed = {
        "src/ls_prepost_mcp/core/contracts.py",
        "src/ls_prepost_mcp/domain/model/deck.py",
        "src/ls_prepost_mcp/domain/model/geometry.py",
        "src/ls_prepost_mcp/domain/model/operations.py",
        "src/ls_prepost_mcp/domain/model/selectors.py",
    }
    current = _check_replay(segment, predicate, changed, "b946e7b515ffe656b47f4b25f36d8f148b241640", 1181,
                            "56e84cec7e53f2d1d6753b0d173b2165d2ae8b1bf536475063dc1daefbe1212b")
    paired = DIRECTORY.parent / "g04-paired-sets"
    raw = (paired / "evidence.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "e3fd931545d2797d711f6646ef6570648affdc819fdee2cd663b592edfc7efe9"
    current = _check_replay(paired, segment, "src/ls_prepost_mcp/entity_query.py",
                            "565bf203fb9d52a31c2a74469a995b75749d2b52", 1226,
                            "1c7846ba41f1a3025375a80cb9d035d254c9bf37e3156708bb9abc7cdcbbeaf4")
    pid = DIRECTORY.parent / "g04-pid-scope"
    raw = (pid / "evidence.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "db053837fc9dd189052e6b8c11462c582a3f328534a8686c3898caec5343dcfb"
    changed = {"src/ls_prepost_mcp/domain/model/" + name + ".py" for name in ("operations", "selectors")}
    current = _check_replay(pid, paired, changed, "e2d2d955d80acf9cccbd96d9871aa30ef209c9cc", 1240,
                            "161e6cceee604cae07299cf59851a2c5bffb7addd3d077eb8d6e87eafa89b5a8")
    geometry = DIRECTORY.parent / "g04-connectivity-audit"
    raw = (geometry / "evidence.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "621585531a7fcd6b74f594c0e22ed47096f529fac2d1683bd460c9749a5d5dac"
    changed = {"src/ls_prepost_mcp/domain/model/" + name + ".py" for name in ("geometry", "operations")}
    current = _check_replay(geometry, pid, changed, "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd", 1282,
                            "c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e")
    current_path = DIRECTORY.parent / "g04-contact-geometry-recheck"
    raw = (current_path / "evidence.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "e4b76fa0b72d90b26ee4fb8bfdcfacf9f26744ebe763b73b953835e7fd0ad835"
    previous = current
    current = _check_replay(current_path, geometry, changed, "426616d8770b2c9db0ccd2f9e13104891230b436", 1295,
                            "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7")
    assert current["sdk_absence_simulation"]["job_id"] != previous["sdk_absence_simulation"]["job_id"]
    current_scope = DIRECTORY.parent / "g04-model-scope-recheck"
    raw = (current_scope / "evidence.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "9825b3d8522df34c4d905863414f59510851e723b9cd3e912ed0a7c9adc6d51f"
    changed = {"src/ls_prepost_mcp/domain/model/" + name + ".py" for name in ("deck", "operations")}
    changed.add("src/ls_prepost_mcp/service.py")
    previous = current
    current = _check_replay(current_scope, current_path, changed, "ee5d35c810e1eec60c47a9795940f082dfe33741", 1333,
                            "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1")
    assert current["sdk_absence_simulation"]["job_id"] != previous["sdk_absence_simulation"]["job_id"]
    updated = DIRECTORY.parent / "g04-model-reference-recheck"
    raw = (updated / "evidence.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "977d3ba5f1d24e921d5c413e0a1fcc37b7946694e20c916a4f2c40964f6cb32a"
    changed = {"src/ls_prepost_mcp/domain/model/" + name + ".py" for name in ("geometry", "operations")}
    current = _check_replay(updated, current_scope, changed, "b4574709761d16d133ba3e86a6c622023f97fef5", 1349,
                            "bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496")
    for group in ("product_source_identity", "test_source_identity"):
        for path, identity in current[group].items():
            raw = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
            assert hashlib.sha256(raw).hexdigest() == identity["sha256_lf"], path


def _check_replay(folder, old_folder, changed_path, commit, count, snapshot):
    evidence = json.loads((folder / "evidence.json").read_bytes())
    history = json.loads((old_folder / "evidence.json").read_bytes())
    previous, *older = evidence["historical_evidence"]
    assert older == history["historical_evidence"]
    assert previous["current"] is False and previous["actual_git_revision"] == history["actual_git_revision"]
    assert previous["path"] == (old_folder / "evidence.json").relative_to(ROOT).as_posix()
    assert previous["sha256_lf"] == hashlib.sha256(
        (old_folder / "evidence.json").read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    assert previous["report_sha256_lf"] == history["report_sha256_lf"]
    assert evidence["baseline"] == history["baseline"]
    assert not evidence["working_tree_dirty"] and not evidence["native_verified"] and not evidence["solver_verified"]
    assert evidence["status"] == "partial" and evidence["verification_level"] == "L1"
    assert evidence["actual_git_revision"] == commit
    assert evidence["source_snapshot_sha256"] == snapshot
    assert evidence["source_files_count"] == count and evidence["native_jobs"] == 0
    assert evidence["report_sha256_lf"] == hashlib.sha256(
        (folder / "report.md").read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    for group, passed, skipped in (("clean_run", 46, 1), ("sdk_absence_simulation", 1, 30)):
        run = evidence[group]
        assert run["actual_git_revision"] == evidence["actual_git_revision"]
        assert run["source_before_after_equal"] and run["before_manifest_sha256"] == run["after_manifest_sha256"]
        assert (run["passed"], run["skipped"], run["errors"], run["failed"]) == (passed, skipped, 0, 0)
    assert run["job_id"] != history["sdk_absence_simulation"]["job_id"]
    assert run["data_empty"] and run["error_type"] == "Unsupported" and not run["loaded_Ansys_modules"]
    assert evidence["newline_identity"].startswith("Git blob ID")
    for group in ("product_source_identity", "test_source_identity"):
        assert evidence[group]
        assert evidence[group].keys() == history[group].keys()
        changed = {p for p, r in evidence[group].items() if r["git_blob_id"] != history[group][p]["git_blob_id"]}
        expected = {changed_path} if isinstance(changed_path, str) else changed_path
        assert changed == (expected if group == "product_source_identity" else set())
        assert changed == {p for p, r in evidence[group].items() if r["sha256_lf"] != history[group][p]["sha256_lf"]}
        assert evidence["changed_product_paths_since_previous"] == sorted(expected)
        tree = subprocess.check_output(["git", "ls-tree", "-r", evidence["actual_git_revision"], "--", *evidence[group]],
                                       text=True, cwd=ROOT, timeout=30)
        blobs = {line.split("\t", 1)[1]: line.split("\t", 1)[0].split()[2] for line in tree.splitlines()}
        assert blobs == {path: item["git_blob_id"] for path, item in evidence[group].items()}
        for path, identity in evidence[group].items():
            assert not Path(path).is_absolute() and ".." not in Path(path).parts
            raw = subprocess.check_output(["git", "show", f"{commit}:{path}"], cwd=ROOT, timeout=30)
            raw = raw.replace(b"\r\n", b"\n")
            assert hashlib.sha256(raw).hexdigest() == identity["sha256_lf"], path
            assert len(identity["git_blob_id"]) == 40
    return evidence


def test_triangle_host_record_preserves_failure_and_does_not_claim_native_acceptance():
    evidence = record()
    assert evidence["status"] == "partial" and evidence["verification_level"] == "L1"
    assert evidence["working_tree_dirty"] is False
    assert evidence["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    assert evidence["baseline"]["selected"] == evidence["baseline"]["failed"] + evidence["baseline"]["passed"]
    assert evidence["baseline"]["failed"] > 0 and evidence["baseline"]["deselected"] > 0
    assert evidence["clean_run"]["source_before_after_equal"] is True
    assert evidence["sdk_absence_simulation"]["complete_minimal_environment"] is False
    assert evidence["sdk_absence_simulation"]["data_empty"] is True
    assert evidence["native_jobs"] == 0 and evidence["native_verified"] is False
    assert evidence["solver_verified"] is False
    report = (DIRECTORY / evidence["report"]).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(report).hexdigest() == evidence["report_sha256_lf"]
    assert evidence["actual_git_revision"].encode() in report
    assert (DIRECTORY / "evidence.json").stat().st_size <= 512 * 1024


def test_triangle_entity_query_replay_keeps_include_compatibility_capture():
    evidence = json.loads((PREVIOUS / 'evidence.json').read_bytes())
    previous, original = evidence["historical_evidence"]
    assert previous["path"] == "docs/decisions/evidence/g04-include-compatibility-refresh/evidence.json"
    old_raw = (ROOT / previous["path"]).read_bytes().replace(b"\r\n", b"\n")
    old_report = (ROOT / previous["report_path"]).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(old_raw).hexdigest() == previous["sha256_lf"] == "5d828879137f8ac217240bd2bb6a47822e172f1920b14017a60cf73294cac990"
    assert hashlib.sha256(old_report).hexdigest() == previous["report_sha256_lf"]
    old = json.loads(old_raw)
    assert old["historical_evidence"] == [original] and old["baseline"] == evidence["baseline"]
    assert old["actual_git_revision"] == previous["actual_git_revision"] == "abcf22023311222e9d8dcf0f75d475f5fe6831ae"
    assert old["source_files_count"] == 741
    assert evidence["actual_git_revision"] == "82a17e5e5614b0d562a32cee0574d9772ae04c2a"
    assert evidence["source_files_count"] == 970
    assert evidence["source_snapshot_sha256"] == "08dad24aa53d43a7e913d7eb53745861023c8dc50691dfca5274b8835e162f5d"
    assert previous["current"] is False and original["current"] is False
    for group, size in (("product_source_identity", 9), ("test_source_identity", 3)):
        prior = old[group]
        current = evidence[group]
        assert current.keys() == prior.keys() and len(current) == size
        expected = {"src/ls_prepost_mcp/entity_query.py"} if group == "product_source_identity" else set()
        assert {p for p in current if current[p]["git_blob_id"] != prior[p]["git_blob_id"]} == expected
        assert {p for p in current if current[p]["sha256_lf"] != prior[p]["sha256_lf"]} == expected
    assert evidence["changed_product_paths_since_previous"] == ["src/ls_prepost_mcp/entity_query.py"]


def test_active_triangle_capture_preserves_automation_baseline_and_measures_consumed_blobs():
    evidence = record()
    archived = json.loads((PREVIOUS / "evidence.json").read_bytes())
    previous, *older = evidence["historical_evidence"]
    assert previous["path"] == (PREVIOUS / "evidence.json").relative_to(ROOT).as_posix()
    assert previous["report_path"] == (PREVIOUS / "report.md").relative_to(ROOT).as_posix()
    for field, name, checksum in (
        ("sha256_lf", "evidence.json", "0c64c0157df037ba7501382f5cea99fbd6271686af6928b1f3ff265de432b36d"),
        ("report_sha256_lf", "report.md", "2d5d13ba64bbcd932ad6f8de4c5bb51d53f3113d3ca278fa07b013cdd6e04096"),
    ):
        raw = (PREVIOUS / name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == previous[field] == checksum
    assert previous["current"] is False and older == archived["historical_evidence"]
    assert previous["actual_git_revision"] == archived["actual_git_revision"]
    assert previous["source_snapshot_sha256"] == archived["source_snapshot_sha256"]
    assert evidence["actual_git_revision"] == "96193f8e751803798e18cda395880a4608af084b"
    assert evidence["source_snapshot_sha256"] == "ed08ff321a57eb7c93a89650eaaa1a4977bca536499a5934aacf1e2fb02b2327"
    assert evidence["source_files_count"] == 1049
    assert archived["baseline"] == evidence["baseline"]
    assert evidence["changed_product_paths_since_previous"] == ["src/ls_prepost_mcp/entity_query.py"]
    for group, count in (("product_source_identity", 9), ("test_source_identity", 3)):
        before, current = archived[group], evidence[group]
        assert before.keys() == current.keys() and len(current) == count
        expected = {"src/ls_prepost_mcp/entity_query.py"} if group == "product_source_identity" else set()
        for key in ("sha256_lf", "git_blob_id"):
            assert {p for p in current if current[p][key] != before[p][key]} == expected
        tree = subprocess.check_output(["git", "ls-tree", "-r", evidence["actual_git_revision"], "--", *current],
                                       text=True, cwd=ROOT, timeout=30)
        blobs = {line.split("\t", 1)[1]: line.split("\t", 1)[0].split()[2] for line in tree.splitlines()}
        assert blobs == {path: identity["git_blob_id"] for path, identity in current.items()}
    assert evidence["sdk_absence_simulation"]["job_id"] != archived["sdk_absence_simulation"]["job_id"]
