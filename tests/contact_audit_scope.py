"""Keep historical native captures pinned when their two entry modules also gain other branches."""
import ast
import hashlib
import json
import subprocess
from pathlib import Path

from tests.p06_p09_replay import assert_after_host

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
OBSERVATIONS = EV / "p06-p09-entry-scope/observations.json"
RECIPES = "src/ls_prepost_mcp/automation/recipes.py"
TARGETS = "src/ls_prepost_mcp/model_target_tools.py"
BEFORE = {
    RECIPES: "4334cbd6e362236ce4b8becb476a8e67b356e2885ccd8de8f09514e9f5a46b5c",
    TARGETS: "24aa211709d72193fbab51c931f82884b6a5a2f3160ddd0446d392a38a2759c4",
}
AFTER = {
    RECIPES: "b1cf21ff605dd421e25a89f9c815cce6bd9f15c94cc5015309e0a1b71f495bbf",
    TARGETS: "1a17d81b1e51dcd6818cda0bca7ccc26f98e9583ba4e9c7eeee19aa102fe689d",
}
COMMITS = {"P06": "697188c77e727eee002844d48a96843b3463853b", "P09": "b946e7b515ffe656b47f4b25f36d8f148b241640"}
CURRENT = "565bf203fb9d52a31c2a74469a995b75749d2b52"


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def lf(blob):
    return blob.replace(b"\r\n", b"\n")


def raw(revision, path):
    return lf(subprocess.check_output(["git", "show", f"{revision}:{path}"], cwd=ROOT, timeout=30))


def observations():
    data = lf(OBSERVATIONS.read_bytes())
    assert sha(data) == "66b7440103170f85a4985f0ada2c300ca7c5664cac1f40317a581ec2bc736040"
    result = json.loads(data)
    assert result["entry_boundary"] == "Service.run_script" and result["native_executed"] is False
    assert result["current"] == dict(head=CURRENT, count=1226, dirty=False,
                                     snapshot="1c7846ba41f1a3025375a80cb9d035d254c9bf37e3156708bb9abc7cdcbbeaf4")
    for task, commit in COMMITS.items():
        previous = result["previous"][task]
        assert previous["context"]["head"] == commit and previous["context"]["dirty"] is False
        rows = [row for row in result["rows"] if row["task"] == task]
        assert len(rows) == 20
        assert sha(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()) == previous["rows_sha256"]
    return result


def mesh_replay():
    proof = lf(OBSERVATIONS.with_name("mesh-replay.json").read_bytes())
    assert sha(proof) == "f2e2165e4ae59db985fd1f0716599609e0f75f98200a9d24eea3f7570a949af9"
    result = json.loads(proof)
    assert result["prior_comparison_sha256_lf"] == sha(lf(OBSERVATIONS.read_bytes()))
    assert result["previous"] == observations()["current"]
    assert result["current"]["head"] == "e2d2d955d80acf9cccbd96d9871aa30ef209c9cc"
    return result


def contact_replay():
    blob = lf(OBSERVATIONS.with_name("contact-replay.json").read_bytes())
    assert sha(blob) == "21bae781d9b773f4bb47c54ff37e07c38c979a5f142fb1621ce077923d9849ea"
    proof = json.loads(blob)
    assert proof["previous_sha256_lf"] == "f2e2165e4ae59db985fd1f0716599609e0f75f98200a9d24eea3f7570a949af9"
    assert proof["previous"] == mesh_replay()["current"]
    assert proof["current"] == dict(head="648be4db083f78f8b7304190093100e4593787ae", dirty=False, count=1286,
                                    snapshot="4cd698456e62e7d08a9dc6a5798407cd0c23349a9f89732956d5642c51e00e47")
    assert proof["tree"] == "5539dd7f3ac035c7c8cfbe19e358713a4439050a"
    assert proof["archived_report"] == "c024eed65d6361a3abc98c62bf6822c752dc0bbc87d5414ebafbdd29db81d64a"
    assert sha(lf(OBSERVATIONS.with_name("contact-logs.json").read_bytes())) == proof["archived_report"]
    return proof


def check_source(path, measured):
    """Bind each recorded module to its own historical and current source."""
    proof = contact_replay()
    if path not in proof["changed"]:
        assert_after_host(path, measured)
        return
    update = proof["changed"][path]
    assert measured == update["measured"] == sha(raw(COMMITS["P06"], path)), path
    assert update["before"] == sha(raw(proof["previous"]["head"], path)), path
    assert update["after"] == sha(raw(proof["current"]["head"], path)), path
    assert_after_host(path, update["after"])
    if path in BEFORE:
        assert measured == BEFORE[path] and update["before"] == AFTER[path], path
        observations()
    elif path in {"src/ls_prepost_mcp/domain/model/operations.py", "src/ls_prepost_mcp/domain/model/quality.py"}:
        digests = mesh_replay()["changed"][path]
        assert measured == digests["before"] == sha(raw(CURRENT, path))
        assert update["before"] == digests["after"]
    else:
        assert measured == update["before"], path


def _method(cls, name):
    found, = [node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == name]
    return found


def _strip_discovery(module, new):
    cls, = [n for n in module.body if isinstance(n, ast.ClassDef) and n.name == "RecipeTools"]
    cls.body.remove(_method(cls, "find_recipe"))
    helpers = {"_requested_yaml", "_candidate_issue"}
    if new:
        warnings, = [node for node in module.body if isinstance(node, ast.Import)
                     and len(node.names) == 1 and node.names[0].name == "warnings"]
        module.body.remove(warnings)
        for helper in helpers:
            module.body.remove(_method(module, helper))
    excluded = {"warnings", "find_recipe"} | helpers
    assert not any((isinstance(n, ast.Name) and n.id in excluded) or
                   (isinstance(n, ast.Attribute) and n.attr in excluded) for n in ast.walk(module))


def _strip_new_branches(module, new):
    cls, = [n for n in module.body if isinstance(n, ast.ClassDef) and n.name == "ModelTargetTools"]
    cls.body.remove(_method(cls, "query_entities"))
    check = _method(cls, "check_model")
    mesh = _method(cls, "mesh_ops")
    for function in (check, mesh):
        assert ast.get_docstring(function)
        function.body.pop(0)
    if new:
        added = check.args.args.pop()
        assert added.arg == "native_include_snapshot" and added.annotation.id == "StrictBool"
        assert check.args.defaults.pop().value is False
        guard = check.body.pop(2)
        assert isinstance(guard, ast.If) and not guard.orelse
        assert ast.unparse(guard.test) == "native_include_snapshot is not False"
        correction = mesh.body.pop(1)
        assert isinstance(correction, ast.If) and not correction.orelse
        expected = ("isinstance(operations, list) and any(isinstance(op, dict) and "
                    "op.get('op') == 'correct_contact' for op in operations)")
        assert ast.dump(correction.test) == ast.dump(ast.parse(expected, mode="eval").body)
    assert not any(isinstance(n, ast.Attribute) and n.attr == "query_entities" for n in ast.walk(module))


def check_projection():
    for path, strip in ((TARGETS, _strip_new_branches), (RECIPES, _strip_discovery)):
        originals = [raw(commit, path) for commit in COMMITS.values()]
        assert originals[0] == originals[1] and sha(originals[0]) == BEFORE[path]
        active = raw(CURRENT, path)
        check_source(path, BEFORE[path])
        assert sha(active) == AFTER[path] == contact_replay()["changed"][path]["before"]
        original, now = map(ast.parse, (originals[0], active))
        strip(original, False)
        strip(now, True)
        assert ast.dump(original) == ast.dump(now)
