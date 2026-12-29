"""Verify explicit plastic materials and the native effective plastic strain comparisons."""

import hashlib
import json
import math
from pathlib import Path

from tests.export_notice_evidence import SERVICE_NAME, check_nonexport_service
from tests.fringe_archive_evidence import assert_current_sampling, assert_current_window_reader
from tests.history_columns_evidence import FIELD_TABLE, TABLES, check_field_reader, check_history_source
from tests.version_policy_evidence import before_binout_policy

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
FOLDER = EVIDENCE / "q02-variable-matrix"
QUANTITY = "effective_plastic_strain"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load():
    path = FOLDER / "plastic-strain-d82.json"
    assert digest(path) == "a52d9d5df286271cd1b24316c4378707209d6fd0d11bfce4fe2909d8ddda609d"
    proof = json.loads(path.read_bytes())
    assert proof["head"] == "3a93695b9f555e932be12f6c6b3823470ad19f55"
    assert proof["tree"] == "3f48cc47c9367d872ed52339994d05f6c5ecebdf"
    assert proof["snapshot"] == "fdec05de88abedde71325f2090992f614ac7f8f83a460cd6718af71996f52ab4"
    assert proof["plan"] == "126bd30c47441b58d567bd464e95a699d103ad7d245de4eaea233e0e9a8a1315"
    assert proof["audit_sha256"] == "199222ce3a2e29944203ed57b1a5117500348df8df1be75cad4b24c827e1cc69"
    assert proof["prior_plans"] == {
        "d56": "952e7fe31e0735d54c80891d04a65506a4997e3f7fd085ee6f42022616ece817",
        "d77": "ad973ace864d333d9bdc139883b88a2eb40ff0ab09629fbd0d262367e2fa0884",
    }
    return proof


def test_positive_plastic_strain_has_material_and_part_provenance():
    data = load()
    archive = EVIDENCE / "q02-part-averaging/dense-native-d76.json"
    previous = json.loads(archive.read_bytes())["source"]
    before = previous["pins"]
    measured = data["source_files"]
    assert len(before) == 46 and len(measured) == 50
    assert measured.keys() - before.keys() == {
        "src/ls_prepost_mcp/native_field_table.py", "src/ls_prepost_mcp/native_numbers.py",
        "docs/decisions/evidence/q02-shell-layer/verified-d14.json",
        "docs/decisions/evidence/q02-variable-matrix/observations.json",
    }
    changed = {k for k in before if measured[k] != before[k]}
    assert changed == {"src/ls_prepost_mcp/" + name for name in (
        "fringe_sampling.py", "fringe_window_image.py", "history_tools.py", "native_results.py",
    )}
    for name, checksum in measured.items():
        if name in {TABLES, FIELD_TABLE}:
            check_field_reader(data["head"], name, checksum)
        elif name == SERVICE_NAME:
            check_nonexport_service(ROOT / name, checksum)
        else:
            assert hashlib.sha256(before_binout_policy(ROOT / name)).hexdigest() == checksum, name
    for name in changed:
        if name.endswith("/fringe_sampling.py"):
            assert_current_sampling(ROOT / name, before[name])
        elif name.endswith("/fringe_window_image.py"):
            assert_current_window_reader(ROOT / name, before[name])
        else:
            check_history_source(ROOT / name, before[name])
    deck = data["material"]
    assert deck["keyword_sha256"] == "bf4a1d170c679d151964725e5e9433b225dc65b40bd74cb13d54b521bb0a5359"
    assert deck["nodes"] == 2126 and deck["coordinates"] == 6378 and deck["blank_coordinates_checked_zero"] == 8
    for family, pid, size, width, nonzero in (("solid", 10, 784, 8, 744), ("shell", 20, 556, 4, 535)):
        part = deck["parts"][family]
        assert part["material"] == "*MAT_PLASTIC_KINEMATIC" and part["section"] == "*SECTION_" + family.upper()
        assert part["material_id"] == part["part"] == pid
        assert part["elements"] == size and part["ordered_corners"] == width * size
        assert part["positions"] == 102 * size and part["stored_point"] == 1
        assert part["first_max"] == part["last_min"] == part["decreases"] == 0
        assert part["last_max"] > 0 and part["nonzero_last"] == nonzero


def test_both_families_have_nonzero_data_and_matching_native_images():
    data = load()
    path = FOLDER / "replay-d56.json"
    assert data["historical"] == digest(path)
    earlier = json.loads(path.read_bytes())["material_cases"]
    groups = data["runs"]
    assert groups.keys() == {"f410", "f411", "f412", "f413", "f414"}
    jobs = []
    for key, pair in groups.items():
        assert pair.keys() == earlier.keys()
        for family in ("solid", "shell"):
            name = f"{family}-{QUANTITY}"
            row, reference = pair[name], groups["f413"][name]
            origin = "9b0884447e32078a2b9ca6ec9fec9773be445b4c"
            if key == "f413":
                origin = "9d77ff8f0070e80a7162c399969cc46dbb07ad93"
            if key == "f414" and family == "solid":
                origin = data["head"]
            assert row["origin"] == origin
            part = data["material"]["parts"][family]
            assert row["arguments"] == earlier[name]["arguments"]
            assert row["profile"] == ("compact" if key in {"f411", "f413"} else "full")
            assert row["version"] == f"4.{key[2:]}.0.1" and row["gui"] == (key == "f414")
            assert row["builtin"] == (7 if family == "solid" and key == "f414" else None)
            assert row["rows"] == part["elements"] and row["nonzero"] == part["nonzero_last"]
            assert row["stored_point"] == (1 if family == "shell" else None)
            assert row["native_selector"] == ("MID" if family == "shell" else "0")
            assert row["time"] == 5.00006628036499 and row["max_abs_native"] == 0
            assert row["values_sha256"] == reference["values_sha256"]
            assert row["hashes"]["native.csv"] == reference["hashes"]["native.csv"]
            assert row["extrema"] == reference["extrema"]
            assert row["extrema"]["max"]["value"] == part["last_max"]
            title = row["titles"]
            assert title["source"] == title["observed"] == "Bolted Connection Type b"
            assert title["result_name"].lower() == "effective plastic strain"
            image = row["image"]
            assert image["quantity"] == QUANTITY and len(image["ticks"]) == 11 and image["region_pixels"] > 0
            assert image["min_id"] == row["extrema"]["min"]["id"]
            assert float(image["min"]) == row["extrema"]["min"]["value"] == part["last_min"]
            assert image["max_id"] == row["extrema"]["max"]["id"]
            assert math.isclose(float(image["max"]), part["last_max"], rel_tol=5e-5, abs_tol=0)
            if key == "f413":
                assert row["job"] == earlier[name]["job"] and row["jobs"] == earlier[name]["jobs"]
                assert row["hashes"]["fringe.png"] == earlier[name]["png_sha256"]
                assert row["table_format"] == ".9g" and row["max_abs_table"] == earlier[name]["max_abs_table"]
            else:
                assert row["table_format"] == ".17g" and row["max_abs_table"] == 0
            jobs.extend([row["job"], *row["jobs"].values()])
    assert len(jobs) == len(set(jobs)) == 50

    assert sum(v["rows"] for rows in groups.values() for v in rows.values()) == 6700


def test_mixed_model_first_refusal_and_later_window_match_the_same_raw_inputs():
    data = load()
    refused = data["refused"]
    assert data["refused_sha256"] == "d892fda59a70c04cbb4842997ae0ab04d6f682478bfbe8e315dd5081ebce4ab8"
    body = (json.dumps(refused, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    assert hashlib.sha256(body).hexdigest() == data["refused_sha256"]
    assert refused["original_head"] == "9b0884447e32078a2b9ca6ec9fec9773be445b4c"
    assert refused["original_status"] == "failed" and refused["original_error"] == "Invalid window min label"
    assert refused["native_executed"] is False
    assert refused["host"] == "32d91c2b5a22426fb8c153cd74ae530e"
    assert refused["child"] == "7383a91bdbb6402ca0e62ed065092831"
    assert refused["reject"] == [
        "min_id", "max_id", "min", "max", "time", *[f"tick[{i}]" for i in range(11)], "missing_model_header",
    ]
    new = data["runs"]["f414"]["solid-effective_plastic_strain"]
    assert {refused["host"], refused["child"]}.isdisjoint({new["job"], *new["jobs"].values()})
    assert new["hashes"]["fringe.png"] == refused["png"] == (
        "a80f5b73e32a7220ce15fc258b742d14e29b90c25a32f8727e83bc3daca75af5"
    )
    assert new["hashes"]["native.csv"] == refused["native_csv"]
    assert new["commands_sha256"] == refused["commands"] and new["script_sha256"] == refused["script"]
    assert new["image"] == refused["image"] and new["titles"] == refused["titles"]
    assert new["image"]["reference_surface_label"] == "reference shell surface"
    assert new["rows"] == refused["rows"] == 784 and refused["solids"] > 0 and refused["shells"] > 0
    assert (refused["min_id"], refused["minimum"]) == (100028, 0)
    assert (refused["max_id"], refused["maximum"]) == (100640, 0.052077796310186386)
