"""Prove the canonical and compact registrations survived the legacy argument fix.

This is a check of one module. Historical inputs, command bytes, jobs and
measurement versions remain bound by the calling test. Alias requests require
their own replay because enforcing their argument list changed behavior.
"""

import ast
import hashlib
import subprocess
from functools import lru_cache
from pathlib import Path

SERVER = "src/ls_prepost_mcp/server.py"
BEFORE = "30f363f00baa08c38dd398f96190c5188e34c8d3"
AFTER = "6b58cecb6210024d9a7ccddf8b502a780478bf91"
MEASURED = "ad0e482e0e2e9224e55301e3dee10556be854abcba668d3ec058e228bd1c5a44"
GUARDED = "71b954884d081c281fb98918f8a2adc58fc9a03683847bfda621fbf0012cd640"


def _parse(raw, expected):
    assert hashlib.sha256(raw).hexdigest() == expected
    return ast.parse(raw)


def _named(module, name):
    item, = (node for node in module.body if getattr(node, "name", None) == name)
    return item


def _compare(old, new):
    extra = _named(new, "_CompatibilityMetadata")
    assert isinstance(extra, ast.ClassDef) and extra.bases[0].id == "FuncMetadata"
    check = _named(extra, "pre_parse_json")
    assert isinstance(check.body[-2], ast.If) and isinstance(check.body[-2].body[0], ast.Raise)
    new.body.remove(extra)
    # Remove precisely the optional switch and early return for aliases.
    enforce = _named(new, "_enforce_explicit_contract")
    assert [a.arg for a in enforce.args.kwonlyargs] == ["compatibility_alias"]
    assert enforce.args.kw_defaults[0].value is False
    enforce.args.kwonlyargs.clear()
    enforce.args.kw_defaults.clear()
    branch = enforce.body.pop(2)
    assert isinstance(branch, ast.If) and branch.test.id == "compatibility_alias" and not branch.orelse
    assert len(branch.body) == 2 and isinstance(branch.body[1], ast.Return)
    assert branch.body[0].value.func.id == "_CompatibilityMetadata"
    enforce.body[0] = _named(old, "_enforce_explicit_contract").body[0]  # docstring
    # Prove both full-profile loops call the old strict path for canonical metadata.
    loops = [n for n in _named(new, "build_server").body if isinstance(n, ast.For)]
    assert [n.iter.id for n in loops] == ["SERVICE_TOOLS", "KNOWLEDGE_TOOLS"]
    for loop in loops:
        node = loop.body[-1]
        assert isinstance(node, ast.Expr) and node.value.func.id == "_enforce_explicit_contract"
        option, = node.value.keywords
        assert option.arg == "compatibility_alias"
        predicate = ast.parse('metadata["compatibility_alias"]', mode="eval").body
        assert ast.dump(option.value) == ast.dump(predicate)
        node.value.keywords.clear()
        loop.body[-1] = ast.If(test=ast.UnaryOp(op=ast.Not(), operand=predicate), body=[node], orelse=[])
    # Includes the whole compact route, all imports, the explicit parser and main().
    assert ast.dump(old) == ast.dump(new)


@lru_cache(maxsize=None)
def _git_pair(root):
    def git(*args):
        return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=root).replace(b"\r\n", b"\n")

    assert git("rev-parse", AFTER + "^").decode().strip() == BEFORE
    assert git("diff", "--name-only", BEFORE, AFTER, "--", "src").decode().splitlines() == [SERVER]
    before = git("show", BEFORE + ":" + SERVER)
    after = git("show", AFTER + ":" + SERVER)
    _compare(_parse(before, MEASURED), _parse(after, GUARDED))
    return after


def assert_server_extension(path: Path, expected: str) -> None:
    """Check the exact measured LF digest and the only permitted server.py delta."""
    path = Path(path).absolute()
    root = path.parents[2]
    assert path == root / SERVER and path.resolve(strict=True) == path
    assert expected == MEASURED
    current = path.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(current).hexdigest() == GUARDED
    assert current == _git_pair(root)
