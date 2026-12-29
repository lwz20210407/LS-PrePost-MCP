"""Check G03 direct feature-angle calls against both explicit-ID replays."""

import hashlib
import json
import re
import subprocess
from itertools import product

from tests.g03_part_scope_checks import (
    CURRENT,
    FEATURE,
    FEATURE_SOURCE,
    FEATURE_TREE,
    PAIRED,
    PAIRED_SOURCE,
    PAIRED_TREE,
    PID,
    PID_SOURCE,
    PID_TREE,
    ROOT,
    SEGMENT,
    SEGMENT_SOURCE,
    SEGMENT_TREE,
    check_feature_pairs,
    check_paired,
    check_pairs,
    check_part_pairs,
    check_segment_pairs,
    digest,
)
from tests.part_endpoint_evidence import check_endpoint_source
from tests.save_schema_evidence import assert_save_schema_extension


def test_typed_predicates_are_bound_to_the_checked_shell_implementation():
    path = FEATURE / "direct.json"
    assert digest(path) == "a59e6d17df6bab23a97c9e373459f7f2e4d3a21db82e466dcd5f9169b2a1026f"
    proof = json.loads(path.read_bytes())
    assert proof["schema"] == 1 and proof["task"] == "G03.1"
    assert proof["native_executed"] is proof["solver_executed"] is False
    assert proof["tree"] == FEATURE_TREE and proof["measured_source"] == FEATURE_SOURCE
    assert proof["source_before_after_equal"] and proof["source_file_count"] == 1143
    assert proof["previous_sha256_lf"] == digest(CURRENT / "states.json")
    assert proof["paired_sha256_lf"] == digest(FEATURE / "states.json")
    assert len(proof["sources"]) == 9
    assert {"src/ls_prepost_mcp/domain/model/shell_propagation.py",
            "src/ls_prepost_mcp/core/contracts.py"} <= proof["sources"].keys()

    assert re.fullmatch("[a-f0-9]{64}", proof["script"])

    path = SEGMENT / "direct.json"
    assert digest(path) == "68323d4e6c5526a3e1af41f800baf400f1d4031be1a60b27603c3f2fff8f483a"
    fresh = json.loads(path.read_bytes())
    assert fresh["schema"] == 1 and fresh["task"] == "G03.1"
    assert fresh["native_executed"] is fresh["solver_executed"] is False
    assert fresh["tree"] == SEGMENT_TREE and fresh["measured_source"] == SEGMENT_SOURCE
    assert fresh["source_before_after_equal"] and fresh["source_file_count"] == 1181
    assert fresh["previous_sha256_lf"] == digest(FEATURE / "states.json")
    assert fresh["paired_sha256_lf"] == digest(SEGMENT / "states.json")
    assert re.fullmatch("[a-f0-9]{64}", fresh["script"])
    new, old = fresh["sources"], proof["sources"]
    assert new.keys() == old.keys()
    assert {k for k in old if old[k] != new[k]} == {
        "src/ls_prepost_mcp/core/contracts.py", "src/ls_prepost_mcp/domain/model/geometry.py",
        "src/ls_prepost_mcp/domain/model/selectors.py", "src/ls_prepost_mcp/model_target_tools.py",
    }
    path = PAIRED / "direct.json"
    assert digest(path) == "f5fa7b6f275aaf505959b391b79e4c3bff55692e5e262ec3794f1d06944c61da"
    latest = json.loads(path.read_bytes())
    assert latest["schema"] == 1 and latest["task"] == "G03.1"
    assert latest["native_executed"] is latest["solver_executed"] is False
    assert latest["tree"] == PAIRED_TREE and latest["measured_source"] == PAIRED_SOURCE
    assert latest["source_before_after_equal"] and latest["source_file_count"] == 1226
    assert latest["previous_sha256_lf"] == digest(SEGMENT / "states.json")
    assert latest["paired_sha256_lf"] == digest(PAIRED / "states.json")
    assert re.fullmatch("[a-f0-9]{64}", latest["script"])
    old, new = new, latest["sources"]
    assert new.keys() == old.keys()
    assert {k for k in old if old[k] != new[k]} == {
        "src/ls_prepost_mcp/entity_query.py", "src/ls_prepost_mcp/model_target_tools.py",
    }

    path = PID / "direct.json"
    assert digest(path) == "265b9dd47685f1cdf4f73f2cf7f2cabaffe30b0e5a4147fe9a7c764716dc5b9a"
    latest = json.loads(path.read_bytes())
    assert latest["schema"] == 1 and latest["task"] == "G03.1"
    assert latest["native_executed"] is latest["solver_executed"] is False
    assert latest["tree"] == PID_TREE and latest["measured_source"] == PID_SOURCE
    assert latest["source_before_after_equal"] and latest["source_file_count"] == 1240
    assert latest["previous_sha256_lf"] == digest(PAIRED / "states.json")
    assert latest["paired_sha256_lf"] == digest(PID / "states.json")
    assert re.fullmatch("[a-f0-9]{64}", latest["script"])
    old, new = new, latest["sources"]
    assert new.keys() == old.keys()
    assert {k for k in old if old[k] != new[k]} == {"src/ls_prepost_mcp/domain/model/selectors.py"}
    path = PID.parent / "g03-geometry-replay/direct.json"
    assert digest(path) == "2f7d4c7fa3f1f306d815a7fabcab693e8702af172f8a163ad62d7c05b8a1a1c0"
    geometry = json.loads(path.read_bytes())
    assert geometry["schema"] == 1 and geometry["task"] == "G03.1"
    assert geometry["native_executed"] is geometry["solver_executed"] is False
    assert geometry["tree"] == "44c2ceabddab922de1da85e5093cf109f612443e"
    assert geometry["measured_source"] == {
        "actual_git_head": "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd",
        "source_snapshot_sha256": "c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e",
        "git_diff_sha256": PID_SOURCE["git_diff_sha256"],
        "working_tree_dirty": False,
    }
    assert geometry["source_before_after_equal"] and geometry["source_file_count"] == 1282
    assert geometry["previous_sha256_lf"] == digest(PAIRED / "states.json")
    assert geometry["paired_sha256_lf"] == digest(PID / "states.json")
    assert re.fullmatch("[a-f0-9]{64}", geometry["script"])
    changed = geometry["sources"]
    assert new.keys() == changed.keys()
    assert {k for k in new if new[k] != changed[k]} == {
        "src/ls_prepost_mcp/domain/model/geometry.py", "src/ls_prepost_mcp/model_target_tools.py",
    }
    for name, token in new.items():
        if changed[name] != token:
            blob = subprocess.check_output(["git", "show", PID_SOURCE["actual_git_head"] + ":" + name], cwd=ROOT)
            assert hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest() == token
    current_file = PID.parent / "g03-contact-geometry/direct.json"
    assert digest(current_file) == "f67fedd230358f64de5d6634505f4677fcbf809fc2bc57203d14348021d00169"
    current = json.loads(current_file.read_bytes())
    assert current["tree"] == "84fa9528b71db30271b98daa337c49fe61ac10dc" and current["source_file_count"] == 1295
    assert current["measured_source"] == dict(
        geometry["measured_source"],
        actual_git_head="426616d8770b2c9db0ccd2f9e13104891230b436",
        source_snapshot_sha256="fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7",
    )
    assert geometry.keys() == current.keys()
    assert {key for key in current if current[key] != geometry[key]} == {
        "measured_source", "source_file_count", "tree", "sources", "rows",
    }
    assert current["sources"].keys() == changed.keys()
    assert {k for k in changed if changed[k] != current["sources"][k]} == {
        "src/ls_prepost_mcp/domain/model/geometry.py", "src/ls_prepost_mcp/model_target_tools.py",
    }
    path = PID.parent / "g03-scope-edit/direct.json"
    assert digest(path) == "fbe3da8842e3853f2ae27a62284bc93d95c6cb8bdb96fe825f20878a7b6760d6"
    repeat = json.loads(path.read_bytes())
    assert repeat.keys() == current.keys()
    assert {k for k in repeat if repeat[k] != current[k]} == {"source_file_count", "tree", "measured_source", "rows"}
    assert repeat["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4" and repeat["source_file_count"] == 1333
    assert repeat["measured_source"] == dict(
        current["measured_source"], actual_git_head="ee5d35c810e1eec60c47a9795940f082dfe33741",
        source_snapshot_sha256="ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1",
    )
    latest_path = PID.parent / "g03-set-validation-edit/direct.json"
    assert digest(latest_path) == "c920bab6278062839ff6879fe63d737f4b22fa860d0cadb58f205101184a9752"
    latest = json.loads(latest_path.read_bytes())
    assert latest.keys() == repeat.keys()
    assert {k for k in latest if latest[k] != repeat[k]} == {
        "source_file_count", "tree", "measured_source", "sources", "rows",
    }
    assert latest["tree"] == "a65b482710788d1c2250d84d62d5384235b52ff0" and latest["source_file_count"] == 1349
    assert latest["measured_source"] == dict(
        repeat["measured_source"], actual_git_head="b4574709761d16d133ba3e86a6c622023f97fef5",
        source_snapshot_sha256="bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496",
    )
    assert latest["sources"].keys() == repeat["sources"].keys()
    assert {k for k in latest["sources"] if latest["sources"][k] != repeat["sources"][k]} == {
        "src/ls_prepost_mcp/domain/model/geometry.py",
    }
    refreshed_path = PID.parent / "g03-property-validation-edit/direct.json"
    assert digest(refreshed_path) == "96070f276b005a0b43630587df2d908e4628fa027b96b3c4abcd30eaf2520b27"
    refreshed = json.loads(refreshed_path.read_bytes())
    assert refreshed.keys() == latest.keys()
    assert {k for k in refreshed if refreshed[k] != latest[k]} == {
        "source_file_count", "tree", "measured_source", "sources", "rows",
    }
    assert refreshed["tree"] == "256242729c50f184b4c1bdc64b631ebfb2a61b85" and refreshed["source_file_count"] == 1353
    assert refreshed["measured_source"] == dict(
        latest["measured_source"], actual_git_head="2d5d432e0bab94fb94d7b771a25aef5d08738874",
        source_snapshot_sha256="d80d00a2951fc179ad88442faa4878a2594b1b4d1c5c97dd47a239badc6c11d5",
    )
    assert refreshed["sources"].keys() == latest["sources"].keys()
    assert {k for k in refreshed["sources"] if refreshed["sources"][k] != latest["sources"][k]} == {
        "src/ls_prepost_mcp/model_target_tools.py",
    }
    for name, token in refreshed["sources"].items():
        if name == "src/ls_prepost_mcp/model_target_tools.py":
            assert_save_schema_extension(ROOT / name, token)
        else:
            check_endpoint_source(name, token)


def test_each_typed_call_reproduces_prior_and_same_source_plans_without_injected_ids():
    prior_rows = _check_direct(FEATURE, check_part_pairs, check_feature_pairs)
    current = _check_direct(SEGMENT, check_feature_pairs, check_segment_pairs)
    different = {"previous", "previous_sha256", "job", "receipt_sha256", "paired_job", "paired_sha256"}
    for key, row in current.items():
        before = prior_rows[key]
        assert row["previous"] == before["paired_job"]
        assert row["previous_sha256"] == before["paired_sha256"]
        assert row == dict(before, **{k: row[k] for k in different})
    old_ids = {row[k] for row in prior_rows.values() for k in ("job", "paired_job", "previous")}
    assert len(old_ids | {row[k] for row in current.values() for k in ("job", "paired_job")}) == 180
    latest = _check_direct(PAIRED, check_segment_pairs, check_paired)
    for key, row in latest.items():
        before = current[key]
        assert row["previous"] == before["paired_job"]
        assert row["previous_sha256"] == before["paired_sha256"]
        assert row == dict(before, **{k: row[k] for k in different})
    old_ids.update(row[k] for row in current.values() for k in ("job", "paired_job"))
    assert len(old_ids | {row[k] for row in latest.values() for k in ("job", "paired_job")}) == 252
    current = _check_direct(PID, check_paired, check_pairs)
    for key, row in current.items():
        before = latest[key]
        assert row["previous"] == before["paired_job"]
        assert row["previous_sha256"] == before["paired_sha256"]
        assert row == dict(before, **{k: row[k] for k in different})
    old_ids.update(row[k] for row in latest.values() for k in ("job", "paired_job"))
    assert len(old_ids | {row[k] for row in current.values() for k in ("job", "paired_job")}) == 324

    # The paired and PID state plans are reused verbatim. Every direct selector call is fresh.
    old_ids.update(row[k] for row in current.values() for k in ("job", "paired_job"))
    latest = _check_direct(PID.parent / "g03-geometry-replay", check_paired, check_pairs)
    for key, row in latest.items():
        assert row == dict(current[key], job=row["job"], receipt_sha256=row["receipt_sha256"])
    assert len(old_ids | {row["job"] for row in latest.values()}) == 360
    old_ids.update(row["job"] for row in latest.values())
    fresh = _check_direct(PID.parent / "g03-contact-geometry", check_paired, check_pairs)
    for key, row in fresh.items():
        assert row == dict(latest[key], job=row["job"], receipt_sha256=row["receipt_sha256"])
    assert len(old_ids | {row["job"] for row in fresh.values()}) == 396
    old_ids.update(row["job"] for row in fresh.values())
    repeat = _check_direct(PID.parent / "g03-scope-edit", check_paired, check_pairs)
    for key, row in repeat.items():
        assert row == dict(fresh[key], job=row["job"], receipt_sha256=row["receipt_sha256"])
    assert len(old_ids | {row["job"] for row in repeat.values()}) == 432
    old_ids.update(row["job"] for row in repeat.values())
    latest = _check_direct(PID.parent / "g03-set-validation-edit", check_paired, check_pairs)
    for key, row in latest.items():
        assert row == dict(repeat[key], job=row["job"], receipt_sha256=row["receipt_sha256"])
    assert len(old_ids | {row["job"] for row in latest.values()}) == 468
    old_ids.update(row["job"] for row in latest.values())
    refreshed = _check_direct(PID.parent / "g03-property-validation-edit", check_paired, check_pairs)
    for key, row in refreshed.items():
        assert row == dict(latest[key], job=row["job"], receipt_sha256=row["receipt_sha256"])
    assert len(old_ids | {row["job"] for row in refreshed.values()}) == 504


def _check_direct(folder, older, latest):
    proof = json.loads((folder / "direct.json").read_bytes())
    previous, older_jobs = older("states")
    paired, paired_jobs = latest("states")
    _, older_surface = older("surface")
    _, surface = latest("surface")
    prior = {row["tag"]: row for row in previous["cases"]}
    plans = {row["tag"]: row for row in paired["cases"]}
    counts = {"bolt": (556, 24), "tight": (0, 1), "empty": (1, 0), "tri": (46, 42), "air": (9, 9), "hat": (700, 1)}
    assert plans.keys() == prior.keys() == counts.keys()
    keys = set(product(plans, ("full", "compact"), ("keyword", "reference", "deformed")))
    rows = {(r["scenario"], r["profile"], r["frame"]): r for r in proof["rows"]}
    assert len(rows) == len(proof["rows"]) == 36 and set(rows) == keys
    assert sum(row["count"] for row in rows.values()) == 5402
    jobs, hashes = set(), set()
    independent = {"previous", "paired_job", "job", "previous_sha256", "paired_sha256", "receipt_sha256", "profile"}
    for (tag, profile, name), row in rows.items():
        plan = plans[tag]
        deformed = name == "deformed"
        frame = plan["frames"]["deformed" if deformed else "reference"]
        assert row["state"] == (plan["state"] if deformed else None)
        assert row["scope_count"] == plan["scope_count"]
        assert row["grown"] == frame["grown"]["count"]
        assert row["count"] == frame["shells"]["count"] == counts[tag][int(deformed)]
        assert row["ids_sha256"] == frame["shells"]["sha256"]
        expected = dict(kind="feature_angle", part_ids=plan["part_ids"], seed_shell_ids=[plan["seed_id"]],
                        feature_angle_degrees=plan["feature_angle_degrees"])
        box = plan["centroid_box"]
        if box is not None:
            expected = dict(kind="boolean", operator="intersection",
                            operands=[expected, dict(kind="box", minimum=box[:3], maximum=box[3:])])
        assert row["predicate"] == expected
        assert row["status"] == "partial" and row["warnings"]
        if name == "keyword":
            assert row["warnings"] == ["Ownership/bounds omit unsupported element connectivity"]
        else:
            assert row["warnings"][-1].startswith("d3plot does not identify keyword material/section")
            assert len(row["warnings"]) == (2 if row["count"] else 1)
        for key in ("inputs_sha256", "entities_sha256", "ids_sha256"):
            assert re.fullmatch("[a-f0-9]{64}", row[key])
        assert row["previous"] == prior[tag]["runs"][profile][name]
        assert row["paired_job"] == plan["runs"][profile][name]
        for key in ("job", "previous", "paired_job"):
            assert re.fullmatch("[a-f0-9]{32}", row[key]) and row[key] not in jobs
            jobs.add(row[key])
        for key in ("receipt_sha256", "previous_sha256", "paired_sha256"):
            assert re.fullmatch("[a-f0-9]{64}", row[key]) and row[key] not in hashes
            hashes.add(row[key])
        full = rows[tag, "full", name]
        assert {k: v for k, v in row.items() if k not in independent} == {
            k: v for k, v in full.items() if k not in independent
        }
    assert len(hashes) == len(jobs) == 108
    direct = {row["job"] for row in rows.values()}
    assert len(direct) == 36 and direct.isdisjoint(older_jobs | paired_jobs | older_surface | surface)
    return rows
