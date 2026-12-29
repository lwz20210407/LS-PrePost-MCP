"""Prove equality of observed CFile inputs, without promoting a boundary stop to native success."""
import ast
import json
import re
import subprocess

from tests.p06_p09_replay import (
    EVIDENCE,
    HEAD,
    HERE,
    PREVIOUS,
    ROOT,
    SNAPSHOT,
    TREE,
    assert_after_host,
    digest,
    replay,
)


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
        assert digest((ROOT / path).read_bytes()) == current["modules"][path]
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
