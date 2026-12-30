"""Check real A08 MCP discovery diagnostics and replayed legacy preparation contracts."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

from tests.export_notice_evidence import SERVICE_PATH, service_before_notice
from tests.mixed_pick_evidence import before_mixed_picks

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "docs/decisions/evidence/a08-discovery-host"
PREVIOUS = HERE.parent / "a08-legacy-routes/observations.json"
DATA = json.loads((HERE / "observations.json").read_bytes())
PROBE = json.loads((HERE / "diagnostics.json").read_bytes())
HISTORY = json.loads(PREVIOUS.read_bytes())
READER = "src/ls_prepost_mcp/automation/recipes.py"
ROUTING = HERE.parent / "a08-discovery-routing"
UPDATED = json.loads((ROUTING / "observations.json").read_bytes())
DIAGNOSTICS = json.loads((ROUTING / "diagnostics.json").read_bytes())
CONTACT = HERE.parent / "a08-discovery-contact"
CURRENT = json.loads((CONTACT / "observations.json").read_bytes())
REQUESTS = json.loads((CONTACT / "diagnostics.json").read_bytes())
COMMANDS = HERE.parent / "a08-discovery-commands"
PROGRAM = json.loads((COMMANDS / "observations.json").read_bytes())
SEARCH = json.loads((COMMANDS / "diagnostics.json").read_bytes())
SESSION = HERE.parent / "a08-discovery-session"
ROUTE = json.loads((SESSION / "observations.json").read_bytes())
DIRECT = json.loads((SESSION / "diagnostics.json").read_bytes())
VALIDATION = HERE.parent / "a08-discovery-validation"
LEGACY = json.loads((VALIDATION / "observations.json").read_bytes())
VALIDATED = json.loads((VALIDATION / "diagnostics.json").read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def lf(path):
    if path == SERVICE_PATH:
        return service_before_notice(path)
    return before_mixed_picks(path)


def test_both_runs_bind_the_candidate_reader_and_the_prior_host_observations():
    assert sha(lf(HERE / "observations.json")) == "4ad4b5cc858f322f81a5ccff6096d9b44f4e1cfec54d840dbb097ce346238923"
    assert sha(lf(HERE / "diagnostics.json")) == "9dbf0bdf9c05a6614618bdb3a055e34f3f2e28873ca4b98254131b8d3eaaab1f"
    assert sha(lf(PREVIOUS)) == PROBE["prior_lf"]
    assert DATA["head"] == PROBE["head"] == "50c24e30fc6573bd18aa3d175a760423a996d87a"
    assert DATA["snapshot"] == "f20a34e6f0bc482e945579fff77dfabaa06231a32bc1b708b1596a7f8ccc87be"
    assert DATA["snapshot_files"] == 1207 and DATA["private_files"] == 186
    assert DATA["tool_calls"] == 87 and PROBE["raw_requests"] == 16
    assert not PROBE["native_executed"] and DATA["native_executions"] == 0
    assert DATA["unknown_parameter_rejections"] == 18 and DATA["changed_asset_rejections"] == 6
    assert DATA["archives_lf"] == HISTORY["archives_lf"]
    assert DATA["source_lf"].keys() == HISTORY["source_lf"].keys()
    assert [p for p, v in DATA["source_lf"].items() if HISTORY["source_lf"][p] != v] == [READER]
    assert sha(lf(ROUTING / "observations.json")) == "7e1fae59544f98f9965cac53e4ec66d0bb3c2fd9c9db7fc14e1ca961dfa6b20f"
    assert sha(lf(ROUTING / "diagnostics.json")) == "2caf18575b0f5e9f28999f623d2928aa062cc14e76a88466c9b27fa483b8824f"
    assert DIAGNOSTICS["prior_lf"] == sha(lf(HERE / "observations.json"))
    assert DIAGNOSTICS["prior_diagnostics_lf"] == sha(lf(HERE / "diagnostics.json"))
    assert UPDATED["head"] == DIAGNOSTICS["head"] == "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd"
    assert UPDATED["snapshot"] == "c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e"
    assert UPDATED["snapshot_files"] == 1282 and UPDATED["tree"] == "44c2ceabddab922de1da85e5093cf109f612443e"
    for key in ("private_files", "archives_lf", "native_executions", "tool_calls",
                "unknown_parameter_rejections", "changed_asset_rejections"):
        assert UPDATED[key] == DATA[key]
    assert UPDATED["inventory_sha256"] != DATA["inventory_sha256"]
    assert DIAGNOSTICS["raw_requests"] == 16 and DIAGNOSTICS["native_executed"] is False
    assert DIAGNOSTICS["diagnostics"]["profiles"] == PROBE["diagnostics"]["profiles"]
    assert UPDATED["source_lf"].keys() == DATA["source_lf"].keys()
    assert {p for p, v in UPDATED["source_lf"].items() if DATA["source_lf"][p] != v} == {
        READER, "src/ls_prepost_mcp/server.py"
    }
    assert sha(lf(CONTACT / "observations.json")) == "bfa39e37b69579bb9fee1bc72c9dbece67eab8e3299703c25142ac339b1e79a4"
    assert sha(lf(CONTACT / "diagnostics.json")) == "3a027e157b0c27b4d60b759562ed257041b3069c61b025f8ba79a956eddec636"
    assert REQUESTS["prior_lf"] == sha(lf(ROUTING / "observations.json"))
    assert REQUESTS["prior_diagnostics_lf"] == sha(lf(ROUTING / "diagnostics.json"))
    assert CURRENT["head"] == REQUESTS["head"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
    assert CURRENT["snapshot"] == "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7"
    assert CURRENT["snapshot_files"] == 1295 and CURRENT["tree"] == "84fa9528b71db30271b98daa337c49fe61ac10dc"
    for key in ("private_files", "archives_lf", "native_executions", "tool_calls",
                "unknown_parameter_rejections", "changed_asset_rejections"):
        assert CURRENT[key] == UPDATED[key]
    assert CURRENT["inventory_sha256"] not in {DATA["inventory_sha256"], UPDATED["inventory_sha256"]}
    assert REQUESTS["raw_requests"] == 16 and REQUESTS["native_executed"] is False
    assert REQUESTS["diagnostics"]["profiles"] == DIAGNOSTICS["diagnostics"]["profiles"]
    assert CURRENT["source_lf"].keys() == UPDATED["source_lf"].keys()
    assert {p for p, v in CURRENT["source_lf"].items() if UPDATED["source_lf"][p] != v} == {
        READER, "src/ls_prepost_mcp/server.py"
    }
    assert sha(lf(COMMANDS / "observations.json")) == "ff98c2a7b22c4b99d6d090e6e6f22d80680c013021f7f5f8b74fc2c2dc80adfc"
    assert sha(lf(COMMANDS / "diagnostics.json")) == "a36da63606f81a0a4032edfa6fe2c372260e10a11a880ee16732efb751424626"
    assert SEARCH["prior_lf"] == sha(lf(CONTACT / "observations.json"))
    assert SEARCH["prior_diagnostics_lf"] == sha(lf(CONTACT / "diagnostics.json"))
    assert PROGRAM["head"] == SEARCH["head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert PROGRAM["snapshot"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    assert PROGRAM["snapshot_files"] == 1333 and PROGRAM["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    for key in ("private_files", "archives_lf", "native_executions", "tool_calls",
                "unknown_parameter_rejections", "changed_asset_rejections"):
        assert PROGRAM[key] == CURRENT[key]
    assert PROGRAM["inventory_sha256"] not in {x["inventory_sha256"] for x in (DATA, UPDATED, CURRENT)}
    assert SEARCH["raw_requests"] == 16 and SEARCH["native_executed"] is False
    assert SEARCH["diagnostics"] == REQUESTS["diagnostics"]
    assert PROGRAM["source_lf"].keys() == CURRENT["source_lf"].keys()
    assert {p for p, v in PROGRAM["source_lf"].items() if CURRENT["source_lf"][p] != v} == {
        "src/ls_prepost_mcp/service.py", "src/ls_prepost_mcp/script_tools.py", "src/ls_prepost_mcp/native/commands.py",
    }
    assert sha(lf(SESSION / "observations.json")) == "19effe42891825556174c56a60b5993c5dc41404cbe35a22dc651702baa37c67"
    assert sha(lf(SESSION / "diagnostics.json")) == "79d77d3212eb32e235130a37ee1f87ad1f1ef55e06f321b5660a2a89f9c20909"
    assert DIRECT["prior_lf"] == sha(lf(COMMANDS / "observations.json"))
    assert DIRECT["prior_diagnostics_lf"] == sha(lf(COMMANDS / "diagnostics.json"))
    assert ROUTE["head"] == DIRECT["head"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert ROUTE["snapshot"] == "bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496"
    assert ROUTE["snapshot_files"] == 1349 and ROUTE["tree"] == "a65b482710788d1c2250d84d62d5384235b52ff0"
    for key in ("private_files", "archives_lf", "native_executions", "tool_calls",
                "unknown_parameter_rejections", "changed_asset_rejections"):
        assert ROUTE[key] == PROGRAM[key]
    assert ROUTE["inventory_sha256"] not in {x["inventory_sha256"] for x in (DATA, UPDATED, CURRENT, PROGRAM)}
    assert DIRECT["raw_requests"] == 16 and DIRECT["native_executed"] is False
    assert DIRECT["diagnostics"] == SEARCH["diagnostics"]
    assert ROUTE["source_lf"].keys() == PROGRAM["source_lf"].keys() | {"src/ls_prepost_mcp/data/operations.json"}
    assert {p for p, v in PROGRAM["source_lf"].items() if ROUTE["source_lf"][p] != v} == {
        "src/ls_prepost_mcp/operation_registry.py", "src/ls_prepost_mcp/compact_server.py",
    }
    assert sha(lf(VALIDATION / "observations.json")) == "af238ed891d7ce7dbfcb82bcfc26d2d0358fd7313d0106c6217027f3b6ec7641"
    assert sha(lf(VALIDATION / "diagnostics.json")) == "2cb4472792f05a259691c9e53eedcb6412f08f336721b32b1bb189eb16b75770"
    assert VALIDATED["prior_lf"] == sha(lf(SESSION / "observations.json"))
    assert VALIDATED["prior_diagnostics_lf"] == sha(lf(SESSION / "diagnostics.json"))
    assert LEGACY["head"] == VALIDATED["head"] == "a6dde2a55e0040b92b77af25596cbc47468134ff"
    assert LEGACY["snapshot"] == "29726996091591bd0f262cab244e1126d9ae3facea7c022f40c761a635c75734"
    assert LEGACY["snapshot_files"] == 1381 and LEGACY["tree"] == "be2ab9229f102e3fc7f9c220a7ad6f9c835c8a5b"
    for key in ("private_files", "archives_lf", "native_executions", "tool_calls",
                "unknown_parameter_rejections", "changed_asset_rejections"):
        assert LEGACY[key] == ROUTE[key]
    assert LEGACY["inventory_sha256"] not in {r["inventory_sha256"] for r in (DATA, UPDATED, CURRENT, PROGRAM, ROUTE)}
    assert VALIDATED["raw_requests"] == 16 and VALIDATED["native_executed"] is False
    assert VALIDATED["diagnostics"]["profiles"] == DIRECT["diagnostics"]["profiles"]
    assert LEGACY["source_lf"].keys() == ROUTE["source_lf"].keys()
    assert {p for p, v in LEGACY["source_lf"].items() if ROUTE["source_lf"][p] != v} == {READER}
    assert all(sha(lf(ROOT / p)) == v for p, v in LEGACY["source_lf"].items())


@pytest.mark.parametrize("folder,observed,diagnostics", [(HERE, DATA, PROBE), (ROUTING, UPDATED, DIAGNOSTICS),
                                                          (CONTACT, CURRENT, REQUESTS),
                                                          (COMMANDS, PROGRAM, SEARCH), (SESSION, ROUTE, DIRECT),
                                                          (VALIDATION, LEGACY, VALIDATED)],
                         ids=["isolation", "contact-routing", "contact-discovery", "native-commands", "session-route", "validation"])
def test_both_real_git_sources_match_the_captured_files(folder, observed, diagnostics):
    if folder in (CONTACT, COMMANDS, SESSION):
        assert diagnostics["diagnostics"]["source"] == "3764b99aaee6be0cfc1df3076f1d676cc283fa0a763c3d21752349d3d12afe7d"
    if folder == VALIDATION:
        assert sha(lf(ROOT / READER).replace(b"\n", b"\r\n")) == diagnostics["diagnostics"]["source"]
    for path in folder.glob("*.json"):
        assert not re.search(rb"(?i)pythonwoking|appdata|[a-z]:[\\/]|DO_NOT_ECHO", path.read_bytes())
    if subprocess.check_output(["git", "rev-parse", "--is-shallow-repository"], cwd=ROOT).strip() == b"true":
        pytest.skip("Recorded Git tree requires complete history")
    assert subprocess.check_output(["git", "rev-parse", observed["head"] + "^{tree}"], cwd=ROOT).decode().strip() == observed["tree"]
    files = observed["source_lf"]
    content = subprocess.check_output(
        ["git", "cat-file", "--batch"], cwd=ROOT,
        input="".join(f"{observed['head']}:{path}\n" for path in files).encode(),
    )
    for path, value in files.items():
        header, content = content.split(b"\n", 1)
        _, kind, size = header.split()
        assert kind == b"blob" and content[int(size):int(size) + 1] == b"\n"
        assert sha(content[:int(size)].replace(b"\r\n", b"\n")) == value, path
        if path == READER:
            reader = content[:int(size)].replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
            assert sha(reader) == diagnostics["diagnostics"]["source"]
        content = content[int(size) + 1:]
    assert not content


@pytest.mark.parametrize(
    "record,prior_record,proof", [(DATA, HISTORY, PROBE), (UPDATED, DATA, DIAGNOSTICS),
                                    (CURRENT, UPDATED, REQUESTS), (PROGRAM, CURRENT, SEARCH), (ROUTE, PROGRAM, DIRECT),
                                    (LEGACY, ROUTE, VALIDATED)],
    ids=["isolation", "contact-routing", "contact-discovery", "native-commands", "session-route", "validation"],
)
def test_36_new_jobs_reproduce_the_prior_programs_and_review_tokens(record, prior_record, proof):
    seen, previous = set(), set()
    changes = 0
    for profile in ("full", "compact"):
        current = record["profiles"][profile]
        prior = prior_record["profiles"][profile]
        assert current["inputs"] == prior["inputs"]
        assert len(current["preparations"]) == len(prior["preparations"]) == 18
        for job, old in zip(current["preparations"], prior["preparations"]):
            assert job == dict(old, prepared=job["prepared"], job_sha256=job["job_sha256"],
                               contract_sha256=job["contract_sha256"])
            assert re.fullmatch(r"[0-9a-f]{32}", job["prepared"])
            assert re.fullmatch(r"[0-9a-f]{64}", job["job_sha256"]) and job["job_sha256"] != old["job_sha256"]
            assert (job["contract_sha256"] != old["contract_sha256"]) is (job["fixture"] == "scale")
            changes += int(job["contract_sha256"] != old["contract_sha256"])
            previous.add(old["prepared"])
            seen.add(job["prepared"])
    assert seen.isdisjoint(previous) and len(seen) == len(previous) == 36
    assert changes == proof["only_dependency_source_directory_changed"] == 12
    assert 36 - changes == proof["raw_contracts_equal"] == 24


@pytest.mark.parametrize("record,proof", [(UPDATED, DIAGNOSTICS), (CURRENT, REQUESTS), (PROGRAM, SEARCH), (ROUTE, DIRECT),
                                         (LEGACY, VALIDATED)],
                         ids=["contact-routing", "contact-discovery", "native-commands", "session-route", "validation"])
def test_seven_archives_keep_distinct_preparations_and_dependency_paths(record, proof):
    ids = [job["prepared"] for item in (HISTORY, DATA, UPDATED, CURRENT, PROGRAM, ROUTE, LEGACY) for profile in ("full", "compact")
           for job in item["profiles"][profile]["preparations"]]
    assert len(ids) == len(set(ids)) == 252
    rows = proof["comparisons"]
    assert len(rows) == 36 and sum(row["equal"] for row in rows) == 24
    for i, row in enumerate(rows):
        profile = ("full", "compact")[i // 18]
        assert row["profile"] == profile and row["index"] == i % 18
        job = record["profiles"][profile]["preparations"][i % 18]
        assert row["equal"] is (job["fixture"] != "scale")
        assert re.fullmatch(r"[a-f0-9]{64}", row["normalized_contract"])
        if row["equal"]:
            assert row["normalized_contract"] == job["contract_sha256"]
        if record is LEGACY:
            assert row["equal"] is (job["contract_sha256"] == ROUTE["profiles"][profile]["preparations"][i % 18]["contract_sha256"])


@pytest.mark.parametrize("profile,tool", (("full", "find_recipe"), ("compact", "lspp_run_operation")))
@pytest.mark.parametrize("record,proof", [(DATA, PROBE), (UPDATED, DIAGNOSTICS),
                                         (CURRENT, REQUESTS), (PROGRAM, SEARCH), (ROUTE, DIRECT),
                                         (LEGACY, VALIDATED)],
                         ids=["isolation", "contact-routing", "contact-discovery", "native-commands", "session-route", "validation"])
def test_stdio_clients_distinguish_empty_incomplete_and_invalid_target(profile, tool, record, proof):
    current = proof["diagnostics"]["profiles"][profile]
    assert len(current) == 8
    prefix = f"Error executing tool {tool}: "
    bad_yaml = "jobs/failed/recipe.yaml (ParserError)"
    bad_json = "jobs/" + "f" * 32 + "/macro.json (JSONDecodeError)"
    legacy = record["profiles"][profile]["inputs"]["width"]["candidate"]
    assert current["bundle"][:2] == ["box_mesh", "T2"]
    assert current["legacy"][:2] == [legacy, "candidate"]
    for query, label in [("nonesuchlookupterm", "bundle"), ("legacy_" + "0" * 20, "legacy")]:
        empty = current["clean_" + query]
        assert not empty["isError"] and empty["content"] == []
        assert empty["structuredContent"] == ({"result": []} if profile == "full" else None)
        response = current["broken_" + query]
        assert response["isError"] and response["structuredContent"] is None
        text, = response["content"]
        warning = current[label][2]
        assert text["text"] == prefix + "Recipe search is incomplete. " + warning
        assert bad_yaml in warning and (bad_json in warning) is (label == "bundle")
    target = prefix + "Cannot read requested recipe candidate "
    assert current["json"] == target + bad_json
    assert current["migrated"] == target + "jobs/converted/recipe.yaml (ParserError)"
