"""Check the public eroding example as a specific input/result pair, including missing PID behavior."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

from tests.mixed_pick_evidence import before_mixed_picks

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence/q01-inventory"


def digest(p):
    return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_paired_model_and_two_host_profiles_are_explicit_and_bound():
    path = FOLDER / "pair.json"
    assert digest(path) == "5fe097143ef1490a4fda1074bbe2fa30bde6679056c725d653384ed36024bd03"
    record = json.loads(path.read_bytes())
    assert record["capture_tree"] == "45e5a6cdb8829a5540182a58584e55055439da2b"
    prior = record
    path = FOLDER / "pair-geometry.json"
    assert digest(path) == "b7a4e09d3d9b2d76b1465d3bcf182e562d8fcb5310bed7e441a4b9d422979c84"
    record = json.loads(path.read_bytes())
    assert record["capture_tree"] == "f3fdeb79e4812d94d75025cc13fa8c25a0e22401"
    assert record["actual_revision"] == "b946e7b515ffe656b47f4b25f36d8f148b241640"
    assert all(prior[k] == record[k] for k in ("inputs", "scope", "result", "reference"))
    keys = ("result_info", "extract_field")
    ids = [row[k]["job"] for data in (prior, record) for row in data["calls"] for k in keys]
    assert len(set(ids)) == 8
    assert {row["profile"] for row in prior["calls"]} == {"full", "compact"}
    for row in prior["calls"]:
        assert row["result_info"]["status"] == "partial" and row["extract_field"]["status"] == "succeeded"
        assert all(re.fullmatch("[0-9a-f]{64}", row[k]["sha256"]) for k in keys)
    before = prior["modules_sha256_lf"]
    after = record["modules_sha256_lf"]
    assert before.keys() == after.keys()
    assert {file for file in before if after[file] != before[file]} == {
        "src/ls_prepost_mcp/domain/model/geometry.py",
        "src/ls_prepost_mcp/domain/results/lasso_backend.py",
        "src/ls_prepost_mcp/result_overview.py",
    }
    previous = record
    path = FOLDER / "pair-tensor.json"
    assert digest(path) == "ddc03ef7685565342775afe36d4d26bac9a908cc242902bd8bf0ced278d618ed"
    record = json.loads(path.read_bytes())
    assert record["actual_revision"] == "65c6664aa31bd18ea0d82a476e1b49158b7da6cd"
    assert record["capture_tree"] == "6361b011f11d0a5d4bbb301c132638fed6a5238c"
    assert all(record[k] == previous[k] for k in ("inputs", "scope", "result", "reference"))
    assert all(row["result_info"]["status"] == "partial" for row in previous["calls"])
    assert all(row["extract_field"]["status"] == "succeeded" for row in previous["calls"])
    assert len(set(ids + [row[k]["job"] for row in record["calls"] for k in keys])) == 12
    updated = record["modules_sha256_lf"]
    assert set(updated) - set(after) == {
        "src/ls_prepost_mcp/post_tools.py", "src/ls_prepost_mcp/field_metrics_tools.py",
    }
    assert {file for file in after if after[file] != updated[file]} == {"src/ls_prepost_mcp/tensor_field.py"}
    tensor = record
    tensor_files = updated
    record = previous
    path = FOLDER / "pair-basic.json"
    assert digest(path) == "8e53cc09c3b975bb162239441a55949167f27370886f3b4bdeeeca1ed95a72bb"
    record = json.loads(path.read_bytes())
    assert record["actual_revision"] == "faf8a945da605e8f87d4c8d27cdc8dc8bcc599dd"
    assert record["capture_tree"] == "507b9368ca3c1ec52d758cbeeed0bd64ab7342b8"
    assert record["source_snapshot_sha256"] == "87953a212b0105262c45544cc2c081a8b077f83a0b708d601bb4b96e6eff67e2"
    assert all(record[k] == previous[k] for k in ("inputs", "scope", "result", "reference"))
    assert all(row["result_info"]["status"] == "partial" for row in previous["calls"])
    assert all(row["extract_field"]["status"] == "succeeded" for row in previous["calls"])
    assert len(set(ids + [row[k]["job"] for row in record["calls"] for k in keys])) == 12
    standard = record["standard_elements_comparison"]
    assert standard["sha256_mesh_summary_and_eid_map"] == "e5e03b025ed9502caccc4df74c4cd08a3af8a18c245df02fb6165908efa57c95"
    assert standard["full_test_cases"] == 46
    updated = record["modules_sha256_lf"]
    assert set(updated) - set(after) == {
        "src/ls_prepost_mcp/post_tools.py", "src/ls_prepost_mcp/field_metrics_tools.py",
        "src/ls_prepost_mcp/domain/model/basic_elements.py", "src/ls_prepost_mcp/domain/model/fields.py",
        "src/ls_prepost_mcp/domain/model/tables.py", "src/ls_prepost_mcp/domain/model/schema.py",
        "tests/test_sequential_parts_minimal.py",
    }
    assert {file for file in after if after[file] != updated[file]} == {"examples/workflows/sequential_parts.py"}
    assert len(set(ids + [row[k]["job"] for data in (tensor, record) for row in data["calls"] for k in keys])) == 16
    assert tensor_files.keys() <= updated.keys()
    tensor_changes = {
        "src/ls_prepost_mcp/post_tools.py", "src/ls_prepost_mcp/field_metrics_tools.py",
        "src/ls_prepost_mcp/tensor_field.py",
    }
    assert {key for key in tensor_files if updated[key] != tensor_files[key]} == tensor_changes | {"examples/workflows/sequential_parts.py"}
    for row in tensor["calls"]:
        assert row["result_info"]["status"] == "partial" and row["extract_field"]["status"] == "succeeded"
        assert all(re.fullmatch("[0-9a-f]{64}", row[k]["sha256"]) for k in keys)
    updated = {**updated, **{file: tensor_files[file] for file in tensor_changes}}
    ids.extend(row[k]["job"] for data in (tensor, record) for row in data["calls"] for k in keys)
    basic = record
    path = FOLDER / "pair-selection.json"
    assert digest(path) == "4014f17e96b32a9cf2cf80f985ec17d499b1d6df9c4ad8b32d5520e27e6a87ca"
    record = json.loads(path.read_bytes())
    assert record["actual_revision"] == "4c0127043e33faf7cd5dab0c10f45aeb9de580e9"
    assert record["capture_tree"] == "9b52e042ae3f961409b79c5a68822c3cae0a5fd6"
    assert record["source_snapshot_sha256"] == "b3701ed10dea9bfa74dff7ef0e65046f6b611e335f162c47b56d29c5e41c4be5"
    assert all(record[k] == basic[k] for k in ("inputs", "scope", "result", "reference"))
    assert all(row["result_info"]["status"] == "partial" for row in basic["calls"])
    assert all(row["extract_field"]["status"] == "succeeded" for row in basic["calls"])
    assert len(set(ids + [row[k]["job"] for row in record["calls"] for k in keys])) == 20
    repeated = record["standard_elements_comparison"]
    assert repeated["sha256_mesh_summary_and_eid_map"] == standard["sha256_mesh_summary_and_eid_map"]
    assert repeated["full_test_cases"] == standard["full_test_cases"] == 46
    current = record["modules_sha256_lf"]
    assert current == updated
    earlier_pairs = record
    ids.extend(row[k]["job"] for row in earlier_pairs["calls"] for k in keys)
    assert all(row["result_info"]["status"] == "partial" for row in earlier_pairs["calls"])
    assert all(row["extract_field"]["status"] == "succeeded" for row in earlier_pairs["calls"])
    assert all(re.fullmatch("[0-9a-f]{64}", row[k]["sha256"]) for row in earlier_pairs["calls"] for k in keys)
    path = FOLDER / "pair-identify-selection.json"
    assert digest(path) == "7d135c97eb7780ab01b37f874952d0dd3b4658a5d91a0e882742a72ec8a45380"
    record = json.loads(path.read_bytes())
    assert record["actual_revision"] == "697188c77e727eee002844d48a96843b3463853b"
    assert record["capture_tree"] == "cddd01b08ba23c2e20e6b9b12862277afc3830f0"
    assert record["source_snapshot_sha256"] == "2bec092da6331ab7cd68a85283fe4780d3489958053cc844e0521566cd4fe100"
    assert all(record[k] == earlier_pairs[k] for k in ("inputs", "scope", "result", "reference"))
    assert len(set(ids + [row[k]["job"] for row in record["calls"] for k in keys])) == 24
    new_files = record["modules_sha256_lf"]
    assert new_files.keys() == current.keys()
    assert {k for k in new_files if current[k] != new_files[k]} == {"examples/workflows/paired_identify.py"}
    path = FOLDER / "pair-identify-basic.json"
    assert digest(path) == "268a7f166fd17f67e038815859ef787ce0ccf99902d7943b5701c642ebbed2d1"
    direct = json.loads(path.read_bytes())
    assert direct["actual_revision"] == "cd6ec07476e8c17c9c2474297bab990a6a28908e"
    assert direct["capture_tree"] == "f8c6b203dabffcf789904d9b9619e9268af8a4ce"
    assert direct["source_snapshot_sha256"] == "4e5701bc89800dd73da963b4c18acee99a484ff0ce306160d97be2ebfd2f1950"
    assert all(direct[k] == basic[k] == record[k] for k in ("inputs", "scope", "result", "reference"))
    assert {row["profile"] for row in direct["calls"]} == {"full", "compact"}
    assert len(direct["calls"]) == 2
    assert all(row["result_info"]["status"] == "partial" for row in direct["calls"])
    assert all(row["extract_field"]["status"] == "succeeded" for row in direct["calls"])
    assert all(re.fullmatch("[0-9a-f]{64}", row[k]["sha256"]) for row in direct["calls"] for k in keys)
    assert len(set(ids + [row[k]["job"] for run in (direct, record) for row in run["calls"] for k in keys])) == 28
    main_files = direct["modules_sha256_lf"]
    assert main_files.keys() == basic["modules_sha256_lf"].keys() == new_files.keys()
    assert {k for k, v in main_files.items() if v != basic["modules_sha256_lf"][k]} == {"examples/workflows/paired_identify.py"}
    assert {k for k, v in main_files.items() if v != new_files[k]} == tensor_changes
    previous = record
    path = FOLDER / "pair-current-geometry.json"
    assert digest(path) == "d4040e53db531788ed0b3e537b2e799e93f0acd7ca3a49ed680b876aa869e3e9"
    record = json.loads(path.read_bytes())
    assert record["actual_revision"] == "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd"
    assert record["capture_tree"] == "44c2ceabddab922de1da85e5093cf109f612443e"
    assert record["source_snapshot_sha256"] == "c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e"
    assert all(record[k] == previous[k] for k in ("inputs", "scope", "result", "reference"))
    assert len(previous["calls"]) == 2 and {r["profile"] for r in previous["calls"]} == {"full", "compact"}
    assert all(row["result_info"]["status"] == "partial" for row in previous["calls"])
    assert all(row["extract_field"]["status"] == "succeeded" for row in previous["calls"])
    assert all(re.fullmatch("[0-9a-f]{64}", row[k]["sha256"]) for row in previous["calls"] for k in keys)
    all_ids = ids + [row[k]["job"] for run in (direct, previous, record) for row in run["calls"] for k in keys]
    assert len(all_ids) == len(set(all_ids)) == 32
    measured = record["modules_sha256_lf"]
    assert set(measured) == set(new_files)
    assert {k for k in new_files if new_files[k] != measured[k]} == {
        "src/ls_prepost_mcp/domain/model/geometry.py", "src/ls_prepost_mcp/domain/model/schema.py",
        "src/ls_prepost_mcp/domain/results/lasso_backend.py", "src/ls_prepost_mcp/field_metrics_tools.py",
        "src/ls_prepost_mcp/tensor_field.py",
    }
    for file, checksum in new_files.items():
        if measured[file] != checksum:
            blob = subprocess.check_output(["git", "show", previous["actual_revision"] + ":" + file], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == checksum
    fresh = FOLDER / "pair-contact-geometry.json"
    assert digest(fresh) == "55b447204651f376d275597dea956a328752d3f80da3c0a6e6b81d151028d4f1"
    current = json.loads(fresh.read_bytes())
    assert current["actual_revision"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
    assert current["capture_tree"] == "84fa9528b71db30271b98daa337c49fe61ac10dc"
    assert current["source_snapshot_sha256"] == "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7"
    assert all(current[k] == record[k] for k in ("inputs", "scope", "result", "reference"))
    path = FOLDER / "pair-card-edits.json"
    assert digest(path) == "f5454ccb65321364d247d1dbb9e326d3eb01375966c846b64dc30aff3e0c0127"
    latest = json.loads(path.read_bytes())
    assert latest["actual_revision"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert latest["capture_tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert latest["source_snapshot_sha256"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    assert latest.keys() == current.keys()
    assert all(latest[k] == current[k] for k in ("inputs", "scope", "reference"))
    # The components and state_index_base CSV headers moved before units. Both exports were reread.
    assert current["result"]["raw_field_sha256"] == "196d68ad5e68c16e2bbe343a88b29f21562a16b8616b46f5af65b90f52af8591"
    assert latest["result"] == dict(
        current["result"], raw_field_sha256="3ce0008fb1b1b22c09631640b1101fddde7fab8cb3d2dd7e3887fead74577b70",
    )
    for batch in (record, current, latest):
        assert len(batch["calls"]) == 2 and {r["profile"] for r in batch["calls"]} == {"full", "compact"}
        assert all(row["result_info"]["status"] == "partial" for row in batch["calls"])
        assert all(row["extract_field"]["status"] == "succeeded" for row in batch["calls"])
        assert all(re.fullmatch("[0-9a-f]{64}", row[k]["sha256"]) for row in batch["calls"] for k in keys)
    additional = [row[k]["job"] for row in current["calls"] for k in keys]
    assert len(set(all_ids + additional)) == 36
    newest = [row[k]["job"] for row in latest["calls"] for k in keys]
    assert len(set(all_ids + additional + newest)) == 40
    live = current["modules_sha256_lf"]
    assert measured.keys() == live.keys()
    assert [k for k in measured if measured[k] != live[k]] == ["src/ls_prepost_mcp/domain/model/geometry.py"]
    for file, checksum in live.items():
        if measured[file] != checksum:
            blob = subprocess.check_output(["git", "show", record["actual_revision"] + ":" + file], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == measured[file]
    active = latest["modules_sha256_lf"]
    assert active.keys() == live.keys()
    assert {k for k in live if live[k] != active[k]} == {
        "src/ls_prepost_mcp/" + k + ".py" for k in (
            "domain/model/schema", "domain/results/lasso_backend", "field_metrics_tools", "post_tools", "tensor_field",
        )
    }
    path = FOLDER / "pair-routing.json"
    assert digest(path) == "d1184280bffa01cc78072ea14aa55b95cf3f07ead8117ca1925dabc0a969ef19"
    replay = json.loads(path.read_bytes())
    assert replay["actual_revision"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert replay["capture_tree"] == "a65b482710788d1c2250d84d62d5384235b52ff0"
    assert replay["source_snapshot_sha256"] == "bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496"
    assert replay.keys() == latest.keys()
    assert all(replay[k] == latest[k] for k in ("inputs", "scope", "result", "reference"))
    assert all(replay[k] != latest[k] for k in ("driver_sha256", "audit_sha256"))
    assert len(replay["calls"]) == 2 and {row["profile"] for row in replay["calls"]} == {"full", "compact"}
    replay_ids = [row[k]["job"] for row in replay["calls"] for k in keys]
    assert len(set(all_ids + additional + newest + replay_ids)) == 44
    assert all(re.fullmatch("[0-9a-f]{32}", value) for value in replay_ids)
    for row in replay["calls"]:
        previous, = (entry for entry in latest["calls"] if entry["profile"] == row["profile"])
        assert row["report_sha256"] != previous["report_sha256"]
        assert row["result_info"]["status"] == "partial" and row["extract_field"]["status"] == "succeeded"
        for key in keys:
            assert re.fullmatch("[0-9a-f]{64}", row[key]["sha256"])
            assert row[key]["sha256"] != previous[key]["sha256"]
    modules = replay["modules_sha256_lf"]
    assert modules.keys() == active.keys() | {
        "examples/workflows/engineering_request.py", "src/ls_prepost_mcp/server.py",
        "src/ls_prepost_mcp/compact_server.py", "src/ls_prepost_mcp/operation_registry.py",
        "src/ls_prepost_mcp/data/operations.json",
    }
    assert {name for name in active if modules[name] != active[name]} == {
        "src/ls_prepost_mcp/domain/model/geometry.py", "src/ls_prepost_mcp/domain/model/tables.py",
    }
    for file, token in modules.items():
        assert hashlib.sha256(before_mixed_picks(ROOT / file)).hexdigest() == token, file
    for file, token in active.items():
        if modules[file] != token:
            blob = subprocess.check_output(["git", "show", latest["actual_revision"] + ":" + file], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == token
        if live[file] != token:
            blob = subprocess.check_output(["git", "show", current["actual_revision"] + ":" + file], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == live[file]
    sources = record["inputs"]
    assert sources["all_published_d3plot_git_blobs_verified"] is True
    assert sources["ansys_revision"] == "f23145746df5a2711d5144bdcecf2bdca01bcdf4"
    assert sources["deck_url"] == "https://lsdyna.synopsys.com/wp-content/uploads/2023/01/contact.projectile.k.gz"
    assert sources["archive_sha256"] == "b4933c1089244436eef041e3af58f2610e1b7f618bb0f9cce37bcffb58889662"
    assert sources["input_bytes"] == 1022719
    calls = record["calls"]
    assert len(calls) == 2 and {r["profile"] for r in calls} == {"compact", "full"}
    assert len({r[k]["job"] for r in calls for k in ("result_info", "extract_field")}) == 4
    for row in calls:
        assert row["result_info"]["status"] == "partial"
        assert row["extract_field"]["status"] == "succeeded"
        assert all(re.fullmatch("[0-9a-f]{64}", row[k]["sha256"]) for k in ("result_info", "extract_field"))
    result = record["result"]
    assert result["keyword_sha256"] == "1cb05cf9205f4c107d77d7bdda8d5878d5ea10deeac5aa971b413340143a4183"
    earlier = json.loads((FOLDER / "mcp413.json").read_bytes())["runs"]["projectile"]
    assert result["input_status"] == earlier["reader_status"] == "partial"
    files = result["family_sha256"]
    assert set(files) == {"d3plot", *(f"d3plot{i:02d}" for i in range(1, 17))}
    index = "".join(f"{name}\t{files[name]}\n" for name in sorted(files))
    assert hashlib.sha256(index.encode()).hexdigest() == earlier["family_sha256"]


def test_complete_sequential_geometry_activity_and_peak_ambiguity():
    proof = json.loads((FOLDER / "pair.json").read_bytes())
    result = proof["result"]
    reference = proof["reference"]
    assert reference["coordinates"] == 3 * result["nodes"] == 23004
    assert reference["connectivity_ids"] == 8 * result["solids"] == 45312
    assert reference["owners"] == result["solids"] == 5664 and reference["max_coordinate_delta"] == 0
    assert result["state"] == 16 and result["stored_point"] == 1 and result["units"] == "as_stored"
    assert result["sequential"] == dict(nsort=1, narbs=13348, word_bytes=8, numbering_offset_bytes=592352)
    groups = result["parts"]
    assert [(p["declared_pid"], p["keyword_title"], p["active"], p["deleted"]) for p in groups] == [
        (1, "Projectile", 1491, 373), (2, "Plate", 3559, 241)]
    assert sum(p["deleted"] for p in groups) == 614
    assert sum(p["active"] for p in groups) * 6 == reference["stress_components"] == 30300
    assert result["sha256"] == "b81593f8a4019def00e85dbf83fcd8f6de6aa4d55e72a13b729f9e8ef0239347"
    for part, eid, tied, near in zip(groups, (1722, 2276), (1, 33), (1, 278), strict=True):
        peak = part["max_von_mises"]
        eigen = reference["principal_check"][str(part["declared_pid"])]
        assert peak["element_id"] == eid and peak["equal_maxima"] == tied
        assert eigen["absolute_difference"] == abs(peak["value"] - eigen["max_from_principal_values"]) <= 1e-14
        assert eigen["within_1e_minus_14"] == near
