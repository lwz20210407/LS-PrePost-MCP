"""Bind the compact MCP calls to the exact input families and the printed native scales."""
from __future__ import annotations

import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path

from tests.compact_policy_evidence import assert_compact_direct_extension
from tests.fringe_archive_evidence import assert_archive_module
from tests.server_policy_evidence import assert_server_extension
from tests.version_policy_evidence import assert_version_extension

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
PATH = EVIDENCE / "q02-variable-matrix/observations.json"


def sha(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load():
    assert sha(PATH) == "58e518b53f24bbd280e182ded3ef13123da45f1d6e8381c2c5aa9479fdfe88d8"
    return json.loads(PATH.read_bytes())


def check_print(label, expected, digits):
    if expected.is_zero():
        assert Decimal(label).is_zero()
    else:
        step = Decimal(1).scaleb(expected.adjusted() + 1 - digits)
        assert abs(Decimal(label) - expected) <= step / 2


def verify(row, families, version="4.13.0.1"):
    args = row["arguments"]
    assert row["family_sha256"] == families[row["source"]]["family_sha256"]
    assert row["status"] == "succeeded" and row["version"] == version
    assert row["state"] == args["state"] and row["rows"] > 0 and row["colored_pixels"] > 0
    assert row["backend"] == "lsprepost" and args["averaging"] == "none"
    assert args["view"] == "isometric" and args["units"] == args["time_units"] == "as_stored"
    assert row["titles"]["quantity"] == args["quantity"]
    assert row["titles"]["result_label_kind"] == "native" and row["titles"]["result_name"]
    if row["titles"]["source"]:
        assert row["titles"]["status"] == "named"
        assert row["titles"]["observed"] == row["titles"]["source"]
    else:
        assert row["titles"]["status"] == "empty_source_placeholder" and row["titles"]["observed"] is None
    for key in ("manifest", "program", "commands", "process", "engine", "source_table", "native", "png", "values"):
        assert re.fullmatch("[a-f0-9]{64}", row[key + "_sha256"])
    assert row["time_digits"] in (5, 6)
    check_print(row["image_time"], Decimal(str(row["time"])), row["time_digits"])
    low, high = (Decimal(str(row["field_" + k])) for k in ("min", "max"))
    assert low < high and len(row["ticks"]) == 11
    for label, value in (("min", low), ("max", high)):
        assert row[label + "_id"] in row[label + "_at"]
        check_print(row[label + "_display"], value, 6)
    for index, tick in enumerate(row["ticks"]):
        check_print(tick, ((10 - index) * high + index * low) / 10, 4)
    for key in ("max_abs_native", "max_abs_table"):
        assert 0 <= row[key] <= 1.000002e-6 * max(abs(float(low)), abs(float(high)))


def test_compact_mcp_uses_the_same_families_and_independent_jobs():
    data = load()
    source = data["source"]
    assert source["head"] == "65c6664aa31bd18ea0d82a476e1b49158b7da6cd"
    assert source["tree"] == "6361b011f11d0a5d4bbb301c132638fed6a5238c"
    assert source["snapshot"] == "4fe13d201ff17c7627394d750de59fbe4b58796e8fdab86a9abd84b515731937"
    assert not source["candidate"] and len(source["pins"]) == 36
    # The archived run used the exact pre-G01 policy. Validate both the old bytes and the current addition.
    policy = "src/ls_prepost_mcp/native/versions.py"
    assert_version_extension(ROOT / policy, source["pins"][policy])
    fresh = PATH.with_name("replay-d56.json")
    assert sha(fresh) == "7a56b67048f9275d55384edccac0d0f80d8d28bee9ac366423e97a9f2f5af570"
    rerun = json.loads(fresh.read_bytes())
    latest = rerun["source"]
    assert latest["head"] == "9d77ff8f0070e80a7162c399969cc46dbb07ad93"
    assert latest["tree"] == "b039eef489d9815e59a6841618defa14799c9f98"
    assert latest["snapshot"] == "f1c33484e536f3b282cd8ce597a5df192b0c26d804e8509b6f742794a20d9509" and latest["candidate"] is False
    assert rerun["material_sha256"] == "dc60e5e627183312b1d4cf5cb5ce9b66e9a1a02295247a05994a6de85c344b8d"
    assert rerun["captures"]["matrix"]["capture_sha256"] == "ed8ac41f76e276024135a89550d823b5e92fcf44285513b9820cf10c091ca28b"
    assert rerun["captures"]["material_cases"]["capture_sha256"] == "952e7fe31e0735d54c80891d04a65506a4997e3f7fd085ee6f42022616ece817"
    for key in ("profile", "profile_hashes", "reader_sha256", "sources"):
        assert data[key] == rerun[key]
    before, after = source["pins"], latest["pins"]
    assert after.keys() == before.keys() | {
        "src/ls_prepost_mcp/field_publication.py", "src/ls_prepost_mcp/domain/results/physical.py"
    }
    assert {k for k in before if after[k] != before[k]} == {
        "src/ls_prepost_mcp/" + name + ".py"
        for name in ("domain/results/lasso_backend", "field_metrics_tools", "history_tools", "native/versions",
                     "result_validity", "server", "tensor_field")
    }
    assert_server_extension(ROOT / "src/ls_prepost_mcp/server.py", after["src/ls_prepost_mcp/server.py"])
    _check_current_source(after)
    _compare_replay(data, rerun)
    families = json.loads((EVIDENCE / "q02-fringe-display/titles.json").read_bytes())["sources"]
    assert set(data["sources"]) == {"bolt", "ansys-solid", "uqpy", "solid-int"}
    for name, family in data["sources"].items():
        assert family == families[name]
    assert data["profile"] == "compact" and data["profile_hashes"]["version"] == "4.13.0.1"
    jobs = []
    for section in ("matrix", "material_cases"):
        for key, row in data[section].items():
            if key == "solid-thickness":
                assert section == "matrix"
                continue
            verify(row, families)
            jobs.extend((row["job"], row["jobs"]["render"]))
    assert all(re.fullmatch("[a-f0-9]{32}", job) for job in jobs)
    assert len(set(jobs)) == len(jobs) == 46
    old = {item["render"] for item in data["comparison"].values() if "render" in item}
    assert len(old) == 21 and old.isdisjoint(jobs)


def test_matrix_covers_stored_fields_and_preserves_the_solid_thickness_refusal():
    data = load()
    rows = data["matrix"]
    fields = {
        "stress_x", "stress_y", "stress_z", "stress_xy", "stress_yz", "stress_zx", "von_mises",
        "effective_plastic_strain", "disp_z", "velo_z", "thickness",
    }
    assert set(rows) == {mesh + "-" + q for mesh in ("solid", "shell") for q in fields}
    assert sum(row.get("rows", 0) for row in rows.values()) == 5563
    for key, row in rows.items():
        mesh, quantity = key.split("-", 1)
        args = row["arguments"]
        assert args["quantity"] == quantity
        if quantity in ("disp_z", "velo_z"):
            assert args["family"] == "node" and row["source"] == "solid-int" and args["state"] == 22
            assert (args["part_id"], row["rows"]) == ((1000, 30) if mesh == "solid" else (3000, 15))
            continue
        assert args["family"] == mesh
        if key == "solid-thickness":
            assert row["source"] == "solid-int" and args["part_id"] == 1000
            assert row["status"] == "unsupported_no_job" and not row["physical_channel"]
            assert row["reason"] == "Quantity and entity family disagree"
            assert {"job", "jobs", "png_sha256", "rows"}.isdisjoint(row)
        elif key == "shell-thickness":
            assert row["source"] == "bolt" and args["part_id"] == 20
            assert args["state"] == 102 and row["field_min"] > 0 and row["rows"] == 556
        elif mesh == "solid":
            assert row["source"] == "ansys-solid" and row["rows"] == 548 and row["state"] == 22
        elif quantity == "effective_plastic_strain":
            assert row["source"] == "solid-int" and args["part_id"] == 3000 and row["rows"] == 8
            assert args["layer"] == "mid" and args["stored_point"] == 1
        else:
            assert row["source"] == "uqpy" and row["rows"] == 75 and row["state"] == 40
            assert args["layer"] == "mid" and args["stored_point"] == "auto" and row["point"] == 1


def test_original_render_records_are_distinct_from_current_measurements():
    data = load()
    assert set(data["comparison"]) == set(data["matrix"])
    for key, old in data["comparison"].items():
        if key == "solid-thickness":
            assert not old["available"]
            continue
        path = ROOT / old["file"]
        assert sha(path) == old["sha256_lf"]
        field, index = old["pointer"][1:].split("/")
        record = json.loads(path.read_bytes())[field][int(index)]
        row = data["matrix"][key]
        assert old["input"] == {"source": row["source"], "arguments": row["arguments"]}
        assert row["time"] == old["time"] and row["rows"] == old["native_rows"]
        for bound in ("min", "max"):
            assert row["field_" + bound] == old[bound]
        assert record["jobs"]["render"] == old["render"]
        assert record["family_sha256"] == row["family_sha256"]
        hashes = record.get("hashes", record.get("sha256"))
        native = "native.txt" if row["arguments"]["family"] == "node" else "native.csv"
        assert hashes[native] == old["data_sha256"] and hashes["fringe.png"] == old["png_sha256"]


def test_plastic_strain_is_backed_by_positive_material_cases():
    data = load()
    counterexample = data["matrix"]["solid-effective_plastic_strain"]
    assert counterexample["negative_stored"] == 542 and counterexample["field_min"] < 0
    proof = data["material"]
    assert proof["keyword_sha256"] == "bf4a1d170c679d151964725e5e9433b225dc65b40bd74cb13d54b521bb0a5359"
    assert proof["nodes"] == 2126 and proof["coordinates"] == 6378 and proof["blank_coordinates_checked_zero"] == 8
    assert set(data["material_cases"]) == {"solid-effective_plastic_strain", "shell-effective_plastic_strain"}
    for mesh, pid, cells, nodes_per_cell, nonzero in [("solid", 10, 784, 8, 744), ("shell", 20, 556, 4, 535)]:
        row = data["material_cases"][mesh + "-effective_plastic_strain"]
        part = proof["parts"][mesh]
        assert row["source"] == "bolt" and row["arguments"]["family"] == mesh and row["state"] == 102
        assert part["part"] == part["material_id"] == row["arguments"]["part_id"] == pid
        assert part["section"] == "*SECTION_" + mesh.upper() and part["material"] == "*MAT_PLASTIC_KINEMATIC"
        assert part["elements"] == row["rows"] == cells and part["ordered_corners"] == cells * nodes_per_cell
        assert part["positions"] == 102 * cells and part["nonzero_last"] == nonzero
        assert part["first_max"] == part["minimum_step"] == part["decreases"] == row["negative_stored"] == 0
        assert row["field_min"] == part["last_min"] == 0 and row["field_max"] == part["last_max"] > 0
    assert data["material_cases"]["shell-effective_plastic_strain"]["arguments"]["layer"] == "mid"
    layer = json.loads((EVIDENCE / "q02-shell-layer/verified-d14.json").read_bytes())
    assert data["layer"] in layer["layer_selection"]
    assert data["layer"]["selector"] == "mid" and data["layer"]["point"] == 1
    assert data["layer"]["version"] == "4.13.0.1" and data["layer"]["max_abs"] == 0


def _compare_replay(previous, rerun):
    ids = []
    for section in ("matrix", "material_cases"):
        assert previous[section].keys() == rerun[section].keys()
        for key, old in previous[section].items():
            current = rerun[section][key]
            if key == "solid-thickness":
                assert current == old
                continue
            verify(current, rerun["sources"])
            assert current.keys() == old.keys()
            assert {k for k in old if current[k] != old[k]} == {
                "job", "jobs", "manifest_sha256", "process_sha256", "engine_sha256"
            }
            assert old["jobs"].keys() == current["jobs"].keys()
            for row in (old, current):
                ids.extend([row["job"], *row["jobs"].values()])
    assert len(ids) == len(set(ids)) == 234
    assert all(re.fullmatch("[a-f0-9]{32}", job) for job in ids)


def test_native_variable_matrix_across_five_builds():
    profile_names = ["full", "compact", "full", "compact", "full"]
    path = PATH.with_name("five-builds-d56.json")
    assert sha(path) == "cdb8ab0d673e66f1c9fc0a9827405ad6203550bddebef5628571db08b633f2c8"
    runs = json.loads(path.read_bytes())
    replay = json.loads(PATH.with_name("replay-d56.json").read_bytes())
    common = replay["captures"]["matrix"]
    assert len(runs) == len(profile_names)
    jobs = set()
    programs = set()
    expected_fields = {
        "solid-" + name: i for i, name in enumerate((
            "stress_x", "stress_y", "stress_z", "stress_xy", "stress_yz", "stress_zx", "effective_plastic_strain"
        ), 1)
    }
    for family in ("shell", "solid"):
        expected_fields[family + "-disp_z"] = 19
        expected_fields[family + "-velo_z"] = 23
    expected_fields["shell-thickness"] = 67
    volatile = {
        "version", "job", "jobs", "process_sha256", "engine_sha256", "manifest_sha256", "png_sha256",
        "colored_pixels", "image_time", "time_digits",
    }
    for version_id, (profile, run) in enumerate(zip(profile_names, runs, strict=True), 10):
        version = f"4.{version_id}.0.1"
        identity = run["profile_hashes"]
        assert identity["version"] == version and run["profile"] == profile
        assert all(re.fullmatch("[a-f0-9]{64}", identity[k]) for k in ("exe_sha256", "config_sha256"))
        programs.add(identity["exe_sha256"])
        changes = run["changes"]
        assert changes.keys() == replay["matrix"].keys()
        rows = {}
        unique = []
        for label, prior in replay["matrix"].items():
            delta = changes[label]
            row = rows[label] = {**prior, **delta}
            if label == "solid-thickness":
                assert delta.keys() <= {"raw_sha256"} and row["status"] == "unsupported_no_job"
                assert "job" not in row and not row["physical_channel"]
                continue
            assert row["jobs"].keys() == prior["jobs"].keys()
            assert row["titles"]["result_name"].casefold() == prior["titles"]["result_name"].casefold()
            assert row["titles"] == dict(prior["titles"], result_name=row["titles"]["result_name"])
            if version_id == 14:
                assert delta.keys() <= volatile | {
                    "commands_sha256", "program_sha256", "render_mode", "image_size", "window_field", "titles"
                }
                assert row["image_size"] == [1657, 767] and row["render_mode"] == "private_desktop"
                assert row["window_field"] == expected_fields.get(label)
            else:
                assert delta.keys() <= volatile
            verify(row, replay["sources"], version)
            unique.extend((row["job"], *row["jobs"].values()))
        assert sum(r.get("rows", 0) for r in rows.values()) == 5563
        assert sum(r["status"] == "succeeded" for r in rows.values()) == 21
        assert rows["solid-effective_plastic_strain"]["negative_stored"] == 542
        assert len(unique) == len(set(unique)) == 107 and jobs.isdisjoint(unique)
        assert all(re.fullmatch("[a-f0-9]{32}", uid) for uid in unique)
        jobs.update(unique)
        rebuilt = {k: v for k, v in run.items() if k not in ("archive_sha256", "changes")}
        rebuilt.update({k: replay[k] for k in ("source", "sources", "reader_sha256")})
        rebuilt.update(capture_sha256=common["capture_sha256"], drivers=common["drivers"], observations=rows)
        raw = (json.dumps(rebuilt, indent=2, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n").encode()
        assert hashlib.sha256(raw).hexdigest() == run["archive_sha256"]
        if version_id == 13:
            assert run["archive_sha256"] == common["archive_sha256"] and rows == replay["matrix"]
    assert len(programs) == 5 and len(jobs) == 535


def _check_current_source(before):
    file = PATH.with_name("reader-d65.json")
    assert sha(file) == "f97c168807b2141725849e48f1eb42a3ad2454f5bb25ae78743647b2bc13b586"
    report = json.loads(file.read_bytes())
    assert report["previous"] == sha(PATH.with_name("five-builds-d56.json"))
    assert report["capture_sha256"] == "e203dcb439d6492cedadd1f2217d76b95011922195496075055722882fd1e6d2"
    source = report["source"]
    assert source["head"] == "bbd99685d45173795822b1aff599f5c12858c045"
    assert source["tree"] == "831c8de3da4a678325062935efb799940c51b032"
    assert source["snapshot"] == "aa815b9b3e6ef36ed2d0fc44779fd6686488d71b2b8cace1011f255a2a97de48"
    assert source["candidate"] is False
    after = source["pins"]
    assert before.keys() == after.keys() and len(after) == 38
    assert {name for name in before if before[name] != after[name]} == {
        "src/ls_prepost_mcp/" + name + ".py"
        for name in ("domain/results/lasso_backend", "field_metrics_tools", "field_publication",
                     "fringe_sampling", "post_tools", "server", "service", "tensor_field")
    }
    for name, checksum in after.items():
        if name == "src/ls_prepost_mcp/compact_server.py":
            # The measured render_fringe requests used direct dispatch in engineering_request.call.
            assert_compact_direct_extension(ROOT / name, checksum)
        else:
            assert_archive_module(ROOT / name, checksum)
    return report


def _encoded_digest(data):
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    return hashlib.sha256(raw.encode()).hexdigest()


def test_new_field_tables_preserve_physical_values_and_rendered_scales_on_all_five_builds():
    earlier = json.loads(PATH.with_name("five-builds-d56.json").read_bytes())
    replay = json.loads(PATH.with_name("replay-d56.json").read_bytes())
    proof = _check_current_source(replay["source"]["pins"])
    assert len(earlier) == len(proof["profiles"]) == 5
    assert proof["sources"] == replay["sources"]
    attempts = proof["interrupted"]
    assert attempts["status"] == "interrupted" and attempts["accepted"] is False
    assert attempts["attempt"] == "4.14.0.1" and len(attempts["checked"]) == 17
    abandoned = {x[k] for x in attempts["checked"].values() for k in ("job", "render")}
    assert len(abandoned) == 34
    jobs = set()
    for old, current in zip(earlier, proof["profiles"], strict=True):
        version = old["profile_hashes"]["version"]
        assert old["changes"].keys() == current["changes"].keys() == replay["matrix"].keys()
        rows = {}
        restored = {}
        uid = set()
        for key, original in replay["matrix"].items():
            prior = {**original, **old["changes"][key]}
            delta = current["changes"][key]
            row = rows[key] = {**prior, **delta}
            if key == "solid-thickness":
                assert row == prior and row["status"] == "unsupported_no_job" and "job" not in row
                continue
            verify(row, proof["sources"], version)
            keys = {"job", "jobs", "manifest_sha256", "process_sha256", "engine_sha256"}
            if row["arguments"]["family"] != "node" and key != "shell-thickness":
                keys |= {"max_abs_table", "source_table_sha256"}
                assert row["max_abs_table"] < prior["max_abs_table"]
                restored[key] = prior["source_table_sha256"]
            if key in current["pixels_changed"]:
                keys.add("png_sha256")
                pixels = current["pixels_changed"][key]
                left, top, right, bottom = pixels["bbox_xyxy"]
                assert version == "4.11.0.1" and 6 <= left <= right <= 108 and 2517 <= top <= bottom <= 2543
                assert 0 < pixels["pixels"] <= (right - left + 1) * (bottom - top + 1)
            assert delta.keys() == keys == {k for k in prior if prior[k] != row[k]}
            assert prior["jobs"].keys() == row["jobs"].keys()
            assert all(row["jobs"][k] != v for k, v in prior["jobs"].items())
            for record in (row, prior):
                uid.update([record["job"], *record["jobs"].values()])
        assert restored == current["restored_table_sha256"] and len(restored) == 16
        assert len(current["pixels_changed"]) == (21 if version == "4.11.0.1" else 0)
        assert len(uid) == 214 and uid.isdisjoint(jobs | abandoned)
        assert sum(r.get("rows", 0) for r in rows.values()) == 5563
        assert rows["solid-effective_plastic_strain"]["negative_stored"] == 542
        jobs.update(uid)
        rebuilt = {k: proof[k] for k in ("source", "sources", "reader_sha256", "drivers", "capture_sha256")}
        rebuilt.update({k: current[k] for k in ("audit_sha256", "completed_sha256")})
        rebuilt.update(profile=old["profile"], profile_hashes=old["profile_hashes"], observations=rows)
        assert _encoded_digest(rebuilt) == current["archive_sha256"]
    assert len(jobs) == 1070 and all(re.fullmatch("[a-f0-9]{32}", uid) for uid in jobs)
