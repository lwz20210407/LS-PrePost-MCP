"""I04 public samples: immutable inputs, reopen and explicit numerical oracles.

Features describe the input, not certification of every quantity it contains.
All data, exports and detailed reports remain under external --native-output.
"""
import csv
import hashlib
import json
import os
import shutil
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.jobs import atomic_json
from ls_prepost_mcp.native.versions import profile
from ls_prepost_mcp.service import Service
from tools.fetch_corpus import entries, load_registry, plain_path, read_catalogs, resolve
from tools.public_corpus_manifest import case_family, verify_case_inputs
from tools.public_corpus_preflight import directory_snapshot, input_classification, input_tree

CASE_FILE = Path(__file__).parent / "corpus/public_cases.json"
CASES = json.loads(CASE_FILE.read_text(encoding="utf8"))["cases"]


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked(record, name, result):
    record["checks"].append(dict(name=name, status=result.get("status"), error=result.get("error")))
    assert result.get("status") == "succeeded", (name, result.get("error"))
    return result


def curve_rows(result):
    with Path(result["artifacts"][0]["path"]).open(encoding="utf8", newline="") as stream:
        return list(csv.DictReader(stream))


def compare_node_rows(before, after):
    import numpy as np

    left, right = ({int(row[0]): row[1:] for row in rows} for rows in (before, after))
    assert len(left) == len(before) and len(right) == len(after), "Duplicate user node IDs"
    assert left.keys() == right.keys(), "User node IDs changed during save/reopen"
    for uid in left:
        assert np.allclose(left[uid], right[uid], rtol=1e-7, atol=1e-9), (uid, left[uid], right[uid])


def unsupported(record, request, reason):
    record.update(status="unsupported", reason=reason)
    request.node.user_properties.append(("native_scope", "evidence_only"))
    pytest.xfail(reason)


@pytest.fixture(scope="module")
def public_registry(pytestconfig):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Public corpus execution requires --run-native")
    raw = os.environ.get("LSPP_CORPUS_DIR")
    if not raw:
        pytest.fail("Set LSPP_CORPUS_DIR to the external corpus root")
    root = plain_path(Path(raw)).resolve(strict=True)
    registry = load_registry()
    records, manifests = read_catalogs(registry, root)
    return root, entries(registry), records, manifests


@pytest.fixture
def public_case(case, public_registry, pytestconfig, request):
    root, registry, catalog, manifests = public_registry
    base = resolve(registry[case["corpus"]], root)
    source = plain_path(base / case["member"] if case["member"] else base).resolve(strict=True)
    assert source.is_relative_to(root) and "local-book" not in source.relative_to(root).parts
    family = case_family(case, source)
    tree, tree_identities = input_tree(source, family, keyword=case["kind"] == "keyword",
                                     allowed_roots=(root / "public-keyword", root / "public-results"))
    directory_before = directory_snapshot([source, *tree_identities])
    identities = verify_case_inputs(root, catalog, family, tree_identities)
    executable = pytestconfig.getoption("--native-executable")
    assert executable, "Set --native-executable"
    directory = pytestconfig._native_root / hashlib.sha256(case["id"].encode()).hexdigest()[:8]
    directory.mkdir()
    service = Service(Settings(directory, Path(executable),
                               (root / "public-keyword", root / "public-results", directory), timeout=120))
    record = dict(case=case["id"], corpus=case["corpus"], member=case["member"],
                  input_features=case["features"], status="running", checks=[],
                  source_identities=identities, external_manifest_identities=manifests,
                  input_tree=tree, tree_sha256=tree["tree_sha256"], tree_sha256_version=tree["tree_sha256_version"],
                  native_installation=dict(executable=str(Path(executable).resolve()), **profile(Path(executable))))
    evidence = directory / "public-case.json"
    request.node.user_properties.append(("native_evidence", str(evidence)))
    try:
        yield service, source, record
        # Pytest does not throw test-body exceptions back into yield fixtures.
        # Use the already-recorded call outcome, never a successful teardown.
        outcome = pytestconfig._native_rows.get(request.node.nodeid, {})
        if record["status"] not in ("unsupported", "input_limited"):
            record["status"] = "succeeded" if outcome.get("status") == "passed" else "failed"
            if record["status"] == "failed":
                record["failure"] = outcome.get("reason", "No completed test verdict")
    except BaseException as exc:
        if record["status"] not in ("unsupported", "input_limited"):
            record.update(status="failed", error=dict(type=type(exc).__name__, message=str(exc)))
        raise
    finally:
        unchanged = all(sha(root / name) == digest for name, digest in identities.items())
        tree_unchanged = all(path.is_file() and sha(path) == digest for path, digest in tree_identities.items())
        directory_after = directory_snapshot([source, *tree_identities])
        record["source_directory_listing_unchanged"] = directory_before == directory_after
        record["source_directory_count"] = len(directory_before)
        record["source_directory_listing_sha256"] = hashlib.sha256(
            json.dumps(list(directory_before.values()), ensure_ascii=True).encode("ascii")).hexdigest()
        record["input_tree_unchanged"] = tree_unchanged
        record["originals_unchanged"] = unchanged and tree_unchanged
        atomic_json(evidence, record)
        assert unchanged and tree_unchanged, "Original corpus or INCLUDE tree bytes changed"
        assert directory_before == directory_after, "Source directory entries changed"


def keyword_round_trip(service, source, record):
    before = checked(record, "native_inventory", service.inspect_model(str(source)))
    assert before["data"]["counts"]["nodes"] > 0
    if "native_variant_observation" in record:
        assert before["data"]["counts"]["nodes"] == record["native_variant_observation"]["nodes"], (
            "Normalized input and independent raw native read disagree"
        )

    def nodes(path, label):
        rows = []
        for offset in range(0, before["data"]["counts"]["nodes"], 10000):
            page = checked(record, label + "_" + str(offset), service.list_nodes(path, offset=offset, limit=10000))
            rows.extend(page["data"]["rows"])
        assert len(rows) == before["data"]["counts"]["nodes"]
        return rows

    original_nodes = nodes(str(source), "reference_nodes")
    saved = service.save_model(str(source))
    observations = saved.get("data", {}).get("observations", {})
    if "native_variant_observation" in record:
        record["transform_round_trip"] = {
            "status": saved["status"], "checks": saved.get("checks", []),
            "observations": {phase: {k: v for k, v in obs.items() if k != "input_open"}
                             for phase, obs in observations.items()},
            "raw_reopen": observations.get("after_reopen", {}).get("input_open", {}).get("normalized") is False,
        }
    checked(record, "save_keyword", saved)
    output = saved["data"]["main"]
    observation = saved["data"]["observations"]["after_reopen"]
    after = checked(record, "reopen_inventory", {"status": observation["status"], "job_id": observation["job_id"],
                    "data": {"counts": observation["counts"], "part_ids": observation["part_ids"]}})
    assert before["data"]["counts"] == after["data"]["counts"]
    assert sorted(before["data"]["part_ids"]) == sorted(after["data"]["part_ids"])
    compare_node_rows(original_nodes, nodes(output, "reopened_nodes"))
    record["scope"] = "Native counts, Part IDs and all reference-node IDs/coordinates through bounded pages; not all keyword card semantics"


def _raw_reference_copy(source, tree, paths, root):
    """4.10 resolves some relative INCLUDEs from the process working directory."""
    root.mkdir()
    common = Path(os.path.commonpath([str(plain_path(p).parent) for p in paths]))
    main = root / plain_path(source).relative_to(common)
    # A model file must never supply our verifier, a result or a native log.
    reserved = {"inventory.scl", "commands.cfile", "inventory.json", "job.json",
                "native-config", "stdout.log", "stderr.log", "stdout.log.raw",
                "stderr.log.raw", "lspost.cfile", "lspost.msg", "lspost.db"}
    for path, digest in paths.items():
        target = root / plain_path(path).relative_to(common)
        if not target.resolve().is_relative_to(root.resolve()):
            raise ValueError("Raw reference would escape the temporary tree")
        target.parent.mkdir(parents=True, exist_ok=True)
        with path.open("rb") as original, target.open("xb") as copied:
            shutil.copyfileobj(original, copied)
        if sha(target) != digest:
            raise ValueError("Raw reference source changed during copy")
    if any(p.name.casefold() in reserved for p in main.parent.iterdir()):
        raise ValueError("Raw reference conflicts with a reserved job file")
    copied_tree, copies = input_tree(main, [main], keyword=True, allowed_roots=(root,))
    if copied_tree != tree:
        raise ValueError("Raw reference copy changed the INCLUDE tree")
    return main, {plain_path(p): digest for p, digest in copies.items()}


def keyword_variant_reference(service, source, record):
    """Independent raw read only; this does not grant product support to a variant.

    The complete tree is confined before launch. There is no normalization, save,
    GUI or source-directory chdir. All generated scripts/observations stay in an
    isolated job; the fixture checks source bytes and recursive directory names.
    """
    from ls_prepost_mcp.native import commands as nc
    from ls_prepost_mcp.runner import run_batch

    source = service.settings.input_path(str(source))
    current, paths = input_tree(source, [source], keyword=True,
                                allowed_roots=(service.settings.workspace, *service.settings.allowed_roots))
    if not current["ok"] or current != record["input_tree"]:
        raise ValueError("Raw native reference requires an unchanged, complete confined input tree")
    directory, manifest = service.jobs.create("public_include_reference", {"source": str(source)})
    executable = service.settings.native_executable()
    work, target, copies = directory, source, {}
    if profile(executable)["version"] == "4.10":
        main, copies = _raw_reference_copy(source, current, paths, directory / "reference")
        work, target = main.parent, main.name
        record["native_variant_layout"] = "verbatim_copy_main_directory"
    nc.write_scl(work / "inventory.scl", '''/*LS-SCRIPT*/
define:
void main(void){
FILE *f;
Int n;
n=SCLGetDataCenterInt("num_nodes");
f=fopen("inventory.json","w");
fprintf(f,"{\\"nodes\\":%d}\\n",n);
fclose(f);
}
main();
''')
    cfile = work / "commands.cfile"
    nc.write_cfile(cfile, [nc.open_model(target), nc.run_script("inventory.scl", "scl"), "exit"])
    execution = run_batch(executable, cfile, work,
                          timeout=service.settings.timeout, graphics=False, operation=manifest["action"])
    manifest["engine_result"] = execution.model_dump(mode="json")
    record["native_variant_process"] = {key: execution.data.get(key) for key in
        ("returncode", "timed_out", "graphics", "elapsed_seconds")}
    record["native_variant_process"]["nographics"] = "-nographics" in execution.data.get("argv", [])
    try:
        if execution.status == "failed" or execution.error:
            raise ValueError((execution.error or {}).get("message") or "Raw native read failed")
        if any(sha(p) != digest for p, digest in copies.items()):
            raise ValueError("Native reference changed an input copy")
        observation = json.loads((work / "inventory.json").read_text(encoding="utf8"))
        if type(observation.get("nodes")) is not int or observation["nodes"] < 1:
            raise ValueError("Raw native reference did not observe a nonempty nodal model")
        result = {"status": "succeeded", "data": observation, "error": None}
        manifest.update(status="succeeded", observation=observation)
    except (OSError, ValueError) as error:
        result = {"status": "failed", "error": {"type": type(error).__name__, "message": str(error)}}
        manifest.update(status="failed", error=result["error"])
    finally:
        atomic_json(directory / "job.json", manifest)
    checked(record, "native_variant_reference", result)
    record["native_variant_observation"] = result["data"]


def d3plot_cross_reader(service, source, record, request):
    import numpy as np

    from ls_prepost_mcp.post_backend import selected_database
    from ls_prepost_mcp.results import lasso_vectors

    native = checked(record, "native_inventory", service.inspect_model(str(source), "d3plot"))["data"]
    reader = service.inspect_d3plot_database(str(source))
    assert native["counts"]["nodes"] == reader["node_count"]
    assert native["counts"]["states"] == reader["state_count"]
    record["checks"].append(dict(name="independent_reader_counts", status="succeeded"))
    if not reader["state_count"]:
        unsupported(record, request, "No saved result states: inventory only, no numerical result certification")
    states = sorted({1, reader["state_count"]})
    db, rows = selected_database(source, states, ["node_displacement"])
    ids = db.arrays["node_ids"]
    indices = sorted({0, len(ids) // 2, len(ids) - 1})
    selected = [int(ids[i]) for i in indices]
    vectors = lasso_vectors(db.arrays, "displacement")
    result = checked(record, "native_displacement", service.extract_node_history(
        str(source), selected, "displacement", states, "source_native_units"))
    actual = curve_rows(result)
    assert len(actual) == len(states) * len(selected)
    errors = []
    for row in actual:
        state, uid = int(row["state"]), int(row["node_id"])
        index = indices[selected.index(uid)]
        expected = vectors[rows[state], index]
        observed = np.array([float(row[key]) for key in ("x", "y", "z")])
        assert np.allclose(observed, expected, rtol=2e-5, atol=1e-6), (state, uid, observed, expected)
        assert np.isclose(float(row["time"]), db.arrays["timesteps"][rows[state]], rtol=1e-6, atol=1e-9)
        errors.append(float(np.max(np.abs(observed - expected))))
    record.update(scope="Native/LASSO counts, sampled user IDs, first/last times and nodal displacement; thermal/stress quantities not certified",
                  numerical_backend="lsprepost", reference_backend="lasso", states=states,
                  sampled_ids=selected, max_absolute_error=max(errors))


def binout_round_trip(service, source, record, case, request):
    import numpy as np

    from ls_prepost_mcp.results import open_binout

    try:
        inventory = service.inspect_binout(str(source))
    except ValueError as exc:
        if "Multiple MPP binout shards detected" in str(exc):
            unsupported(record, request, "Legacy tools reject multi-shard input; Claude Q06 integration pending")
        raise
    for branch in case["branches"]:
        assert branch in inventory["children"]
        with open_binout(str(source)) as db:
            variables = db.read(branch)
            priority = ["x_force", "force_x", "axial", "kinetic_energy", "internal_energy"]
            variable = next((name for name in priority if name in variables), None)
            assert variable, (branch, variables)
            times = np.asarray(db.read(branch, "time"))
            values = np.asarray(db.read(branch, variable))
            entity = None
            if values.ndim == 2:
                ids = np.asarray(db.read(branch, "ids")).reshape(-1)
                assert values.shape[1] == len(ids)
                entity = int(ids[len(ids) // 2])
                values = values[:, len(ids) // 2]
        result = checked(record, branch, service.extract_binout_curve(str(source), branch, variable,
                         "source_native_units", entity_id=entity))
        actual = np.array([[float(row["time"]), float(row["value"])] for row in curve_rows(result)])
        expected = np.column_stack((times, values))
        assert actual.shape == expected.shape and np.allclose(actual, expected, rtol=1e-12, atol=1e-12)
        record["checks"][-1].update(variable=variable, entity_id=entity, samples=len(times))
    record["scope"] = "LASSO extraction/CSV identity and entity-axis checks; not independent native force validation"


def ascii_cross_check(service, source, record, case, request):
    import numpy as np

    options = {"side": case["side"]} if case["database"] == "rcforc" else {}
    try:
        result = service.extract_native_ascii_curve(str(source), case["database"], case["component"],
                                                    "source_native_units", entity_id=case["entity_id"], **options)
    except ValueError as exc:
        if str(exc) == "Unsupported native ASCII database":
            unsupported(record, request, "Legacy native ASCII tool does not support " + case["database"])
        raise
    checked(record, "native_ascii_curve", result)
    expected = []
    if case["database"] == "rcforc":
        from ls_prepost_mcp.domain.results.ascii_forces import read

        curve = read(source, "rcforc", {1: "x_force", 2: "y_force", 3: "z_force"}[case["component"]])
        matching = [i for i, uid in enumerate(curve["ids"])
                    if uid == case["entity_id"] and curve["entity_metadata"]["side"][i] == case["side"]]
        assert len(matching) == 1
        expected = [[t, row[matching[0]]] for t, row in zip(curve["time"], curve["values"])]
    else:
        for line in source.read_text(errors="strict").splitlines():
            fields = line.split()
            if len(fields) == 6 and fields[0] == str(case["entity_id"]):
                expected.append([float(fields[1]), float(fields[2])])
    assert len(expected) > 1
    actual = [[float(row["time"]), float(row["value"])] for row in curve_rows(result)]
    assert np.shape(actual) == np.shape(expected) and np.allclose(actual, expected, rtol=2e-5, atol=1e-8)
    record["scope"] = ("Native RCFORC explicit side compared to the shared named ASCII reader"
                       if case["database"] == "rcforc" else
                       "Native SECFORC component 1 compared to the fixture's labeled x-force records")


@pytest.mark.native
@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_public_corpus(case, public_case, request):
    service, source, record = public_case
    if case["kind"] == "keyword":
        classification = input_classification(record["input_tree"])
        record["input_classification"] = classification
        if classification == "product_unsupported_include_variant":
            keyword_variant_reference(service, source, record)
            if record["input_tree"]["unsupported_native_variants"] != ["*INCLUDE_TRANSFORM"]:
                pytest.fail("product_unsupported_include_variant: raw native read completed; product round trip remains unsupported")
            try:
                report = service.settings.native_keyword_report(source)
            except ValueError as error:
                pytest.fail("product_unsupported_include_variant: " + str(error))
            assert report["tree_sha256"] == record["tree_sha256"], "Transform input changed after raw read"
            record["input_classification"] = "transform_requires_round_trip"
            return keyword_round_trip(service, source, record)
        if classification != "preflight_ok_requires_native_diagnosis":
            reason = "输入限制：" + classification
            record.update(status="input_limited", reason=reason)
            request.node.user_properties.append(("native_scope", "evidence_only"))
            pytest.xfail(reason)
        keyword_round_trip(service, source, record)
    elif case["kind"] == "d3plot":
        d3plot_cross_reader(service, source, record, request)
    elif case["kind"] == "binout":
        binout_round_trip(service, source, record, case, request)
    else:
        ascii_cross_check(service, source, record, case, request)
