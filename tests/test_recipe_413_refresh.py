"""Audit the seven clean 4.13 A08 captures against all thirty original case IDs."""

import ast
import hashlib
import io
import json
import re
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path

import pytest

from ls_prepost_mcp import knowledge_index
from ls_prepost_mcp.automation import contact_check, recipes
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.program_bundle import identity
from ls_prepost_mcp.service import Service
from tests.export_notice_evidence import SERVICE_NAME, check_nonexport_service
from tests.history_columns_evidence import TABLES, check_history_source
from tests.version_policy_evidence import assert_version_extension, before_binout_policy

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "docs/decisions/evidence/a08-413-refresh"
PREVIOUS = HERE.parent / "a08-413"
HEAD = "c7e5663c553718f81328e42108cf388ac7cf07bf"
SNAPSHOT = "82ac3fe02007a027ca8170915a4d91764c22061d2d87b148f4a9a1cc0cb42067"
DATA = json.loads((HERE / "observations.json").read_bytes())
HISTORY = json.loads((PREVIOUS / "observations.json").read_bytes())
CASES = DATA["recipes"]
CANDIDATE_FOLDER = HERE.parent / "a08-413-candidate-isolation"
CANDIDATE = json.loads((CANDIDATE_FOLDER / "observations.json").read_bytes())
ROUTING_FOLDER = HERE.parent / "a08-413-contact-routing"
ROUTING = json.loads((ROUTING_FOLDER / "observations.json").read_bytes())
DISCOVERY_FOLDER = HERE.parent / "a08-413-contact-discovery"
LATEST = json.loads((DISCOVERY_FOLDER / "observations.json").read_bytes())
COMMAND_FOLDER = HERE.parent / "a08-413-commands"
COMMAND = json.loads((COMMAND_FOLDER / "observations.json").read_bytes())
SCRIPT_FOLDER = HERE.parent / "a08-413-script-route"
SCRIPT_ROUTE = json.loads((SCRIPT_FOLDER / "observations.json").read_bytes())
VALIDATION_FOLDER = HERE.parent / "a08-413-validation"
VALIDATION = json.loads((VALIDATION_FOLDER / "observations.json").read_bytes())
CAPTURES = pytest.mark.parametrize(
    "capture,folder", [(DATA, HERE), (CANDIDATE, CANDIDATE_FOLDER), (ROUTING, ROUTING_FOLDER),
                        (LATEST, DISCOVERY_FOLDER), (COMMAND, COMMAND_FOLDER), (SCRIPT_ROUTE, SCRIPT_FOLDER),
                        (VALIDATION, VALIDATION_FOLDER)],
    ids=["first-clean-capture", "candidate-isolation", "contact-routing", "contact-discovery", "command-binding",
         "script-route", "validation"],
)
SHA = r"[a-f0-9]{64}"


def digest(raw):
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


def test_fresh_batches_keep_the_failed_collection_and_source_identities():
    raw = (HERE / "observations.json").read_bytes()
    assert digest(raw) == "55cf38605c424b192db5c20488d301c4b412055ce5c1a42209714de437ff2b55"
    assert not re.search(rb"(?i)[a-z]:[\\/]|\\\\|pythonwoking|appdata", raw)
    assert DATA["schema_version"] == 2 and DATA["task"] == "A08" and DATA["version"] == "4.13.0.1"
    assert DATA["review_source"] == HEAD and DATA["review_tree"] == "6b55cee8228233ee0e76b9e879975bb0a9be640d"
    assert DATA["archive_lf"] == digest((PREVIOUS / "observations.json").read_bytes())
    assert DATA["archive_lf"] == "fe2ac748467f6e1a86ba8cf5944a796eff472b7c67130763f82ece48dd868cc5"
    assert DATA["executable_sha256"] == "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"
    assert DATA["config_sha256"] == "db709004b962a894eb265aa9a4385968a3ec727685747e95c9ae90f52021be7d"
    assert DATA["desktops"] == 2 and DATA["input_source_unchanged"] and DATA["excluded"] == []
    assert DATA["runner"] == "86e8f65d458f00ef620155bec3959c24e9219579ced8091b4c46039eda46d12b"
    assert DATA["raw_files"] == 3360
    for key in ("auditor", "inventory_sha256"):
        assert re.fullmatch(SHA, DATA[key])
    failed = DATA["failed_preflight"]
    assert failed["returncodes"] == [4, 4] and failed["executions"] == 0
    assert failed["snapshot"] == SNAPSHOT and failed["runner"] != DATA["runner"]
    assert failed["actual_git_head"] is failed["working_tree_dirty"] is failed["git_diff_sha256"] is None
    assert failed["counts"] == {"k": 25, "m": 5}
    assert Counter(c["group"] for c in CASES.values()) == failed["counts"]
    assert len(CASES) == len(set(c["case"] for c in CASES.values())) == 30
    assert CASES.keys() == HISTORY["recipes"].keys() and set(DATA["sources"]) == {"k", "m"}
    for group, proof in DATA["sources"].items():
        assert proof["exit_status"] == 0 and proof["tests"] == failed["counts"][group]
        assert proof["actual_git_head"] == HEAD and proof["working_tree_dirty"] is False
        assert proof["source_snapshot_sha256"] == SNAPSHOT and proof["source_files"] == 1180
        assert proof["git_diff_sha256"] == digest(b"")
        assert re.fullmatch(SHA, proof["context_sha256"]) and re.fullmatch(SHA, proof["report_sha256"])
        assert proof["report_sha256"] != failed["report_sha256"][group]


def test_candidate_isolation_keeps_the_original_inputs_and_failed_preflight():
    raw = (CANDIDATE_FOLDER / "observations.json").read_bytes()
    assert digest(raw) == "7f295d04597227df020570a7fd33fbc4a16b5a257233c5bb429a9c24967c9c1e"
    assert not re.search(rb"(?i)[a-z]:[\\/]|\\\\|pythonwoking|appdata", raw)
    assert CANDIDATE["schema_version"] == 3 and CANDIDATE["review_source"] == "50c24e30fc6573bd18aa3d175a760423a996d87a"
    assert CANDIDATE["review_tree"] == "6c46502eefb0d1af28ec1aa2c2477b514df33862"
    assert CANDIDATE["previous_archive_lf"] == digest((HERE / "observations.json").read_bytes())
    assert CANDIDATE["previous_failed_preflight"] == DATA["failed_preflight"]
    assert CANDIDATE["runner"] == "8ac6bce8cd52e194b3513f315b07e3e31f2c62739f6e34ddeb67727cd0f169bd"
    assert CANDIDATE["auditor"] == "8299f7c6c02d1ebc9e44b92686b9aa81e157e5be233669b1ab82e741a8ca2a3a"
    assert CANDIDATE["raw_files"] == 3360 and re.fullmatch(SHA, CANDIDATE["inventory_sha256"])
    assert CANDIDATE["inventory_sha256"] != DATA["inventory_sha256"]
    for key in ("task", "version", "archive_lf", "contact_families", "config_sha256",
                "executable_sha256", "desktops", "input_source_unchanged", "excluded"):
        assert CANDIDATE[key] == DATA[key]
    assert CANDIDATE["active_lf"].keys() == DATA["active_lf"].keys()
    changed = {p: v for p, v in CANDIDATE["active_lf"].items() if v != DATA["active_lf"][p]}
    assert changed == {"src/ls_prepost_mcp/automation/recipes.py": "b1cf21ff605dd421e25a89f9c815cce6bd9f15c94cc5015309e0a1b71f495bbf"}
    assert CANDIDATE["recipes"].keys() == CASES.keys()
    for name, new in CANDIDATE["recipes"].items():
        for key in ("case", "definition_lf", "template_lf", "driver_lf", "csv_rows", "counts", "input_sha256"):
            assert new[key] == CASES[name][key]
    counts = Counter(row["group"] for row in CANDIDATE["recipes"].values())
    assert counts == {"k": 25, "m": 5} and set(CANDIDATE["sources"]) == set(counts)
    for group, proof in CANDIDATE["sources"].items():
        assert proof["actual_git_head"] == CANDIDATE["review_source"]
        assert proof["working_tree_dirty"] is False and proof["git_diff_sha256"] == digest(b"")
        assert proof["source_snapshot_sha256"] == "f20a34e6f0bc482e945579fff77dfabaa06231a32bc1b708b1596a7f8ccc87be"
        assert proof["source_files"] == 1207 and proof["tests"] == counts[group] and proof["exit_status"] == 0
        for key in ("context_sha256", "report_sha256"):
            assert re.fullmatch(SHA, proof[key]) and proof[key] != DATA["sources"][group][key]


def test_contact_routing_keeps_the_original_inputs_and_failed_preflight():
    raw = (ROUTING_FOLDER / "observations.json").read_bytes()
    assert digest(raw) == "312f1db5fa28bc4e4fe189245051eab20e63b1966b3ca4730c3865f761e26e70"
    assert not re.search(rb"(?i)[a-z]:[\\/]|\\\\|pythonwoking|appdata", raw)
    assert ROUTING["schema_version"] == 4 and ROUTING["review_source"] == "9d77ff8f0070e80a7162c399969cc46dbb07ad93"
    assert ROUTING["review_tree"] == "b039eef489d9815e59a6841618defa14799c9f98"
    assert ROUTING["previous_archive_lf"] == digest((CANDIDATE_FOLDER / "observations.json").read_bytes())
    assert ROUTING["previous_failed_preflight"] == DATA["failed_preflight"]
    assert ROUTING["runner"] == "0fc495e1c2bdc9049be03f6d24e7eef33777f20a2fb746cad7bc201d8d96587c"
    assert ROUTING["auditor"] == "9067ffee21e72c46cdfbaf7ade1298f8a70027e4c23e7aa1f9e1008bf5cf7149"
    assert ROUTING["raw_files"] == 3360 and re.fullmatch(SHA, ROUTING["inventory_sha256"])
    assert ROUTING["inventory_sha256"] not in {DATA["inventory_sha256"], CANDIDATE["inventory_sha256"]}
    for key in ("task", "version", "archive_lf", "contact_families", "config_sha256",
                "executable_sha256", "desktops", "input_source_unchanged", "excluded"):
        assert ROUTING[key] == DATA[key]
    assert ROUTING["active_lf"].keys() == CANDIDATE["active_lf"].keys()
    changed = {p: v for p, v in ROUTING["active_lf"].items() if v != CANDIDATE["active_lf"][p]}
    assert changed == {
        "src/ls_prepost_mcp/automation/recipes.py": "6d696eb0db161d1bf6a0f999cedb427945045929d2ae1439f2ac21f7adae1759",
        "src/ls_prepost_mcp/native/versions.py": "016078254d3910a788c51636f68e323019acffe8ea3140f4dbba358e18ff9284",
        "src/ls_prepost_mcp/server.py": "ad0e482e0e2e9224e55301e3dee10556be854abcba668d3ec058e228bd1c5a44",
    }
    assert ROUTING["recipes"].keys() == CASES.keys()
    assert ROUTING["rejected_check"] == {
        "log_sha256": "5cf4b060aa9950dd4a2df74c6b5a75e39de2673b9fbe1ec4617b84446bfa3e6a",
        "runner": "36cc30d41dc82a1f0e459eb28a5fae3b228639fa14af6134768bde9af1839433", "jobs": 0,
    }
    for name, new in ROUTING["recipes"].items():
        for key in ("case", "definition_lf", "template_lf", "driver_lf", "csv_rows", "counts", "input_sha256"):
            assert new[key] == CASES[name][key]
    counts = Counter(row["group"] for row in ROUTING["recipes"].values())
    assert counts == {"k": 25, "m": 5} and set(ROUTING["sources"]) == set(counts)
    for group, proof in ROUTING["sources"].items():
        assert proof["actual_git_head"] == ROUTING["review_source"]
        assert proof["working_tree_dirty"] is False and proof["git_diff_sha256"] == digest(b"")
        assert proof["source_snapshot_sha256"] == "f1c33484e536f3b282cd8ce597a5df192b0c26d804e8509b6f742794a20d9509"
        assert proof["source_files"] == 1276 and proof["tests"] == counts[group] and proof["exit_status"] == 0
        for key in ("context_sha256", "report_sha256"):
            assert re.fullmatch(SHA, proof[key]) and proof[key] not in {DATA["sources"][group][key], CANDIDATE["sources"][group][key]}


def test_contact_discovery_replays_both_input_families_without_reusing_old_jobs():
    raw = (DISCOVERY_FOLDER / "observations.json").read_bytes()
    assert digest(raw) == "7329c123965623d8ac4a73be7f49dfc73bc4001ba3155c083fb394ddceb958e6"
    assert not re.search(rb"(?i)[a-z]:[\\/]|\\\\|pythonwoking|appdata", raw)
    assert LATEST["schema_version"] == 5 and LATEST["review_source"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
    assert LATEST["review_tree"] == "84fa9528b71db30271b98daa337c49fe61ac10dc"
    assert LATEST["previous_archive_lf"] == digest((ROUTING_FOLDER / "observations.json").read_bytes())
    assert LATEST["previous_failed_preflight"] == DATA["failed_preflight"]
    assert LATEST["previous_rejected_check"] == ROUTING["rejected_check"]
    assert LATEST["runner"] == "577cf13447ddbe42b0f922baaa982c8b5874b962cb4d956faaa19b43e28246b6"
    assert LATEST["auditor"] == "40c2b5c97e256c7c3e4ddcef074472be263cd8e6b858bc2cc7e4b77ccaf61ede"
    assert LATEST["raw_files"] == 3360 and re.fullmatch(SHA, LATEST["inventory_sha256"])
    prior = (DATA, CANDIDATE, ROUTING)
    assert LATEST["inventory_sha256"] not in {item["inventory_sha256"] for item in prior}
    for key in ("task", "version", "archive_lf", "contact_families", "config_sha256",
                "executable_sha256", "desktops", "input_source_unchanged", "excluded"):
        assert LATEST[key] == ROUTING[key]
    assert LATEST["active_lf"].keys() == ROUTING["active_lf"].keys()
    assert {p: v for p, v in LATEST["active_lf"].items() if v != ROUTING["active_lf"][p]} == {
        "src/ls_prepost_mcp/automation/recipes.py": "12cf42f82ce429b3af93316b603b00b95686cedc3d1f074bf360b58919ad5bd2",
        "src/ls_prepost_mcp/server.py": "71b954884d081c281fb98918f8a2adc58fc9a03683847bfda621fbf0012cd640",
    }
    assert LATEST["recipes"].keys() == CASES.keys()
    for name, new in LATEST["recipes"].items():
        for key in ("case", "definition_lf", "template_lf", "driver_lf", "csv_rows", "counts", "input_sha256"):
            assert new[key] == ROUTING["recipes"][name][key]
    counts = Counter(row["group"] for row in LATEST["recipes"].values())
    assert counts == {"k": 25, "m": 5} and set(LATEST["sources"]) == set(counts)
    for group, proof in LATEST["sources"].items():
        assert proof["actual_git_head"] == LATEST["review_source"]
        assert proof["working_tree_dirty"] is False and proof["git_diff_sha256"] == digest(b"")
        assert proof["source_snapshot_sha256"] == "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7"
        assert proof["source_files"] == 1295 and proof["tests"] == counts[group] and proof["exit_status"] == 0
        for key in ("context_sha256", "report_sha256"):
            assert re.fullmatch(SHA, proof[key]) and proof[key] not in {item["sources"][group][key] for item in prior}


def test_command_binding_replays_both_input_families_without_reusing_old_jobs():
    raw = (COMMAND_FOLDER / "observations.json").read_bytes()
    assert digest(raw) == "86233f3d4af979a6dec79e92952af70b693642f70a8e3424d25d07a2af4aa81b"
    assert not re.search(rb"(?i)[a-z]:[\\/]|\\\\|pythonwoking|appdata", raw)
    assert COMMAND["schema_version"] == 6 and COMMAND["review_source"] == "e5aca87b5f30f8562d28b7f3325c7941bed38cda"
    assert COMMAND["review_tree"] == "a89ba69daeb74acc5eab8ec9a35a235961bb8985"
    assert COMMAND["previous_archive_lf"] == digest((DISCOVERY_FOLDER / "observations.json").read_bytes())
    assert COMMAND["previous_failed_preflight"] == DATA["failed_preflight"]
    assert COMMAND["previous_rejected_check"] == ROUTING["rejected_check"]
    assert COMMAND["runner"] == "c9cd581529c74cbd60aec4b0a0435f507a4192fc2647609e825ecb7f38b3a20e"
    assert COMMAND["auditor"] == "f1b87855b4f70c78cd375ce1ff2282587d6fe652a192cc0d517fd9e572b63147"
    assert COMMAND["raw_files"] == 3360 and re.fullmatch(SHA, COMMAND["inventory_sha256"])
    prior = (DATA, CANDIDATE, ROUTING, LATEST)
    assert COMMAND["inventory_sha256"] not in {item["inventory_sha256"] for item in prior}
    for key in ("task", "version", "archive_lf", "contact_families", "config_sha256",
                "executable_sha256", "desktops", "input_source_unchanged", "excluded"):
        assert COMMAND[key] == ROUTING[key]
    assert COMMAND["active_lf"].keys() == LATEST["active_lf"].keys()
    assert {p: v for p, v in COMMAND["active_lf"].items() if v != LATEST["active_lf"][p]} == {
        "src/ls_prepost_mcp/knowledge_index.py": "428568c9826928c118a968f30d932a4dd140ec883d473427870cdf49d380d9e2",
        "src/ls_prepost_mcp/native/commands.py": "75e680294fd880c6898fd3aba8ec8d8351d9fc74625430e311ac2b8c733d1fcf",
        "src/ls_prepost_mcp/script_tools.py": "120f46f9a127a2752ca51b83dea7d016f6940131a3d3eb7ec2e07eac775d0984",
        "src/ls_prepost_mcp/service.py": "f87a8d8ab09ba47b98afa8c16df8945a98672d251c54b60faa74fe91c62352ab",
    }
    assert COMMAND["recipes"].keys() == CASES.keys()
    for name, new in COMMAND["recipes"].items():
        for key in ("case", "definition_lf", "template_lf", "driver_lf", "csv_rows", "counts", "input_sha256"):
            assert new[key] == LATEST["recipes"][name][key]
    counts = Counter(row["group"] for row in COMMAND["recipes"].values())
    assert counts == {"k": 25, "m": 5} and set(COMMAND["sources"]) == set(counts)
    for group, proof in COMMAND["sources"].items():
        assert proof["actual_git_head"] == COMMAND["review_source"]
        assert proof["working_tree_dirty"] is False and proof["git_diff_sha256"] == digest(b"")
        assert proof["source_snapshot_sha256"] == "0fa8c9ce5807e8bc80268cfb03feeb1fa90c4ab595feb389c667077fee8f440d"
        assert proof["source_files"] == 1326 and proof["tests"] == counts[group] and proof["exit_status"] == 0
        for key in ("context_sha256", "report_sha256"):
            assert re.fullmatch(SHA, proof[key]) and proof[key] not in {item["sources"][group][key] for item in prior}


def test_script_route_refresh_replays_each_previous_recipe_on_the_same_inputs():
    raw = (SCRIPT_FOLDER / "observations.json").read_bytes()
    assert digest(raw) == "62ed3364db9325a841020be920155921769fa9e66f38d5633425cf4e8df2f886"
    assert not re.search(rb"(?i)[a-z]:[\\/]|\\\\|pythonwoking|appdata", raw)
    record = SCRIPT_ROUTE
    assert record["schema_version"] == 7 and record["review_source"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert record["review_tree"] == "a65b482710788d1c2250d84d62d5384235b52ff0"
    assert record["runner"] == "9a546fedcf305de89584ef584c6911a6a6ff4a1f1615f8444324571c979b466d"
    assert record["auditor"] == "3522a0a99f557b467e2e996d6af13adc42a1dc9b59db6a54c91b7afab5b55b8a"
    assert record["previous_archive_lf"] == digest((COMMAND_FOLDER / "observations.json").read_bytes())
    prior = (DATA, CANDIDATE, ROUTING, LATEST, COMMAND)
    assert record["raw_files"] == 3360 and re.fullmatch(SHA, record["inventory_sha256"])
    assert record["inventory_sha256"] not in {x["inventory_sha256"] for x in prior}
    for key in ("task", "version", "archive_lf", "contact_families", "config_sha256", "previous_failed_preflight",
                "previous_rejected_check", "executable_sha256", "desktops", "input_source_unchanged", "excluded"):
        assert record[key] == COMMAND[key]
    assert record["active_lf"].keys() == COMMAND["active_lf"].keys()
    assert {p: v for p, v in record["active_lf"].items() if v != COMMAND["active_lf"][p]} == {
        "src/ls_prepost_mcp/compact_server.py": "2c633280ca209a7e3621b80c09acb0640bc72ad33df30d82becac8330c5e640c",
        "src/ls_prepost_mcp/operation_registry.py": "be4a481391e6d299fd38ea08c42dbd6c7043d791b940075eee6227a1e99bac8a",
        "src/ls_prepost_mcp/data/operations.json": "db3602262952b78e1fe63141122ec97edac90bcc3daa47010fc143277c80f946",
    }
    assert record["recipes"].keys() == CASES.keys()
    for name, fresh in record["recipes"].items():
        for key in ("case", "definition_lf", "template_lf", "driver_lf", "csv_rows", "counts", "input_sha256"):
            assert fresh[key] == COMMAND["recipes"][name][key]
    counts = Counter(row["group"] for row in record["recipes"].values())
    assert counts == {"k": 25, "m": 5} and set(record["sources"]) == set(counts)
    for group, proof in record["sources"].items():
        assert proof["actual_git_head"] == record["review_source"]
        assert proof["working_tree_dirty"] is False and proof["git_diff_sha256"] == digest(b"")
        assert proof["source_snapshot_sha256"] == "bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496"
        assert proof["source_files"] == 1349 and proof["tests"] == counts[group] and proof["exit_status"] == 0
        for key in ("context_sha256", "report_sha256"):
            assert re.fullmatch(SHA, proof[key]) and proof[key] not in {x["sources"][group][key] for x in prior}


def test_recipe_validation_refresh_replays_each_previous_recipe_on_the_same_inputs():
    raw = (VALIDATION_FOLDER / "observations.json").read_bytes()
    assert digest(raw) == "529d8e6dd23d1b89ee3ca13f6d8b1deeced627ff64d1a539bb4deba8e81e03df"
    assert not re.search(rb"(?i)[a-z]:[\\/]|\\\\|pythonwoking|appdata", raw)
    record = VALIDATION
    assert record["schema_version"] == 8 and record["review_source"] == "a6dde2a55e0040b92b77af25596cbc47468134ff"
    assert record["review_tree"] == "be2ab9229f102e3fc7f9c220a7ad6f9c835c8a5b"
    assert record["runner"] == "c93644e1098bd037049aa5558282901a61e1e40b1b91016b22729bb21bf34c73"
    assert record["auditor"] == "227d746ecce0186089e85a866f072b73c60a6222b7350fde6b3a27c97012b7de"
    assert record["previous_archive_lf"] == digest((SCRIPT_FOLDER / "observations.json").read_bytes())
    prior = (DATA, CANDIDATE, ROUTING, LATEST, COMMAND, SCRIPT_ROUTE)
    assert record["raw_files"] == 3360 and re.fullmatch(SHA, record["inventory_sha256"])
    assert record["inventory_sha256"] not in {x["inventory_sha256"] for x in prior}
    for key in ("task", "version", "archive_lf", "contact_families", "config_sha256", "previous_failed_preflight",
                "previous_rejected_check", "executable_sha256", "desktops", "input_source_unchanged", "excluded"):
        assert record[key] == SCRIPT_ROUTE[key]
    assert record["active_lf"].keys() == SCRIPT_ROUTE["active_lf"].keys()
    assert {p: v for p, v in record["active_lf"].items() if v != SCRIPT_ROUTE["active_lf"][p]} == {
        "src/ls_prepost_mcp/automation/recipes.py": "36614cecc5be83e1d190cf8bfc196ebfe51f120c74769915a442fbb05fa53383",
        "src/ls_prepost_mcp/knowledge_index.py": "678f2d9365ad4960f7c91ec0b4c81e74fdf9e739d5462eb7e8acedd750e86a44",
    }
    assert record["recipes"].keys() == CASES.keys()
    for name, fresh in record["recipes"].items():
        for key in ("case", "definition_lf", "template_lf", "driver_lf", "csv_rows", "counts", "input_sha256"):
            assert fresh[key] == SCRIPT_ROUTE["recipes"][name][key]
    counts = Counter(row["group"] for row in record["recipes"].values())
    assert counts == {"k": 25, "m": 5} and set(record["sources"]) == set(counts)
    for group, proof in record["sources"].items():
        assert proof["actual_git_head"] == record["review_source"]
        assert proof["working_tree_dirty"] is False and proof["git_diff_sha256"] == digest(b"")
        assert proof["source_snapshot_sha256"] == "29726996091591bd0f262cab244e1126d9ae3facea7c022f40c761a635c75734"
        assert proof["source_files"] == 1381 and proof["tests"] == counts[group] and proof["exit_status"] == 0
        for key in ("context_sha256", "report_sha256"):
            assert re.fullmatch(SHA, proof[key]) and proof[key] not in {x["sources"][group][key] for x in prior}


def _check_search_only_delta(raw, original):
    # The D74 API ranking insertion is inside search_index. Pin the entire current
    # file and restore the exact D69r bytes, including terms used by find_recipe.
    assert digest(raw) == "678f2d9365ad4960f7c91ec0b4c81e74fdf9e739d5462eb7e8acedd750e86a44"
    lines = raw.replace(b"\r\n", b"\n").splitlines(keepends=True)
    fn, = [n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef) and n.name == "search_index"]
    assert fn.lineno < 703 <= 709 < fn.end_lineno
    assert digest(b"".join(lines[702:709])) == "275099267c1039a8acaa1e4c8fb5e5772bfe49cdaf8317e98ef85eadf59dc280"
    assert digest(b"".join(lines[:702] + lines[709:])) == original


def test_search_ranking_is_unused_by_all_recorded_a08_programs(monkeypatch, tmp_path):
    """Exercise discovery and validation only. Include unsuccessful historical dispatches."""
    def no_search(*args, **kwargs):
        pytest.fail("Recipe discovery or rendering invoked document ranking")

    class Captured(Exception):
        pass

    def intercept(language, code, **options):
        raise Captured(language, code, options)

    monkeypatch.setattr(knowledge_index, "search_index", no_search)
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "run_script", intercept)
    found = {row["id"]: row for row in service.find_recipe(task_id="A08", limit=50)}
    assert found.keys() == SCRIPT_ROUTE["recipes"].keys()
    channels = Counter()
    for name, case in SCRIPT_ROUTE["recipes"].items():
        spec = found[name]
        model = case.get("input_file", "input_data") if spec["requires_model"] else None
        for run in case["runs"]:
            with pytest.raises(Captured) as saved:
                service.run_recipe(name, run["parameters"], model, file_type=spec["input_kind"], launch_mode=run["mode"])
            language, code, options = saved.value.args
            assert language == spec["channel"] and options["launch_mode"] == run["mode"]
            assert options["context"] == "batch" and options["model"] == model
            assert not options["dependencies"]
            channels[language] += 1
            # Reproduce the original Windows checkout and the three distinct writers.
            # SCL uses LF, cfile preserves template CRLF, Python text mode translates LF again.
            body = code.encode().replace(b"\r\n", b"\n")
            if language in ("cfile", "python"):
                body = body.replace(b"\n", b"\r\n")
            contract = dict(language=language, outputs=options["outputs"], expected_counts=options["expected_counts"])
            if language == "python":
                body = body.replace(b"\n", b"\r\n")
                contract["python_parameters"] = options["parameters"]
            assert hashlib.sha256(body).hexdigest() == run["source"]
            assert identity(body, contract) == run["program"]
    assert channels == {"scl": 97, "cfile": 3, "python": 1}


@CAPTURES
def test_replay_sources_cover_dispatch_engines_inputs_and_assertions(capture, folder):
    bindings = capture["active_lf"]
    assert len(bindings) == 98
    assert Counter(row["input_file"] for row in capture["recipes"].values() if "input_file" in row) == {
        "examples/native/geometry/points.k": 4, "examples/native/part_sets/panels.k": 5,
        "examples/native/quality/shells.k": 4, "examples/native/macro_pick/plate.k": 2,
    }
    review = json.loads((folder.parent / "a08-413-source-review/sources.json").read_bytes())
    assert set(review["reviewed_files"]) <= bindings.keys()
    required = {"src/ls_prepost_mcp/" + name for name in (
        "engine/batch.py", "engine/desktop.py", "engine/windows_job.py", "engine/processes.py",
        "engine/environment.py", "automation/recipes.py", "program_bundle.py", "programs.py",
        "script_tools.py", "runner.py", "service.py", "native/versions.py", "compact_server.py",
    )}
    assert required | {"tools/native_regression.py", "tests/conftest.py"} <= bindings.keys()
    assert sorted(contact_check.FAMILIES) == capture["contact_families"]
    assert not set(CASES).intersection(contact_check.FAMILIES)
    policy = "src/ls_prepost_mcp/native/versions.py"
    assert_version_extension(ROOT / policy, CANDIDATE["active_lf"][policy])
    ranking = "src/ls_prepost_mcp/knowledge_index.py"
    assert ranking in SCRIPT_ROUTE["active_lf"]
    _check_search_only_delta((ROOT / ranking).read_bytes(), SCRIPT_ROUTE["active_lf"][ranking])
    for path, expected in VALIDATION["active_lf"].items():
        if path == SERVICE_NAME:
            check_nonexport_service(ROOT / path, expected)
            continue
        if path == TABLES:
            # A08 imports stage(). D81 changed native_fields() and its CSV reader.
            # Reconstruct the historical module and check both versions byte for byte.
            check_history_source(path, expected)
            continue
        assert digest(before_binout_policy(ROOT / path)) == expected, path

    def git(*args, data=None):
        return subprocess.check_output(["git", *args], cwd=ROOT, input=data, timeout=40)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Original Git objects require complete history")
    ranked = git("show", "5e3412a86e86a682b83b30334c798104d2e32ad5:" + ranking)
    assert digest(ranked) == digest((ROOT / ranking).read_bytes())
    head = capture["review_source"]
    assert git("rev-parse", head + "^{tree}").decode().strip() == capture["review_tree"]
    request = "".join(f"{head}:{name}\n" for name in bindings).encode()
    stream = io.BytesIO(git("cat-file", "--batch", data=request))
    for name, expected in bindings.items():
        _, kind, size = stream.readline().split()
        assert kind == b"blob" and digest(stream.read(int(size))) == expected, name
        assert stream.read(1) == b"\n"
    assert not stream.read()


@CAPTURES
def test_all_jobs_are_new_serial_and_counted_once(capture, folder):
    assert len(capture["recipes"]) == 30 and (folder / "report.md").is_file()
    jobs = [job for case in capture["recipes"].values() for job in case["runs"]]
    assert Counter((job["mode"], job["status"]) for job in jobs) == {
        ("c", "succeeded"): 30, ("c", "failed"): 25, ("runc", "succeeded"): 23, ("runc", "failed"): 23,
    }
    opened = [case["reopen"] for case in capture["recipes"].values() if "reopen" in case]
    assert len(opened) == 2
    history = HISTORY["recipes"].values()
    previous = {job["job"] for case in history for job in case["runs"]}
    previous.update(case["reopen"]["job"] for case in history if "reopen" in case)
    previous.update(job["job"] for job in HISTORY["excluded"])
    ids = {job["job"] for job in jobs + opened}
    assert len(previous) == 125 and ids.isdisjoint(previous)
    for past in (DATA, CANDIDATE, ROUTING, LATEST, COMMAND, SCRIPT_ROUTE, VALIDATION):
        if past is capture:
            continue
        earlier = {j["job"] for row in past["recipes"].values() for j in row["runs"]}
        earlier.update(row["reopen"]["job"] for row in past["recipes"].values() if "reopen" in row)
        assert len(earlier) == 103 and ids.isdisjoint(earlier)
    assert len(ids) == 103 and all(re.fullmatch(r"[a-f0-9]{32}", key) for key in ids)
    periods = []
    for job in jobs + opened:
        assert job["returncode"] == 0
        assert all(re.fullmatch(SHA, job[key]) for key in ("engine_sha256", "job_sha256", "commands_sha256"))
        start, end = (datetime.fromisoformat(job[key]) for key in ("started_at", "finished_at"))
        assert start.tzinfo and end.tzinfo and start < end
        periods.append((start, end))
    periods.sort()
    assert all(earlier[1] <= later[0] for earlier, later in zip(periods, periods[1:]))
    assert sum(len(c["csv_rows"]) for c in capture["recipes"].values()) == 27
    assert sum(sum(c["csv_rows"].values()) for c in capture["recipes"].values()) == 90


@CAPTURES
@pytest.mark.parametrize("name", sorted(CASES))
def test_clean_replay_uses_the_same_assertions_parameters_and_domain_outputs(capture, folder, name):
    case = capture["recipes"][name]
    old = HISTORY["recipes"][name]
    definition = recipes.ROOT / name / "recipe.yaml"
    spec, *_ = recipes.load_recipe(definition)
    assert spec.id == name and spec.task_id == "A08" and capture["version"] in spec.versions_verified
    assert case["case"] == old["case"] == spec.l2_case and spec.l2_case.endswith(f"[{name}]")
    for key in ("counts", "csv_rows"):
        assert case[key] == old[key]
    if "input_file" in case:
        model = (ROOT / case["input_file"]).read_bytes().replace(b"\r\n", b"\n")
        assert digest(model) == old["input_sha256"] == case["input_lf_sha256"]
        replay = model.replace(b"\n", b"\r\n")
        assert hashlib.sha256(replay).hexdigest() == case["input_sha256"] != old["input_sha256"]
    else:
        assert case["input_sha256"] == old["input_sha256"]
    for kind, path in (("definition", definition), ("driver", ROOT / spec.l2_case.split("::")[0]),
                       ("template", definition.parent / spec.template)):
        raw = path.read_bytes().replace(b"\r\n", b"\n")
        expected = capture["active_lf"][path.relative_to(ROOT).as_posix()]
        assert case[kind + "_lf"] == old[kind + "_lf"] == digest(raw) == expected
        assert case[kind + "_original"] in (expected, hashlib.sha256(raw.replace(b"\n", b"\r\n")).hexdigest())

    def key(job):
        return job["mode"], job["status"], json.dumps(job["parameters"], sort_keys=True)

    before = {key(job): job for job in old["runs"]}
    assert len(before) == len(case["runs"]) and set(before) == {key(job) for job in case["runs"]}
    for job in case["runs"]:
        prior = before[key(job)]
        for field in ("source", "program", "recipe_sha256", "script_sha256"):
            assert re.fullmatch(SHA, job[field])
        if job["status"] == "succeeded":
            assert set(job["artifacts"]) == {o.name for o in spec.outputs}
            if name not in {"box_mesh", "translate_nodes", "snapshot"}:
                assert job["artifacts"] == prior["artifacts"]
            else:
                assert all(re.fullmatch(SHA, item) for item in job["artifacts"].values())
        else:
            assert job["reason"] == prior["reason"] and "artifacts" not in job
    if name in {"box_mesh", "translate_nodes"}:
        assert case["reopen"]["counts"] == case["counts"]
        assert list(case["runs"][0]["artifacts"].values()) == [case["reopen"]["input_sha256"]]

    lines = (folder / "report.md").read_text(encoding="utf8").splitlines()
    line, = [s for s in lines if s.startswith("| `" + name + "` |")]
    assert case["runs"][0]["job"][:8] in line and case["case"].split("::")[0] in line
    assert all(output.name in line for output in spec.outputs)
