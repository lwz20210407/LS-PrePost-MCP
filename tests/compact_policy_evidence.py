"""Bind pre-A05 compact direct calls to the exact addition of the script GUI route.

Only callers whose measured operation used execution="direct" can use this check.
It supplies no current evidence for GUI scripts, session routing or a changed operation.
"""

import ast
import hashlib
import json
import subprocess
from functools import lru_cache
from pathlib import Path

BEFORE = "3e5b6c4d37c07e1f7f62e36c2f5d103ba37e1e38"
AFTER = "9d29b9a507c8255d3b0588302bd66f56af447012"
MODULE = "src/ls_prepost_mcp/compact_server.py"
REGISTRY = "src/ls_prepost_mcp/operation_registry.py"
CATALOG = "src/ls_prepost_mcp/data/operations.json"
MEASURED = "8b1bf2051503d21e1d2c0a8511b3f20a5631a0386db83efab93f2fbe17df73ee"
UPDATED = {
    MODULE: "2c633280ca209a7e3621b80c09acb0640bc72ad33df30d82becac8330c5e640c",
    REGISTRY: "be4a481391e6d299fd38ea08c42dbd6c7043d791b940075eee6227a1e99bac8a",
    CATALOG: "db3602262952b78e1fe63141122ec97edac90bcc3daa47010fc143277c80f946",
}


def _named(tree, name):
    item, = [node for node in tree.body if getattr(node, "name", None) == name]
    return item


def _verify_direct_code(original, updated):
    old, new = ast.parse(original), ast.parse(updated)
    imports, = [n for n in new.body if isinstance(n, ast.ImportFrom) and n.module == "workflow_runtime"]
    assert [entry.name for entry in imports.names] == ["OperationRoute", "operation_route"]
    imports.names.pop(0)
    new.body.remove(_named(new, "_ScriptSessionRoute"))
    before = _named(_named(old, "CompactTools"), "_resolve")
    after = _named(_named(new, "CompactTools"), "_resolve")
    assert ast.unparse(before.body[0]) == "operation = resolve_operation(operation).name"
    assert [ast.unparse(stmt) for stmt in after.body[:2]] == [
        "record = resolve_operation(operation)", "operation = record.name",
    ]
    after.body[:2] = before.body[:1]
    gui, = [s for s in after.body if isinstance(s, ast.If) and ast.unparse(s.test) == "execution == 'gui'"]
    script = gui.body[1]
    assert isinstance(script, ast.If) and ast.unparse(script.test) == "record.session_route == 'script'"
    ordinary, = script.orelse
    assert ast.unparse(ordinary) == "route = operation_route(self.service, operation, session_id)"
    gui.body[1] = ordinary
    # All remaining statements, including the direct dispatch and argument validation, must match.
    assert ast.dump(old) == ast.dump(new)


@lru_cache(maxsize=None)
def _check_git_history(root):
    def git(*args):
        return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=root, timeout=30)

    assert git("rev-parse", AFTER + "^").decode().strip() == BEFORE
    assert set(git("diff", "--name-only", BEFORE, AFTER, "--", "src").decode().splitlines()) == set(UPDATED)
    original = git("show", BEFORE + ":" + MODULE)
    assert hashlib.sha256(original).hexdigest() == MEASURED
    current = {name: git("show", AFTER + ":" + name) for name in UPDATED}
    assert {name: hashlib.sha256(data).hexdigest() for name, data in current.items()} == UPDATED
    _verify_direct_code(original, current[MODULE])

    old = json.loads(git("show", BEFORE + ":" + CATALOG))
    new = json.loads(current[CATALOG])
    scripts = [item for item in new["operations"] if item.get("session_route") == "script"]
    script, = scripts
    assert script["name"] == "run_script" and not script.get("workflow")
    script.pop("session_route")
    assert old == new


def assert_compact_direct_extension(path: Path, expected: str) -> None:
    """Check the old compact digest, the exact GUI-only delta and all three current files."""
    path = Path(path).absolute()
    root = path.parents[2]
    assert path == root / MODULE and path.resolve(strict=True) == path
    assert expected == MEASURED
    for name, checksum in UPDATED.items():
        source = root / name
        assert source.resolve(strict=True) == source
        raw = source.read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == checksum, name
    _check_git_history(root)
