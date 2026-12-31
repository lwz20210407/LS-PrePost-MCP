"""Check an archived version policy through exact additive G01 and Q06 changes."""

import ast
import hashlib
from pathlib import Path

from tests.mixed_pick_evidence import before_mixed_picks
from tests.native_xy_evidence import checked_d93_source

MODULE = Path(__file__).resolve().parents[1] / "src/ls_prepost_mcp/native/versions.py"
MEASURED = "92c4795d27b0120aaf464b02c8b0c27b57fa46a8aea39586cd08fd9cdeee82a9"
EXTENSION = "9ea9f0f6c5b79844234ab7aa99713330fa5155712ebcf25225702b97b5e52330"
CURRENT = "016078254d3910a788c51636f68e323019acffe8ea3140f4dbba358e18ff9284"


def assert_version_extension(path: Path, expected: str) -> None:
    """Confirm the measured bytes and the separate G01 function, without claiming a new run."""
    assert path.absolute() == MODULE and path.resolve(strict=True) == MODULE, path
    assert expected == MEASURED
    current = checked_d93_source(path)
    measured, extra = current[:10283], current[10283:]
    assert len(measured) == 10283 and len(extra) == 433
    assert hashlib.sha256(measured).hexdigest() == expected
    assert hashlib.sha256(extra).hexdigest() == EXTENSION
    assert hashlib.sha256(current).hexdigest() == CURRENT

    # 4d79ca46 appended a plain definition. No statements run on import besides binding its name.
    before = ast.parse(measured)
    after = ast.parse(current)
    added = after.body.pop()
    assert ast.dump(after) == ast.dump(before)
    assert isinstance(added, ast.FunctionDef) and added.name == "require_named_view"
    assert not added.decorator_list and not added.args.defaults and added.returns is None
    assert [arg.arg for arg in added.args.args] == ["executable"]
    assert added.args.args[0].annotation is None and b"require_named_view" not in measured


def before_binout_policy(path: Path) -> bytes:
    """Check the current Q06 policy against D93 before comparing older, unrelated measurements."""
    if path == MODULE:
        return checked_d93_source(path)
    return before_mixed_picks(path)
