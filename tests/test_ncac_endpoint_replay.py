"""Pin the NCAC counterexample and the fresh corrected queries without redistributing models."""

import hashlib
import json
import re
from pathlib import Path

from tests.p06_p09_replay import check_after_d72
from tests.preprocess_entry_replay import _sources

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
FILE = EV / "g03-ncac-endpoints/observations.json"
OLD = EV / "g03-p12-ncac-d21"
DATA = json.loads(FILE.read_bytes())
REPLAY = FILE.with_name("part-scope.json")
SCOPE = json.loads(REPLAY.read_bytes())
PAIRED = FILE.with_name("paired-scope.json")
CURRENT = json.loads(PAIRED.read_bytes())
PID_FILE = FILE.with_name("pid-scope.json")
LATEST = json.loads(PID_FILE.read_bytes())
REFERENCE_FILE = FILE.with_name("reference-scope.json")
REFERENCE = json.loads(REFERENCE_FILE.read_bytes())
ARGUMENT_FILE = FILE.with_name("argument-scope.json")
ARGUMENT = json.loads(ARGUMENT_FILE.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_original_omission_and_driver_failure_remain_explicit():
    assert digest(FILE) == "c5f36897bf185cd5962cafa65510dfde3318e57ff83d863f537c4bf3f534f50e"
    assert DATA["previous_sha256_lf"] == digest(OLD / "observations.json")
    assert DATA["previous_coverage_sha256_lf"] == digest(OLD / "coverage.json")
    assert DATA["task"] == "G03" and DATA["schema"] == 1
    assert DATA["read_only"] and DATA["native_executed"] is DATA["solver_executed"] is False
    assert DATA["initial_audit"]["status"] == "failed" and DATA["initial_audit"]["affected_runs"] == 6
    assert DATA["independent_audit"]["status"] == "passed"
    candidate = DATA["contexts"]["candidate"]
    integrated = DATA["contexts"]["integrated"]
    assert candidate["git_tree"] == "384ed2bd72e9a4da84f2bd101ba8a37ebbc90811"
    assert candidate["dirty"] and candidate["files"] == 1078
    assert integrated["git_head"] == "20131ff2fbde4a017b1e871f561f9405f9fcb234"
    assert integrated["git_tree"] == "134eed201210514fd38c40a680d7151122ea70fd"
    assert integrated["source_snapshot_sha256"] == "8aa794538b025f4505905ad3e89b9a03ebfa4a333ae306bd610fc4ce2f6401eb"
    assert not integrated["dirty"] and integrated["files"] == 1101
    assert integrated["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    _sources(LATEST["context"]["git_head"], LATEST["modules_sha256_lf"])
    _sources(REFERENCE["context"]["git_head"], REFERENCE["modules_sha256_lf"])
    _sources(ARGUMENT["context"]["git_head"], ARGUMENT["modules_sha256_lf"])
    card = json.loads(FILE.with_name("card-scope.json").read_bytes())
    _sources(card["context"]["git_head"], card["modules_sha256_lf"])
    boundary = json.loads(FILE.with_name("boundary-scope.json").read_bytes())
    _sources(boundary["context"]["git_head"], boundary["modules_sha256_lf"])
    validated = json.loads(FILE.with_name("reference-validation.json").read_bytes())
    _sources(validated["context"]["git_head"], validated["modules_sha256_lf"])
    current = json.loads(FILE.with_name("property-fields.json").read_bytes())
    _sources(current["context"]["git_head"], current["modules_sha256_lf"])
    for name, token in current["modules_sha256_lf"].items():
        check_after_d72(name, token)
    assert not re.search(r'(?<!\w)[A-Za-z]:[\\/]|\\\\|/Users/|/home/|/tmp/|@', json.dumps(DATA))
    for key in ("entity_id", "coordinates", "body_ids", "part_ids", "material_ids", "path", "elements", "nodes"):
        assert f'"{key}":' not in json.dumps(DATA)


def test_yaris_gains_only_the_three_missing_links_in_each_attribute_domain():
    before = json.loads((OLD / "observations.json").read_bytes())["cases"]
    coverage = json.loads((OLD / "coverage.json").read_bytes())["cases"]
    assert DATA["cases"].keys() == before.keys() == coverage.keys()
    jobs = set()
    for case, expected in {"econoline": (12, 0), "silverado": (15, 0), "yaris": (14, 1)}.items():
        current, prior = DATA["cases"][case], before[case]["g03"]
        assert current["input_sha256"] == before[case]["checked_sha256"]
        assert (current["selected"], current["changed_rows"]) == expected
        assert current["selected"] == prior["selected"]
        assert current["selector_sha256"] == prior["selector_sha256"]
        assert current["selection_sha256"] == prior["selection_sha256"]
        assert current["prior_rows_sha256"] == prior["expected_rows_sha256"]
        assert (current["verified_rows_sha256"] != current["prior_rows_sha256"]) == (case == "yaris")
        assert current["read_only"] and current["same_nodes"] and current["same_coordinates"]
        missing = coverage[case]["omitted"]
        assert current["omitted_element_keywords"] == sorted(set(missing) - {"*ELEMENT_BEAM", "*ELEMENT_DISCRETE"})
        assert current["changed_rows"] == missing["*ELEMENT_DISCRETE"]["selected_node_hits"]
        for attribute in ("material", "part"):
            restored = missing["*ELEMENT_DISCRETE"][f"additional_node_{attribute}_links"]
            assert current[f"added_{attribute}_links"] == restored == 3 * expected[1]
        assert current["checks"] == dict(input_bytes_unchanged="passed", requested_properties="missing")
        assert current["warnings"] == prior["warnings"]
        assert set(current["runs"]) == {"full", "compact"}
        for profile, pair in current["runs"].items():
            assert set(pair) == {"candidate", "integrated"}
            old = prior["runs"][profile]
            for run in (old, *pair.values()):
                assert run["schema_sha256"] == old["schema_sha256"] and run["status"] == "partial"
                assert re.fullmatch("[0-9a-f]{32}", run["job_id"]) and run["job_id"] not in jobs
                jobs.add(run["job_id"])
            for run in pair.values():
                assert run["observed_rows_sha256"] == current["verified_rows_sha256"]
    assert len(jobs) == 18
    for case, result in SCOPE["cases"].items():
        prior = DATA["cases"][case]
        for key in ("input_sha256", "selector_sha256", "selected", "verified_rows_sha256", "checks", "warnings"):
            assert result[key] == prior[key]
        assert result["runs"].keys() == prior["runs"].keys()
        for profile, item in result["runs"].items():
            old = prior["runs"][profile]["integrated"]
            assert item == dict(old, job_id=item["job_id"], manifest_sha256=item["manifest_sha256"])
            assert re.fullmatch("[0-9a-f]{32}", item["job_id"]) and item["job_id"] not in jobs
            assert re.fullmatch("[0-9a-f]{64}", item["manifest_sha256"])
            assert item["manifest_sha256"] != old["manifest_sha256"]
            jobs.add(item["job_id"])
    assert len(jobs) == 24


def test_part_scope_recheck_keeps_missing_properties_and_does_not_publish_model_rows():
    assert digest(REPLAY) == "2b5fed4b327178401635cf71f56b07339acecdea79024edc54aca2971ab26cde"
    assert SCOPE["schema"] == 2 and SCOPE["task"] == "G03" and SCOPE["previous_sha256_lf"] == digest(FILE)
    assert SCOPE["read_only"] and SCOPE["native_executed"] is SCOPE["solver_executed"] is False
    context = SCOPE["context"]
    assert context["git_head"] == "612b716bdc6fc79ab7f228a440b8d74fa89a3c64"
    assert context["git_tree"] == "24f9fc978db50c05fc3b10eb8f87cb1d0ee93e12"
    assert context["source_snapshot_sha256"] == "85f36d1c03402f719fd277fe48f967d5066e4ff84140e69efca63fed4d9668bb"
    assert context["files"] == 1116 and context["dirty"] is False
    assert context["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    modules, previous = SCOPE["modules_sha256_lf"], DATA["modules_sha256_lf"]
    assert modules.keys() == previous.keys()
    assert [k for k in modules if modules[k] != previous[k]] == SCOPE["changed_sources"] == [
        "src/ls_prepost_mcp/entity_query.py"]
    assert SCOPE["cases"].keys() == DATA["cases"].keys()
    assert not re.search(r'(?<!\w)[A-Za-z]:[\\/]|\\\\|/Users/|/home/|/tmp/|@', json.dumps(SCOPE))
    for key in ("entity_id", "coordinates", "body_ids", "part_ids", "material_ids", "path", "elements", "nodes"):
        assert f'"{key}":' not in json.dumps(SCOPE)


def test_ncac_pair_replay_keeps_real_rejections_and_scope_limits():
    assert digest(PAIRED) == "6b57bdf29cdc97b0b487e734459f48bc95257d6d45970b4222f5be1e21a925d2"
    assert CURRENT["schema"] == 3 and CURRENT["task"] == "G03"
    assert CURRENT["previous_sha256_lf"] == digest(REPLAY)
    assert CURRENT["read_only"] and CURRENT["native_executed"] is CURRENT["solver_executed"] is False
    audit = CURRENT["verification"]
    assert audit["initial_run"] == "failed" and (audit["model_rejections"], audit["schema_mismatch"]) == (2, 4)
    assert audit["schema_delta"] == ["feature_angle", "keyword_model", "array_bound_keys"]
    context = CURRENT["context"]
    assert context["git_head"] == "565bf203fb9d52a31c2a74469a995b75749d2b52"
    assert context["git_tree"] == "1b8766b823bb8d0c540e29963d7f20186c2da3e8"
    assert context["source_snapshot_sha256"] == "1c7846ba41f1a3025375a80cb9d035d254c9bf37e3156708bb9abc7cdcbbeaf4"
    assert context["files"] == 1226 and context["dirty"] is False
    assert context["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    previous = SCOPE["modules_sha256_lf"]
    modules = CURRENT["modules_sha256_lf"]
    assert set(modules) == set(previous) | {
        "src/ls_prepost_mcp/core/contracts.py", "src/ls_prepost_mcp/model_target_tools.py",
        "src/ls_prepost_mcp/domain/model/references.py", "src/ls_prepost_mcp/domain/model/selectors.py",
    }
    assert {name for name in previous if modules[name] != previous[name]} == {"src/ls_prepost_mcp/entity_query.py"}
    counts = {"econoline": (400, 817, 376, 1), "silverado": (720, 1, 0, 0), "yaris": (917, 731, 0, 0)}
    assert CURRENT["cases"].keys() == SCOPE["cases"].keys() == counts.keys()
    active_ids = set()
    for case, sample in CURRENT["cases"].items():
        prior = SCOPE["cases"][case]
        fields = ("unique_parts", "unique_bodies", "overlap", "requested_overlap")
        assert tuple(sample["counts"][k] for k in fields) == counts[case]
        for key in ("selector_sha256", "input_sha256"):
            assert sample[key] == prior[key]
        assert set(sample["runs"]) == {"full", "compact"}
        for profile, row in sample["runs"].items():
            assert row["job_id"] not in active_ids and re.fullmatch("[a-f0-9]{32}", row["job_id"])
            active_ids.add(row["job_id"])
            assert row["schema_sha256"] != prior["runs"][profile]["schema_sha256"]
            for key in ("schema_sha256", "manifest_sha256", "observed_rows_sha256"):
                assert re.fullmatch("[a-f0-9]{64}", row[key])
            if case == "econoline":
                assert row["status"] == "failed" and row["returned"] == 0
                assert row["error"] == dict(type="FieldError", message="Duplicate Part IDs make the selection ambiguous")
                assert row["observed_rows_sha256"] == hashlib.sha256(b"[]").hexdigest()
            else:
                assert row["status"] == "partial" and row["error"] is None
                assert row["observed_rows_sha256"] == prior["verified_rows_sha256"]
                assert row["returned"] == prior["selected"]
    assert len(active_ids) == 6 and all(uid not in json.dumps(SCOPE) + json.dumps(DATA) for uid in active_ids)
    assert not re.search(r'(?<!\w)[A-Za-z]:[\\/]|\\\\|/Users/|/home/|/tmp/|@', json.dumps(CURRENT))
    for key in ("entity_id", "coordinates", "body_ids", "part_ids", "material_ids", "path", "elements", "nodes"):
        assert f'"{key}":' not in json.dumps(CURRENT)


def test_part_and_cnrb_overlap_is_not_a_duplicate_part_and_limits_remain_explicit():
    assert digest(PID_FILE) == "466b094cacbb1e0db57b76d9afbc2a55bf0041ceb9f9b8fe2fc7fc9379dfa715"
    assert LATEST["previous_sha256_lf"] == digest(PAIRED)
    assert LATEST["task"] == "G03" and LATEST["schema"] == 4
    assert LATEST["read_only"] and LATEST["native_executed"] is LATEST["solver_executed"] is False
    context = LATEST["context"]
    assert context["git_head"] == "e2d2d955d80acf9cccbd96d9871aa30ef209c9cc"
    assert context["git_tree"] == "576dbf519536ddabd1978c8104509c5c2a1095e9"
    assert context["files"] == 1240 and not context["dirty"]
    assert context["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    assert context["source_snapshot_sha256"] == "161e6cceee604cae07299cf59851a2c5bffb7addd3d077eb8d6e87eafa89b5a8"
    audit = LATEST["verification"]
    assert audit["initial_run"] == "failed" and audit["corrected"] == "passed"
    assert audit["schema_mismatch"] == 6 and audit["model_rejections"] == 0
    assert audit["schema_delta"] == ["feature_angle", "keyword_model", "array_bound_keys"]
    assert audit["old_driver"] != context["driver_sha256"]
    assert audit["log_sha256"] != audit["corrected_log_sha256"]
    previous = CURRENT["modules_sha256_lf"]
    modules = LATEST["modules_sha256_lf"]
    assert modules.keys() == previous.keys()
    assert {name for name in modules if modules[name] != previous[name]} == {
        "src/ls_prepost_mcp/domain/model/selectors.py"
    }
    assert LATEST["cases"].keys() == CURRENT["cases"].keys()
    fresh = set()
    for case, sample in LATEST["cases"].items():
        prior, historical = CURRENT["cases"][case], SCOPE["cases"][case]
        for key in ("input_sha256", "selector_sha256", "counts"):
            assert sample[key] == prior[key]
        assert set(sample["runs"]) == {"full", "compact"}
        for profile, row in sample["runs"].items():
            for field in ("first_job", "job_id"):
                assert re.fullmatch("[a-f0-9]{32}", row[field]) and row[field] not in fresh
                fresh.add(row[field])
            for field in ("first_manifest_sha256", "manifest_sha256"):
                assert re.fullmatch("[a-f0-9]{64}", row[field])
            assert row["first_manifest_sha256"] != row["manifest_sha256"]
            assert row["schema_sha256"] == prior["runs"][profile]["schema_sha256"]
            assert row["status"] == "partial" and row["error"] is None
            assert row["warnings"] == ["Ownership/bounds omit unsupported element connectivity"]
            assert row["checks"] == {"input_bytes_unchanged": "passed", "requested_properties": "missing"}
            assert row["returned"] == historical["selected"]
            assert row["observed_rows_sha256"] == historical["verified_rows_sha256"]
    assert len(fresh) == 12 and all(job not in json.dumps([DATA, SCOPE, CURRENT]) for job in fresh)
    assert not re.search(r'(?<!\w)[A-Za-z]:[\\/]|\\\\|/Users/|/home/|/tmp/|@', json.dumps(LATEST))
    for key in ("entity_id", "coordinates", "body_ids", "part_ids", "material_ids", "path", "elements", "nodes"):
        assert f'"{key}":' not in json.dumps(LATEST)


def test_reference_classification_keeps_all_six_partial_results_and_no_unverified_rows():
    assert digest(REFERENCE_FILE) == "663a71db3ac3ba82d4645cb597f539e10e167c29d8ea9e199b6817c436262959"
    assert REFERENCE["previous_sha256_lf"] == digest(PID_FILE)
    assert REFERENCE["task"] == "G03" and REFERENCE["schema"] == 5
    assert REFERENCE["read_only"] and REFERENCE["native_executed"] is REFERENCE["solver_executed"] is False
    context = REFERENCE["context"]
    assert context["git_head"] == "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd"
    assert context["git_tree"] == "44c2ceabddab922de1da85e5093cf109f612443e"
    assert context["source_snapshot_sha256"] == "c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e"
    assert not context["dirty"] and context["files"] == 1282
    assert context["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    audit = REFERENCE["verification"]
    assert audit["host_runs"] == 6 and audit["prior_jobs"] == 42 and audit["driver_failures"] == 0
    previous = LATEST["modules_sha256_lf"]
    modules = REFERENCE["modules_sha256_lf"]
    assert modules.keys() == previous.keys()
    changed = {k for k in modules if modules[k] != previous[k]}
    assert changed == set(audit["changed_sources"]) == {
        "src/ls_prepost_mcp/domain/model/references.py",
        "src/ls_prepost_mcp/model_target_tools.py",
    }
    assert REFERENCE["cases"].keys() == LATEST["cases"].keys()
    historical = json.dumps([DATA, SCOPE, CURRENT, LATEST])
    jobs, manifests = set(), set()
    for case, sample in REFERENCE["cases"].items():
        prior = LATEST["cases"][case]
        assert {**sample, "runs": prior["runs"]} == prior
        assert set(sample["runs"]) == {"full", "compact"}
        for profile, row in sample["runs"].items():
            old = prior["runs"][profile]
            assert set(old) - set(row) == {"first_job", "first_manifest_sha256"}
            assert {**old, **row} == {**old, "job_id": row["job_id"], "manifest_sha256": row["manifest_sha256"]}
            assert re.fullmatch("[a-f0-9]{32}", row["job_id"]) and row["job_id"] not in historical
            assert re.fullmatch("[a-f0-9]{64}", row["manifest_sha256"]) and row["manifest_sha256"] not in historical
            jobs.add(row["job_id"])
            manifests.add(row["manifest_sha256"])
            assert row["status"] == "partial" and row["checks"]["requested_properties"] == "missing"
    assert len(jobs) == len(manifests) == 6
    assert not re.search(r'(?<!\w)[A-Za-z]:[\\/]|\\\\|/Users/|/home/|/tmp/|@', json.dumps(REFERENCE))
    for key in ("entity_id", "coordinates", "body_ids", "part_ids", "material_ids", "path", "elements", "nodes"):
        assert f'"{key}":' not in json.dumps(REFERENCE)


def test_argument_validation_replay_preserves_the_rows_and_the_partial_scope():
    assert digest(ARGUMENT_FILE) == "1d6528a9a2bdc61c2b2d72667cbcd3da019307337ea62e22820c6c3b4958e061"
    assert ARGUMENT["previous_sha256_lf"] == digest(REFERENCE_FILE)
    assert ARGUMENT["task"] == "G03" and ARGUMENT["schema"] == 6
    assert ARGUMENT["read_only"] and ARGUMENT["native_executed"] is ARGUMENT["solver_executed"] is False
    context = ARGUMENT["context"]
    assert context["git_head"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
    assert context["git_tree"] == "84fa9528b71db30271b98daa337c49fe61ac10dc"
    assert context["source_snapshot_sha256"] == "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7"
    assert not context["dirty"] and context["files"] == 1295
    assert context["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    audit = ARGUMENT["verification"]
    assert audit["host_runs"] == 6 and audit["prior_jobs"] == 48 and audit["driver_failures"] == 0
    previous = REFERENCE["modules_sha256_lf"]
    modules = ARGUMENT["modules_sha256_lf"]
    assert modules.keys() == previous.keys()
    changed = [k for k in modules if modules[k] != previous[k]]
    assert changed == audit["changed_sources"] == ["src/ls_prepost_mcp/model_target_tools.py"]
    _verify_rows(ARGUMENT, REFERENCE, [DATA, SCOPE, CURRENT, LATEST, REFERENCE])


def test_reference_edits_preserve_endpoint_ownership_and_all_six_partial_results():
    path = FILE.with_name("card-scope.json")
    assert digest(path) == "80b91d6ff9c75b0b82ca3d875b976ae0d2c6116ff34169a1577669ab8e24868f"
    current = json.loads(path.read_bytes())
    assert current["previous_sha256_lf"] == digest(ARGUMENT_FILE)
    assert current["task"] == "G03" and current["schema"] == 7
    assert current["read_only"] and current["native_executed"] is current["solver_executed"] is False
    context = current["context"]
    assert context["git_head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert context["git_tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert context["source_snapshot_sha256"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    assert not context["dirty"] and context["files"] == 1333
    assert context["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    audit = current["verification"]
    assert audit["host_runs"] == 6 and audit["prior_jobs"] == 54 and audit["driver_failures"] == 0
    previous = ARGUMENT["modules_sha256_lf"]
    modules = current["modules_sha256_lf"]
    assert modules.keys() == previous.keys()
    assert [k for k in modules if modules[k] != previous[k]] == audit["changed_sources"] == [
        "src/ls_prepost_mcp/domain/model/references.py"
    ]
    _verify_rows(current, ARGUMENT, [DATA, SCOPE, CURRENT, LATEST, REFERENCE, ARGUMENT])


def test_boundary_edits_preserve_endpoint_ownership_across_the_interrupted_host_replay():
    path = FILE.with_name("boundary-scope.json")
    older = FILE.with_name("card-scope.json")
    previous_run = json.loads(older.read_bytes())
    assert digest(path) == "856225a68ea32ed2be757e2fb3dc79ed59a9db893ca92eeb826d4dfc50af428b"
    current = json.loads(path.read_bytes())
    assert current["previous_sha256_lf"] == digest(older)
    assert current["task"] == "G03" and current["schema"] == 8
    assert current["read_only"] and current["native_executed"] is current["solver_executed"] is False
    context = current["context"]
    assert context["git_head"] == "ac0032ef9c150d93397ac839c71ffc1e3eca97bd"
    assert context["git_tree"] == "b77cbf08fe1f0ac16a634a42beba4bbe55911771"
    assert context["source_snapshot_sha256"] == "1e487e37ee5e92e11a436e41ffcedf6373bd71af8962f143fe9b47a6ddb82723"
    assert not context["dirty"] and context["files"] == 1344
    assert context["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    audit = current["verification"]
    assert audit["host_runs"] == 6 and audit["prior_jobs"] == 60 and audit["driver_failures"] == 0
    assert audit["interrupted_requests"] == 1 and audit["resumed_jobs"] == 3
    keys = ("resume_log_sha256", "resume_driver_sha256", "interrupted_request_sha256", "log_sha256")
    assert all(re.fullmatch("[0-9a-f]{64}", audit[key]) for key in keys)
    assert len({audit[key] for key in keys}) == len(keys)
    previous = previous_run["modules_sha256_lf"]
    modules = current["modules_sha256_lf"]
    assert modules.keys() == previous.keys()
    assert [k for k in modules if modules[k] != previous[k]] == audit["changed_sources"] == [
        "src/ls_prepost_mcp/domain/model/references.py"
    ]
    _verify_rows(current, previous_run, [DATA, SCOPE, CURRENT, LATEST, REFERENCE, ARGUMENT, previous_run])


def test_reference_validation_rechecks_every_endpoint_in_both_profiles():
    path = FILE.with_name("reference-validation.json")
    older = FILE.with_name("boundary-scope.json")
    cards = json.loads(FILE.with_name("card-scope.json").read_bytes())
    previous_run = json.loads(older.read_bytes())
    assert digest(path) == "12a1d93b086c77353f90d78b464188312491e4ca434a6e291c44667a0e615d6b"
    current = json.loads(path.read_bytes())
    assert current["previous_sha256_lf"] == digest(older)
    assert current["task"] == "G03" and current["schema"] == 9
    assert current["read_only"] and current["native_executed"] is current["solver_executed"] is False
    context = current["context"]
    assert context["git_head"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert context["git_tree"] == "a65b482710788d1c2250d84d62d5384235b52ff0"
    assert context["source_snapshot_sha256"] == "bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496"
    assert not context["dirty"] and context["files"] == 1349
    assert context["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    audit = current["verification"]
    assert audit["host_runs"] == 6 and audit["prior_jobs"] == 66 and audit["driver_failures"] == 0
    keys = ("audit_sha256", "log_sha256")
    assert all(re.fullmatch("[0-9a-f]{64}", audit[key]) for key in keys)
    assert len({audit[key] for key in keys}) == len(keys)
    previous = previous_run["modules_sha256_lf"]
    modules = current["modules_sha256_lf"]
    assert modules.keys() == previous.keys()
    assert [k for k in modules if modules[k] != previous[k]] == audit["changed_sources"] == [
        "src/ls_prepost_mcp/domain/model/references.py"
    ]
    _verify_rows(current, previous_run, [DATA, SCOPE, CURRENT, LATEST, REFERENCE, ARGUMENT, cards, previous_run])


def test_property_validation_preserves_all_six_partial_endpoint_reports():
    path = FILE.with_name("property-fields.json")
    older = FILE.with_name("reference-validation.json")
    boundary = json.loads(FILE.with_name("boundary-scope.json").read_bytes())
    cards = json.loads(FILE.with_name("card-scope.json").read_bytes())
    previous_run = json.loads(older.read_bytes())
    assert digest(path) == "bfff983a687910000fc45fe606bd26832d4df398fc3c739d99bc8a58c09af6b3"
    current = json.loads(path.read_bytes())
    assert current["previous_sha256_lf"] == digest(older)
    assert current["task"] == "G03" and current["schema"] == 10
    assert current["read_only"] and current["native_executed"] is current["solver_executed"] is False
    context = current["context"]
    assert context["git_head"] == "2d5d432e0bab94fb94d7b771a25aef5d08738874"
    assert context["git_tree"] == "256242729c50f184b4c1bdc64b631ebfb2a61b85"
    assert context["source_snapshot_sha256"] == "d80d00a2951fc179ad88442faa4878a2594b1b4d1c5c97dd47a239badc6c11d5"
    assert not context["dirty"] and context["files"] == 1353
    assert context["git_diff_sha256"] == hashlib.sha256(b"").hexdigest()
    audit = current["verification"]
    assert audit["host_runs"] == 6 and audit["prior_jobs"] == 72 and audit["driver_failures"] == 0
    keys = ("audit_sha256", "log_sha256")
    assert all(re.fullmatch("[0-9a-f]{64}", audit[key]) for key in keys)
    assert len({audit[key] for key in keys}) == len(keys)
    previous = previous_run["modules_sha256_lf"]
    modules = current["modules_sha256_lf"]
    assert modules.keys() == previous.keys()
    assert [k for k in modules if modules[k] != previous[k]] == audit["changed_sources"] == [
        "src/ls_prepost_mcp/model_target_tools.py"
    ]
    _verify_rows(current, previous_run, [DATA, SCOPE, CURRENT, LATEST, REFERENCE, ARGUMENT, cards, boundary, previous_run])


def _verify_rows(current, prior_scope, previous):
    assert current["cases"].keys() == prior_scope["cases"].keys()
    historical = json.dumps(previous)
    jobs, manifests = set(), set()
    for case, sample in current["cases"].items():
        prior = prior_scope["cases"][case]
        assert {**sample, "runs": prior["runs"]} == prior
        assert set(sample["runs"]) == {"full", "compact"}
        for profile, row in sample["runs"].items():
            old = prior["runs"][profile]
            assert row == dict(old, job_id=row["job_id"], manifest_sha256=row["manifest_sha256"])
            assert re.fullmatch("[a-f0-9]{32}", row["job_id"]) and row["job_id"] not in historical
            assert re.fullmatch("[a-f0-9]{64}", row["manifest_sha256"]) and row["manifest_sha256"] not in historical
            jobs.add(row["job_id"])
            manifests.add(row["manifest_sha256"])
            assert row["status"] == "partial" and row["checks"]["requested_properties"] == "missing"
    assert len(jobs) == len(manifests) == 6
    assert not re.search(r'(?<!\w)[A-Za-z]:[\\/]|\\\\|/Users/|/home/|/tmp/|@', json.dumps(current))
    for key in ("entity_id", "coordinates", "body_ids", "part_ids", "material_ids", "path", "elements", "nodes"):
        assert f'"{key}":' not in json.dumps(current)
