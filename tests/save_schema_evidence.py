"""Check the exact save-only schema extension for historical, non-save MCP routes.

The old hash is reconstructed from the working source without reading Git. Neither
the implementation of save_model nor any other operation may have changed.
New save requests require their own validation and native reopen evidence.
"""

import hashlib
from pathlib import Path

BEFORE = "7cc31ec48af39c7387ca5282f1d905b478af07edee66b0ecc7790864c37de2ac"
AFTER = "b90cb0c214562bba0e330fd825177d8314e5f42c52f159399d7ddf069e4b6165"


def assert_save_schema_extension(path: Path, previous: str) -> None:
    assert path.name == "model_target_tools.py" and previous == BEFORE
    source = path.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(source).hexdigest() == AFTER
    start = source.index(b"def _unique_save_parts(")
    end = source.index(b"class ModelTargetTools:", start)
    restored = source[:start] + source[end:]
    for new, old in (
        (b"from typing import Annotated, Literal", b"from typing import Literal"),
        (b"from pydantic import AfterValidator, Field, StrictBool, StrictInt",
         b"from pydantic import StrictBool, StrictInt"),
        (b"expected_counts: SaveCounts", b"expected_counts: dict[str, StrictInt]"),
        (b"expected_part_ids: SavePartIds", b"expected_part_ids: list[StrictInt]"),
    ):
        assert restored.count(new) == 1
        restored = restored.replace(new, old)
    assert hashlib.sha256(restored).hexdigest() == previous
