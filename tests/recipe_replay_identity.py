"""Bind P06 and P09 run_recipe receipts to their own source trees."""
import ast
import hashlib
import subprocess
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]


def sha(data):
    return hashlib.sha256(data).hexdigest()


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


def check_discovery_delta(path, recorded, reference):
    """Prove that only discovery changed and keep the original replay bytes pinned."""
    if path != "src/ls_prepost_mcp/automation/recipes.py":
        assert sha((PROJECT / path).read_bytes().replace(b"\r\n", b"\n")) == recorded
        return
    revision = reference
    raw = subprocess.check_output(["git", "show", f"{revision}:{path}"], cwd=PROJECT, timeout=30)
    old = raw.replace(b"\r\n", b"\n")
    active = (PROJECT / path).read_bytes().replace(b"\r\n", b"\n")
    assert sha(old) == recorded == "4334cbd6e362236ce4b8becb476a8e67b356e2885ccd8de8f09514e9f5a46b5c"
    assert sha(active) == "b1cf21ff605dd421e25a89f9c815cce6bd9f15c94cc5015309e0a1b71f495bbf"
    before, after = map(ast.parse, (old, active))
    _strip_discovery(before, False)
    _strip_discovery(after, True)
    assert ast.dump(before) == ast.dump(after)
