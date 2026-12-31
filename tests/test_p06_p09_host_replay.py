"""Prove equality of observed CFile inputs, without promoting a boundary stop to native success."""
import ast
import json
import re
import subprocess

import pytest

from tests.assembly_source_evidence import check_assembly_source
from tests.p06_p09_replay import (
    EVIDENCE,
    HEAD,
    HERE,
    PREVIOUS,
    ROOT,
    SNAPSHOT,
    TREE,
    assert_after_host,
    card_edits,
    check_after_d62,
    check_after_d68,
    check_after_d69,
    check_after_d69r,
    check_after_d72,
    digest,
    property_fields,
    reference_validation,
    replay,
    save_output,
    set_edits,
)
from tests.quality_source_evidence import check_after_d75


def _encoded(obj, *, sort_keys=False):
    return digest((json.dumps(obj, sort_keys=sort_keys, indent=2) + "\n").encode())


def _canonical(obj):
    return digest(json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())


def _git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, timeout=45)


def test_measured_sources_and_only_discovery_changes_in_recipe_tools():
    proof = replay()
    assert _git("rev-parse", HEAD + "^{tree}").decode().strip() == TREE
    paths = _git("diff", "--name-only", PREVIOUS, HEAD, "--", "src").decode().splitlines()
    assert len(paths) == 12 and set(paths) == proof["changed"].keys()
    for revision, key in ((PREVIOUS, "before"), (HEAD, "after")):
        requests = "".join(f"{revision}:{p}\n" for p in paths).encode()
        stream = subprocess.check_output(["git", "cat-file", "--batch"], input=requests, cwd=ROOT, timeout=45)
        for path in paths:
            header, stream = stream.split(b"\n", 1)
            _, kind, size = header.split()
            end = int(size)
            assert kind == b"blob" and digest(stream[:end]) == proof["changed"][path][key], path
            assert stream[end:end+1] == b"\n"
            stream = stream[end+1:]
        assert not stream
    for path, cls_name in (
        ("src/ls_prepost_mcp/model_target_tools.py", "ModelTargetTools"),
        ("src/ls_prepost_mcp/automation/recipes.py", "RecipeTools"),
    ):
        bodies = []
        for head in (PREVIOUS, HEAD):
            tree = ast.parse(_git("show", head + ":" + path))
            cls, = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls_name]
            methods = {f.name: f for f in cls.body if isinstance(f, ast.FunctionDef)}
            if cls_name == "RecipeTools":
                cls.body.remove(methods["find_recipe"])
                assert "run_recipe" in methods
            else:
                for name in ("check_model", "create_entities", "mesh_ops"):
                    assert ast.get_docstring(methods[name])
                    methods[name].body.pop(0)
            bodies.append(ast.dump(tree))
        assert bodies[0] == bodies[1]
    for name in ("automation/recipes", "automation/native_contact_audit", "domain/model/operations",
                 "domain/model/geometry", "domain/model/joint_checks", "model_target_tools", "server"):
        path = f"src/ls_prepost_mcp/{name}.py"
        assert_after_host(path, proof["changed"][path]["before"])


def test_all_archived_contact_jobs_are_reread_with_unchanged_results():
    latest = replay()["logs"]
    historical = json.loads((HERE / "contact-logs.json").read_bytes())
    assert historical["head"] == PREVIOUS and not historical["native_executed"]
    current = dict(historical, head=HEAD, tree=TREE, snapshot=SNAPSHOT, source_count=1295,
                   helper=latest["helper"])
    assert current["prepared"] == current["executed_historically"] == current["reparsed"] == 225
    assert current["models"] == 150 and len(current["versions"]) == 5
    assert _encoded(current) == latest["digest"]


def test_service_and_mcp_observe_the_same_raw_model_script_and_options():
    item = replay()
    prior = json.loads((HERE / "contact-replay.json").read_bytes())
    tasks = prior["rows"]
    service = item["calls"]
    assert service["rows"] == _canonical(tasks) and service["discovery"] == prior["discovery"]
    assert service["count"] == len(tasks) == 50
    assert service["checks"] == sum(len(r["host"]) for r in tasks) == 70
    assert [sum(row["task"] == task for row in tasks) for task in ("P06", "P09")] == [30, 20]
    response = dict(context=dict(head=HEAD, snapshot=SNAPSHOT, count=1295, dirty=False),
                    discovery=service["discovery"], rows=tasks, driver=service["driver"],
                    native_executed=False, intercepted=50)
    assert _encoded(response) == service["file"]

    current = item["p09"]
    flat = EVIDENCE / "p09-coverage-audit/quality-replay.json"
    nested = EVIDENCE / "p09-nested-check/replay-d55.json"
    assert current["old_flat"] == digest(flat.read_bytes())
    assert current["old_nested"] == digest(nested.read_bytes())
    flat = json.loads(flat.read_bytes())
    nested = json.loads(nested.read_bytes())["host_review"]
    assert len(current["modules"]) == 28
    assert flat["latest_modules"] == nested["checks"][-1]["modules"]
    assert current["modules"].keys() == flat["latest_modules"].keys()
    for path, token in flat["latest_modules"].items():
        assert_after_host(path, token)
        check_after_d62(path, current["modules"][path])
    for group, count, rows in (("flat", 20, flat["rows"]), ("nested", 4, nested["rows"])):
        assert len(rows) == count and _canonical(rows) == current[group + "_rows"]
        receipt = dict(source=dict(head=HEAD, name="cont27-captureD62", count=1295, snapshot=SNAPSHOT, tree=TREE),
                       modules=current["modules"], rows=rows, native_executed=False, driver=current["driver"])
        assert _encoded(receipt, sort_keys=True) == current[group + "_file"]

    stdio = item["stdio"]
    assert stdio["measured"] == HEAD and stdio["snapshot"] == SNAPSHOT
    assert stdio["native_executed"] is False and stdio["intercepted"] == "run_script"
    assert stdio["marker"] == "EXPLICIT_D62_OFFLINE_BOUNDARY"
    for profile in ("full", "compact"):
        samples = stdio["samples"][profile]
        receipts = stdio["receipts"][profile]
        assert len(samples) == len(receipts) == 52
        for pair in receipts:
            assert pair.keys() == {"request", "reply"} and all(re.fullmatch("[0-9a-f]{64}", x) for x in pair.values())
        expected = tasks + [dict(**record, entry="check_model", group="nested", case=record["name"])
                            for record in nested["rows"] if record["name"].startswith(profile + "-")]
        for observed, ref in zip(samples, expected, strict=True):
            assert observed["case"] == ref["group"] + "/" + ref["case"]
            assert observed["requested_tool"] == ("lspp_run_operation" if profile == "compact" else ref["entry"])
            for field in ("model", "script", "options"):
                assert observed[field] == ref[field]


@pytest.mark.parametrize("load,expected", [(card_edits, 43), (set_edits, 13), (reference_validation, 3), (property_fields, 9),
                                           (save_output, 6)])
def test_every_measured_source_from_the_card_edit_replay(load, expected):
    data = load()
    assert _git("rev-parse", data["head"] + "^{tree}").decode().strip() == data["tree"]
    paths = _git("diff", "--name-only", data["previous"], data["head"], "--", "src").decode().splitlines()
    assert len(paths) == expected and set(paths) == data["changed"].keys()
    for revision, key in ((data["previous"], "before"), (data["head"], "after")):
        request = "".join(f"{revision}:{path}\n" for path in paths).encode()
        stream = subprocess.check_output(["git", "cat-file", "--batch"], input=request, cwd=ROOT, timeout=45)
        for path in paths:
            header, stream = stream.split(b"\n", 1)
            _, kind, size = header.split()
            end = int(size)
            assert kind == b"blob" and digest(stream[:end]) == data["changed"][path][key]
            assert stream[end:end+1] == b"\n"
            stream = stream[end+1:]
        assert not stream


@pytest.mark.parametrize("before,load,tag", [
    (replay, card_edits, "D68"), (card_edits, set_edits, "D69"), (set_edits, reference_validation, "D69r"),
    (reference_validation, property_fields, "D72"), (property_fields, save_output, "D75"),
])
def test_card_edit_routes_and_contact_readback(before, load, tag):
    old = before()
    item = load()
    for key in ("previous_logs", "previous_routes", "old_five"):
        assert item[key] == old[key]
    historical = json.loads((HERE / "contact-logs.json").read_bytes())
    current = dict(historical, head=item["head"], tree=item["tree"], snapshot=item["snapshot"],
                   source_count=item["count"], helper=item["logs"]["helper"], driver=item["logs"]["driver"])
    assert current["prepared"] == current["executed_historically"] == current["reparsed"] == 225
    assert _encoded(current) == item["logs"]["digest"]
    calls = item["calls"]
    assert all(calls[k] == old["calls"][k] for k in ("rows", "discovery", "count", "checks"))
    context = dict(head=item["head"], snapshot=item["snapshot"], count=item["count"], dirty=False)
    rows = json.loads((HERE / "contact-replay.json").read_bytes())["rows"]
    receipt = dict(context=context, discovery=calls["discovery"], rows=rows, driver=calls["driver"],
                   native_executed=False, intercepted=50)
    assert _encoded(receipt) == calls["file"]
    p09 = item["p09"]
    assert len(p09["modules"]) == 28
    for path, value in p09["modules"].items():
        if tag == "D68":
            check_after_d68(path, value)
        elif tag == "D69":
            check_after_d69(path, value)
        elif tag == "D69r":
            check_after_d69r(path, value)
        elif tag == "D72":
            check_after_d72(path, value)
        else:
            assert tag == "D75"
            check_after_d75(path, value)
            prior = old["p09"]["modules"][path]
            if path in item["changed"]:
                assert item["changed"][path] == {"before": prior, "after": value}
            else:
                assert prior == value
    for group, name in [("flat", "p09-coverage-audit/quality-replay.json"),
                        ("nested", "p09-nested-check/replay-d55.json")]:
        records = json.loads((EVIDENCE / name).read_bytes())
        if group == "nested":
            records = records["host_review"]
        assert _canonical(records["rows"]) == p09[group + "_rows"] == old["p09"][group + "_rows"]
        info = dict(source=dict(head=item["head"], tree=item["tree"], count=item["count"], name="cont27-capture" + tag,
                                snapshot=item["snapshot"]), modules=p09["modules"], driver=p09["driver"],
                    rows=records["rows"], native_executed=False)
        assert _encoded(info, sort_keys=True) == p09[group + "_file"]
    stdio = item["stdio"]
    assert stdio["marker"] == f"EXPLICIT_{tag.upper()}_OFFLINE_BOUNDARY"
    assert stdio["measured"] == item["head"] and stdio["snapshot"] == item["snapshot"]
    assert stdio["intercepted"] == "run_script" and stdio["native_executed"] is False
    assert stdio["samples"] == old["stdio"]["samples"]
    for profile in ("full", "compact"):
        assert len(stdio["receipts"][profile]) == len(stdio["samples"][profile]) == 52
        for rec in stdio["receipts"][profile]:
            assert all(re.fullmatch("[0-9a-f]{64}", rec[k]) for k in ("request", "reply"))


def test_save_output_retains_contact_card_content_for_both_profiles():
    entry = save_output()
    blob = (HERE / "contact-creation-d75.json").read_bytes()
    assert digest(blob) == entry["five"]
    proof = json.loads(blob)
    source = proof["source"]
    for key in ("head", "tree", "snapshot", "count"):
        assert source[key] == entry[key]
    assert source["dirty"] is False
    for path, token in source["files"].items():
        check_assembly_source(path, token)
    previous = (EVIDENCE / "p06-contact-creation/transaction-replay.json").read_bytes()
    assert digest(previous) == entry["old_five"]
    old = json.loads(previous)
    assert {key for key in proof if proof[key] != old[key]} == {"source", "runs", "completion_sha256"}
    assert proof["runs"].keys() == old["runs"].keys() == {"full", "compact"}
    for profile, group in proof["runs"].items():
        before = old["runs"][profile]["calls"]
        calls = group["calls"]
        assert len(calls) == 85 and calls.keys() == before.keys()
        for key, row in calls.items():
            assert row.get("saved_sha256") == before[key].get("saved_sha256")
        assert sum(row["response_sha256"] == before[k]["response_sha256"] for k, row in calls.items()) == 34


def test_log_peaks_preserve_native_display_precision_for_all_five_versions():
    from collections import Counter

    latest = card_edits()
    raw = (HERE / "peaks-d68.json").read_bytes()
    assert digest(raw) == latest["logs"]["peaks"] == set_edits()["logs"]["peaks"]
    assert digest(raw) == reference_validation()["logs"]["peaks"] == property_fields()["logs"]["peaks"]
    assert digest(raw) == save_output()["logs"]["peaks"]
    record = json.loads(raw)
    historical = json.loads((HERE / "contact-logs.json").read_bytes())
    expected = {}
    for group in ("defaults", "options", "entry"):
        capture = EVIDENCE / "p06-identified-contact-replay" / (group + ".json")
        assert digest(capture.read_bytes()) == historical["sources"][group]
        for case in json.loads(capture.read_bytes())["runs"]:
            for label in ("gap", "overlap"):
                for step in case[label]["steps"]:
                    value = step["peak_display"]
                    assert (value is None) == (step["count"] == 0)
                    if value is not None:
                        assert float(value) == step["max_depth"] > 0
                    assert step["job_id"] not in expected
                    expected[step["job_id"]] = value
    assert record["peaks"] == expected
    assert Counter(expected.values()) == {None: 75, "0.399997": 130, "0.4": 20}
    rows = historical["routes"]
    assert {job for route in rows for job in route["jobs"]} == expected.keys()
    assert {route["jobs"][-1] for route in rows} == record["summaries"].keys()
    assert len(record["summaries"]) == 150
    for route in rows:
        updated = record["summaries"][route["jobs"][-1]]
        assert re.fullmatch("[a-f0-9]{64}", updated) and updated != route["summary"]
