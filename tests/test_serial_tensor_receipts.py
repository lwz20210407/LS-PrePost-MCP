"""Q03 native multi-batch field extraction on original public d3plot families."""
import hashlib
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

from tests.compact_policy_evidence import assert_compact_direct_extension
from tests.export_notice_evidence import SERVICE_NAME, check_nonexport_service, service_before_notice
from tests.fringe_archive_evidence import assert_current_sampling
from tests.history_columns_evidence import check_history_source, check_tensor_batches
from tests.server_policy_evidence import assert_server_extension
from tests.version_policy_evidence import assert_version_extension, before_binout_policy

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
PREVIOUS = EVIDENCE / "q03-serial-tensors/observations.json"
LAST = PREVIOUS.with_name("observations-d34b.json")
RECEIPT = PREVIOUS.with_name("observations-d35b.json")
DATA = json.loads(RECEIPT.read_bytes())
PRIOR = json.loads((EVIDENCE / "q03-automatic-layer/observations-d35b.json").read_bytes())
RUNS = DATA["runs"]
VERSIONS = [f"4.{n}.0.1" for n in range(10, 15)]


def digest(p):
    return hashlib.sha256(before_binout_policy(p)).hexdigest()


def test_native_series_binds_clean_snapshot_and_unchanged_model_families():
    assert digest(RECEIPT) == "0f1b7825cc3d0b3a69e359b3a2b4416798a4e775424c6195d9b4b4ac2020e3c8"
    assert digest(LAST) == "47a20d72e7d1caa13ea37771289d4dc90c20ae643bf32e669f4a6ffb9020a9d3"
    assert digest(PREVIOUS) == "13ed8a608a0d54ec9c11142da23cf6cd6a17af557dcbce9bdea49238c2892188"
    for k in ("source_snapshot_sha256", "head", "tree", "source_files", "plan_sha256", "reviewer_sha256"):
        assert DATA[k] == PRIOR[k]
    assert DATA["modules_sha256_lf"] == {"src/ls_prepost_mcp/"+k: v for k, v in PRIOR["modules_sha256_lf"].items()}
    for name, checksum in DATA["modules_sha256_lf"].items():
        historical = subprocess.check_output(["git", "show", DATA["head"] + ":" + name], cwd=ROOT)
        assert hashlib.sha256(historical.replace(b"\r\n", b"\n")).hexdigest() == checksum
    wide = json.loads((EVIDENCE / "q03-wide-shell/observations.json").read_bytes())["sources"]
    projectile = json.loads((EVIDENCE / "q02-solid-fringe/checks.json").read_bytes())["sources"]["projectile"]
    assert set(DATA["sources"]) == {"hc", "qd", "solid"}
    for k, v in wide.items():
        assert DATA["sources"][k] == v
    assert DATA["sources"]["solid"]["url"] == projectile["source"]
    assert len(RUNS) == 15
    jobs = [r[k] for r in PRIOR["runs"] for k in ("job", "native_job")]
    for row in RUNS:
        files = DATA["sources"][row["case"]]["files"]
        family = "".join(f"{k}\t{v}\n" for k, v in sorted(files.items()))
        assert len(files) == row["volumes"]
        assert hashlib.sha256(family.encode()).hexdigest() == row["family_sha256"]
        if row["case"] == "solid":
            assert row["family_sha256"] == projectile["family_sha256"]
        jobs.extend([row["job"], *[batch["job"] for batch in row["batches"]]])
    assert len(jobs) == len(set(jobs)) == 117
    assert all(re.fullmatch("[0-9a-f]{32}", j) for j in jobs)


def test_replay_preserves_native_rows_and_binds_each_ambiguity_to_its_own_batch():
    earlier = json.loads(PREVIOUS.read_bytes())
    small = json.loads((EVIDENCE / "q03-automatic-layer/observations-d23.json").read_bytes())
    for key in ("sources", "title_warning"):
        assert earlier[key] == DATA[key]
    for key in ("head", "tree", "source_files", "plan_sha256", "reviewer_sha256", "source_snapshot_sha256"):
        assert earlier[key] == small[key]
    last = json.loads(LAST.read_bytes())
    last_small = json.loads((EVIDENCE / "q03-automatic-layer/observations-d34b.json").read_bytes())
    assert last["sources"] == DATA["sources"] and last["title_warning"] == DATA["title_warning"]
    for key in ("head", "tree", "source_files", "plan_sha256", "reviewer_sha256", "source_snapshot_sha256"):
        assert last[key] == last_small[key]
    before, after = earlier["modules_sha256_lf"], last["modules_sha256_lf"]
    assert before.keys() == after.keys()
    assert {k for k in before if before[k] != after[k]} == {"src/ls_prepost_mcp/domain/results/lasso_backend.py"}

    current = DATA["modules_sha256_lf"]
    assert current.keys() == after.keys()
    assert {k for k in current if current[k] != after[k]} == {
        "src/ls_prepost_mcp/field_metrics_tools.py", "src/ls_prepost_mcp/tensor_field.py"}

    def jobs(single, serial):
        identifiers = [r[k] for r in single["runs"] for k in ("job", "native_job")]
        for row in serial["runs"]:
            identifiers.extend([row["job"], *(item["job"] for item in row["batches"])])
        return identifiers

    all_jobs = jobs(small, earlier) + jobs(last_small, last) + jobs(PRIOR, DATA)
    assert len(all_jobs) == len(set(all_jobs)) == 351
    for historical in (earlier, last):
        compare_native_runs(historical["runs"], RUNS)


def compare_native_runs(previous, current):
    for x, y in zip(previous, current, strict=True):
        assert x.keys() == y.keys()
        changed = {k for k in x if x[k] != y[k]}
        if x["case"] == "qd":
            assert changed == {"batches", "job", "failure"}
            for row in (x, y):
                assert row["failure"]["job_id"] == row["batches"][0]["job"]
            assert dict(x["failure"], job_id=y["failure"]["job_id"]) == y["failure"]
        else:
            assert changed == {"batches", "job"}
        for left, right in zip(x["batches"], y["batches"], strict=True):
            assert dict(left, job=right["job"]) == right


def test_five_versions_have_identical_results_and_tightly_bounded_batches():
    builds = {r["version"]: r["executable_sha256"] for r in PRIOR["runs"]}
    groups = {"hc": (10200, 11, 333504512), "solid": (5050, 6, 92282880), "qd": (4696, 5, 11530240)}
    for case, (total, planned, size) in groups.items():
        rows = [r for r in RUNS if r["case"] == case]
        assert [r["version"] for r in rows] == VERSIONS
        for row in rows:
            assert row["executable_sha256"] == builds[row["version"]]
            assert row["active"] == total
            assert row["budget"] == dict(batch_limit=1000, entities=total, planned=planned,
                                          staged_bytes=size, staged_files=row["volumes"]*planned)
            assert row["parameters"]["native_check"] is True
            assert row["parameters"]["quantity"] == "stress" and row["parameters"]["mask"] == "alive"
            assert row["parameters"]["native_sampling"] == "mid"
            for k in ("parameters", "ordered_ids_i64le_sha256", "native_tensor_f64le_sha256", "observed_subset"):
                assert row[k] == rows[0][k]
            batches = row["batches"]
            assert len(batches) == (1 if case == "qd" else planned)
            assert len({b["ordered_ids_i64le_sha256"] for b in batches}) == len(batches)
            assert sum(b["rows"] for b in batches) == row["reviewed_native_rows"]
            for i, b in enumerate(batches):
                assert b["rows"] == min(total-1000*i, 1000)
                for k in ("ordered_ids_i64le_sha256", "ordered_tensor_f64le_sha256", "native_csv_sha256",
                          "normalized_csv_sha256", "native_source_sha256"):
                    assert b[k] == rows[0]["batches"][i][k]
            if case == "qd":
                assert row["status"] == "failed" and row["reviewed_native_rows"] == 1000
                assert row["failure"] == dict(stage="comparison", completed=0, planned=5, published=False,
                                              batch=1, first_row=1, last_row=1000, first_id=1, last_id=1000,
                                              job_id=batches[0]["job"])
                assert row["observed_subset"]["matches"] == batches[0]["matches"] == [1, 2, 3]
                assert not {"csv_sha256", "npz_sha256", "sampling", "reader_tensor_f64le_sha256"}.intersection(row)
                continue
            assert row["status"] == "succeeded" and row["reviewed_native_rows"] == total
            for k in ("csv_sha256", "npz_sha256", "reader_tensor_f64le_sha256"):
                assert re.fullmatch("[0-9a-f]{64}", row[k]) and row[k] == rows[0][k]
            assert row["reader_tensor_f64le_sha256"] != row["native_tensor_f64le_sha256"]
            assert row["mask_policy"]["rows"] == total
            assert row["mask_policy"]["deletion_status"] == "stored"
            assert row["sampling"]["index"] == 1
            assert row["coordinate_system"] == "as stored"
            assert row["components"] == ["sxx", "syy", "szz", "sxy", "syz", "szx"]
            for item in [*batches, row["observed_subset"]]:
                assert item["matches"] == [1]
                assert 0 < item["max_error_fraction"] <= 1
                assert item["different_components"] == item.get("rows", total)*6
                assert item["mismatched"] == ([0] if case == "solid" else [0, item.get("rows", total), item.get("rows", total)])
            if case == "hc":
                assert row["parameters"]["part_ids"] == [1] and row["parameters"]["state"] == 7
                assert row["parameters"]["stored_point"] == "auto" and row["sampling"]["count"] == 3
                assert row["mask_policy"]["excluded"] == 0 and row["original_count"] == 10200
                assert row["observed_subset"]["max_abs_error"] == 7.961053565144539
            else:
                assert row["parameters"]["part_ids"] is None and row["parameters"]["state"] == 16
                assert row["parameters"]["stored_point"] == row["sampling"]["count"] == 1
                assert row["mask_policy"]["excluded"] == 614 and row["original_count"] == 5664
                assert row["observed_subset"]["max_abs_error"] == 1.7748099517822524e-09


def test_undecodable_secondary_title_does_not_certify_any_title_rendering():
    issue = DATA["title_warning"]
    assert issue["case"] == "hc" and issue["source_record"] == 90000 and issue["record_offset"] == 1012632
    assert issue["title_sha256"] == "9bee7249f291dad1bfe83ffec56c2e12723cbfef668f51abf4bcec522637cfe6"
    assert issue["byte_index"] == 34 and issue["byte_hex"] == "bf"
    assert issue["utf8_decode"] == "failed" and issue["presentation_verified"] is False
    assert issue["part_record"] == 90001 and issue["part_title_bytes_equal"] is True
    assert issue["numeric_user_part_ids"] == [1, 3] and issue["shell_counts"] == [10200, 1443]
    assert issue["stored_tensor_shape"] == [7, 11643, 3, 6]
    assert issue["warning_count"] == {f"h4{i}": 28 for i in range(10, 15)}


def test_documented_full_and_compact_requests_match_the_native_runs():
    blocks = RECEIPT.with_name("report.md").read_text(encoding="utf8").split("~~~json")[1:]
    direct, compact = (json.loads(block.split("~~~")[0]) for block in blocks)
    assert compact["operation"] == "extract_field" and compact["execution"] == "direct"
    for case, profile, request in (("hc", "full", direct), ("solid", "compact", compact["arguments"])):
        assert request.pop("path") == ("honeycomb/d3plot" if case == "hc" else "d3plot_projectile/d3plot")
        observed = [row for row in RUNS if row["case"] == case and row["profile"] == profile]
        assert observed
        for row in observed:
            assert request == {k: value for k, value in row["parameters"].items() if value is not None}


def test_actual_scl_commands_cover_each_user_id_and_the_corresponding_native_point():
    old = RECEIPT.with_name("native-d34b.json")
    capture = RECEIPT.with_name("native-d35b.json")
    assert digest(capture) == "ea8f81d5493caf1d26e0ab37f5e6be28f903a02cab52af782f36ba2f20b0aa15"
    assert digest(old) == "3eb1e8ed2225a881e7f92ffedc9427b44706f22511b24688d3458cbe53425d05"
    proof = json.loads(capture.read_bytes())
    historic = json.loads(old.read_bytes())
    assert historic["head"] == json.loads(LAST.read_bytes())["head"]
    for x, y in zip(historic["batches"], proof["batches"], strict=True):
        assert x["job"] != y["job"] and dict(x, job=y["job"]) == y
    assert proof["head"] == DATA["head"]
    assert proof["components"] == ["stress_x", "stress_y", "stress_z", "stress_xy", "stress_yz", "stress_zx"]
    assert len(proof["modules_sha256_lf"]) == 9
    # Bind the recorded build policy and the subsequent GUI-only addition separately.
    assert "src/ls_prepost_mcp/native/versions.py" in proof["modules_sha256_lf"]
    for name, checksum in proof["modules_sha256_lf"].items():
        if name == "src/ls_prepost_mcp/native/versions.py":
            assert_version_extension(ROOT / name, checksum)
        else:
            _historical_module(proof["head"], name, checksum)
    scripts = {item["job"]: item for item in proof["batches"]}
    assert len(scripts) == len(proof["batches"]) == 96
    counts = dict(succeeded=0, failed=0)
    for row in PRIOR["runs"] + RUNS:
        args = row["parameters"]
        for batch in row.get("batches", [row]):
            source = scripts.pop(batch.get("native_job", batch["job"]))
            assert source["script_sha256"] == batch["native_source_sha256"]
            assert source["state"] == args["state"]
            assert source["element"] == args["family"].upper()
            assert source["selector"] == ("0" if source["element"] == "SOLID" else args["native_sampling"].upper())
            assert source["rows"] == batch.get("rows", row["active"])
            if "ordered_ids_i64le_sha256" in batch:
                assert source["ids_i64le_sha256"] == batch["ordered_ids_i64le_sha256"]
            assert source["group"][1:] == row["version"].split(".0.1")[0].replace(".", "")
            if row["status"] == "succeeded":
                assert batch["matches"] == [row["sampling"]["index"]]
            else:
                assert len(batch["matches"]) > 1
            counts[row["status"]] += source["rows"]
    assert not scripts
    assert counts == {"succeeded": 76625, "failed": 5008}


def test_each_d56_history_is_disjoint_and_every_default_and_compact_tensor_is_unchanged():
    stored = RECEIPT.with_name("observations-d56.json")
    assert digest(stored) == "347762d5633cfae43e0b1fbae33c44b14656fdaa1cfb979544bc112019772ae8"
    replay = json.loads(stored.read_bytes())
    assert replay["head"] == "9d77ff8f0070e80a7162c399969cc46dbb07ad93"
    assert replay["tree"] == "b039eef489d9815e59a6841618defa14799c9f98" and replay["source_files"] == 1276
    assert replay["source_snapshot_sha256"] == "f1c33484e536f3b282cd8ce597a5df192b0c26d804e8509b6f742794a20d9509"
    assert replay["plan_sha256"] == "7360631900e02be3d3f691ebfdd12d480eb88ac84fb2cc3ffca698967dc046e2"
    assert replay["sources"] == DATA["sources"]
    changed = {k for k, v in DATA["modules_sha256_lf"].items() if replay["source_identity"][k] != v}
    assert changed == {"src/ls_prepost_mcp/domain/results/lasso_backend.py", "src/ls_prepost_mcp/field_metrics_tools.py",
                       "src/ls_prepost_mcp/tensor_field.py"}
    assert len(replay["source_identity"]) == 27
    for name, expected in replay["source_identity"].items():
        if name == "src/ls_prepost_mcp/server.py":
            # Canonical calls use the strict parser on both builds.
            assert_server_extension(ROOT / name, expected)
        else:
            _historical_module(replay["head"], name, expected)
    title = replay["title_warning"]
    assert title == dict(DATA["title_warning"], warning_count=dict(DATA["title_warning"]["warning_count"], ch413=28))
    assert title["utf8_decode"] == "failed" and not title["presentation_verified"]
    assert title["byte_index"] == 34 and title["byte_hex"] == "bf" and title["record_offset"] == 1012632
    assert title["part_record_offset"] == 1012456 and title["part_title_bytes_equal"] is True
    assert title["numeric_user_part_ids"] == [1, 3] and title["shell_counts"] == [10200, 1443]
    assert set(replay["log_sha256"]) == {"a", "b"}
    commands = RECEIPT.with_name("native-d56.json")
    assert digest(commands) == "0186d9ef86a0ad45f09ed0a3996af3d491a05b22d4d51b5626658f9074ac802e"
    script = json.loads(commands.read_bytes())
    assert script["head"] == replay["head"] and len(script["modules_sha256_lf"]) == 9
    for filename, token in script["modules_sha256_lf"].items():
        _historical_module(replay["head"], filename, token)
    old_sets = []
    for suffix in ("", "-d23", "-d34b", "-d35b"):
        path = EVIDENCE / ("q03-automatic-layer/observations" + suffix + ".json")
        earlier = json.loads(path.read_bytes())
        old_sets.extend(row[k] for row in earlier["runs"] for k in ("job", "native_job"))
    for filename in (PREVIOUS, LAST, RECEIPT):
        for previous in json.loads(filename.read_bytes())["runs"]:
            old_sets.extend([previous["job"], *(b["job"] for b in previous["batches"])])
    assert len(old_sets) == len(set(old_sets)) == 363
    baselines = {"a" + str(410 + i): row for i, row in enumerate(PRIOR["runs"][:5])}
    baselines["t414"] = PRIOR["runs"][-1]
    for prior in RUNS:
        letter = {"hc": "h", "qd": "z", "solid": "p"}[prior["case"]]
        baselines[letter + prior["version"].split(".0.1")[0].replace(".", "")] = prior
    new = replay["measurements"]
    assert new.keys() == replay["requests"].keys() == set(baselines) | {"ca413", "ch413", "cp413", "cz413"}
    assert {key for key, row in new.items() if row["status"] == "failed"} == {
        "t414", "z410", "z411", "z412", "z413", "z414", "cz413",
    }
    batches = {b["job"]: b for b in script["batches"]}
    assert len(batches) == len(script["batches"]) == 115 and batches.keys() == replay["processes"].keys()
    identifiers, counts = [], {"succeeded": 0, "failed": 0}
    for key, row in new.items():
        reference = baselines[key.removeprefix("c")]
        assert row.keys() == reference.keys()
        if key.startswith("c"):
            assert reference["profile"] == "full" and row["profile"] == "compact"
            reference = dict(reference, profile="compact")
        if "batches" in row:
            compare_native_runs([reference], [row])
        else:
            assert row == dict(reference, job=row["job"], native_job=row["native_job"])
        if key.lstrip("c").startswith("h"):
            assert row["active"] == row["reviewed_native_rows"] == 10200
            assert len(row["batches"]) == 11 and row["sampling"]["index"] == 1
        if row["status"] == "failed":
            assert "csv_sha256" not in row and "npz_sha256" not in row
            if "failure" in row:
                assert row["failure"]["published"] is False
        identifiers.append(row["job"])
        arg = row["parameters"]
        for batch in row.get("batches", [row]):
            native_job = batch.get("native_job", batch["job"])
            identifiers.append(native_job)
            data = batches.pop(native_job)
            assert data["group"] == key and data["state"] == arg["state"]
            assert data["script_sha256"] == batch["native_source_sha256"]
            assert data["rows"] == batch.get("rows", row["active"])
            assert data["element"] == arg["family"].upper()
            assert data["selector"] == ("0" if arg["family"] == "solid" else arg["native_sampling"].upper())
            if "batches" in row:
                assert data["ids_i64le_sha256"] == batch["ordered_ids_i64le_sha256"]
            counts[row["status"]] += data["rows"]
    assert not batches and len(identifiers) == len(set(identifiers)) == 140 and set(old_sets).isdisjoint(identifiers)
    assert counts == {"succeeded": 91950, "failed": 6008}
    times = sorted((datetime.fromisoformat(p["start"]), datetime.fromisoformat(p["end"]))
                   for p in replay["processes"].values())
    assert all(a < b <= c < d for (a, b), (c, d) in zip(times, times[1:]))


def _historical_module(head, name, token):
    raw = subprocess.check_output(["git", "show", head + ":" + name], cwd=ROOT).replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == token, name
    return raw


def _check_script_module(head, name, token):
    if name == SERVICE_NAME:
        assert _historical_module(head, name, token) == service_before_notice(ROOT / name)
        return
    if name == "src/ls_prepost_mcp/native_results.py":
        _historical_module(head, name, token)
        return check_history_source(ROOT / name, token)
    # The separate interactive GUI path can expand declared output names. The
    # batch SCL tensor export does not call that helper.
    if name != "src/ls_prepost_mcp/native/commands.py":
        assert digest(ROOT / name) == token, name
        return
    import ast

    old = _historical_module(head, name, token)
    newer = _historical_module("ee5d35c810e1eec60c47a9795940f082dfe33741", name,
                               "75e680294fd880c6898fd3aba8ec8d8351d9fc74625430e311ac2b8c733d1fcf")
    assert (ROOT / name).read_bytes().replace(b"\r\n", b"\n") == newer
    before, after = ast.parse(old), ast.parse(newer)
    for tree in (before, after):
        method, = (f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == "bind_output_paths")
        tree.body.remove(method)
        assert all(getattr(node, "id", None) != method.name for node in ast.walk(tree))
    assert ast.dump(before) == ast.dump(after)


def test_d65_jobs_preserve_all_tensor_rows_and_refuse_nonunique_assignments():
    record = RECEIPT.with_name("observations-d65.json")
    scripts = RECEIPT.with_name("native-d65.json")
    assert digest(record) == "6333f11cfac0a629e798917c88a9a88e6dec449df0bc81f0330704499fe9ff8b"
    active, command = (json.loads(p.read_bytes()) for p in (record, scripts))
    assert active["native_sha256_lf"] == digest(scripts) == "67215eac5be3e78a29fdc7f009d661884476277cc2cbe949080cdb429210d9c1"
    assert active["head"] == command["head"] == "bbd99685d45173795822b1aff599f5c12858c045"
    assert active["tree"] == "831c8de3da4a678325062935efb799940c51b032" and active["source_files"] == 1322
    assert active["source_snapshot_sha256"] == "aa815b9b3e6ef36ed2d0fc44779fd6686488d71b2b8cace1011f255a2a97de48"
    assert active["plan_sha256"] == "be0876b1eff9162bc1f5ca3d378f45b49a799132b1a99ee6adb158cf975d0709"
    previous = RECEIPT.with_name("observations-d56.json")
    old = json.loads(previous.read_bytes())
    prior_script = json.loads(RECEIPT.with_name("native-d56.json").read_bytes())
    pins = active["source_identity"]
    assert pins.keys() == old["source_identity"].keys() | {previous.relative_to(ROOT).as_posix(), "src/ls_prepost_mcp/result_selector.py"}
    for name, token in pins.items():
        if name == "src/ls_prepost_mcp/compact_server.py":
            # The compact extract_field driver uses direct dispatch.
            assert_compact_direct_extension(ROOT / name, token)
        elif name == "src/ls_prepost_mcp/fringe_sampling.py":
            assert_current_sampling(ROOT / name, token)
        elif name == "src/ls_prepost_mcp/native_results.py":
            check_history_source(ROOT / name, token)
        elif name == "src/ls_prepost_mcp/tensor_batches.py":
            check_tensor_batches(active["head"], token)
        elif name == "tests/test_tensor_batches.py":
            original = subprocess.check_output(["git", "show", active["head"] + ":" + name], cwd=ROOT)
            assert hashlib.sha256(original).hexdigest() == token
            # D80 adds malformed times. D88 adds underflow and direct child-publication checks.
            additions = (
                b'            if fault == "underflow_clock":\n                rows[0][1] = "1e-999"\n',
                b'    ("underflow_clock", 2, "evidence", 2),\n',
                b'    if fault in ("bad_clock", "underflow_clock"):\n'
                b'        assert "NativeFieldTimeError" in result["error"]["message"]\n'
                b'        assert not (receipts[-1] / "results.csv").exists()\n',
                b'            if fault == "bad_clock":\n                rows[0][1] = "0.2_5"\n',
                b'    ("bad_clock", 2, "evidence", 2), ("bad_clock", "auto", "evidence", 2),\n',
            )
            updated = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
            for extra in additions:
                assert updated.count(extra) == 1
                updated = updated.replace(extra, b"")
            assert updated == original
        elif name == SERVICE_NAME:
            check_nonexport_service(ROOT / name, token)
        else:
            assert digest(ROOT / name) == token, name
    assert command["components"] == prior_script["components"]
    assert command["modules_sha256_lf"].keys() == prior_script["modules_sha256_lf"].keys()
    for name, token in command["modules_sha256_lf"].items():
        _check_script_module(active["head"], name, token)
    assert active["title_warning"] == old["title_warning"]
    assert active["title_warning"]["presentation_verified"] is False
    assert set(active["title_warning"]["warning_count"].values()) == {28}
    assert active["sources"] == old["sources"]
    assert active["requests"].keys() == active["measurements"].keys() == old["measurements"].keys()
    assert len(active["measurements"]) == 25
    counts = dict(succeeded=0, failed=0)
    ids, prior_ids = [], []
    for name, row in active["measurements"].items():
        before = old["measurements"][name]
        if row["status"] == "succeeded":
            # Each new CSV and NPZ includes native_comparison with the new job IDs.
            outputs = {k: row[k] for k in ("csv_sha256", "npz_sha256")}
            assert all(re.fullmatch("[0-9a-f]{64}", v) and v != before[k] for k, v in outputs.items())
            before = dict(before, **outputs)
        else:
            assert "csv_sha256" not in row and "npz_sha256" not in row
        if "batches" in row:
            compare_native_runs([before], [row])
        else:
            assert row == dict(before, job=row["job"], native_job=row["native_job"])
        for group, identifiers in ((row, ids), (before, prior_ids)):
            identifiers.append(group["job"])
            identifiers.extend(b.get("native_job", b["job"]) for b in group.get("batches", [group]))
        counts[row["status"]] += row.get("reviewed_native_rows", row["active"])
    assert counts == {"succeeded": 91950, "failed": 6008}
    assert len(ids) == len(set(ids)) == 140 and set(ids).isdisjoint(prior_ids)
    assert len(active["processes"]) == len(command["batches"]) == 115
    assert active["processes"].keys() == {b["job"] for b in command["batches"]}
    for a, b in zip(prior_script["batches"], command["batches"], strict=True):
        assert dict(a, job=b["job"]) == b
        row = active["measurements"][b["group"]]
        assert b["job"] in {child.get("native_job", child["job"]) for child in row.get("batches", [row])}
    times = sorted((datetime.fromisoformat(p["start"]), datetime.fromisoformat(p["end"]))
                   for p in active["processes"].values())
    assert all(a < b <= c < d for (a, b), (c, d) in zip(times, times[1:]))
