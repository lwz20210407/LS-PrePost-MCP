"""Read fixed LS-PrePost scalar fringe PNGs. Unrecognized layouts or glyphs fail.

Only 3300 x 2550 images with a known text mask and ten equal color bands
are supported. The PNG alone does not establish the version, state, scope,
or the value of an arbitrary element. Supply these through a separate run.
"""
import argparse
import json
from pathlib import Path

from ls_prepost_mcp.fringe_image import (
    _HEAD,
    _NODE_TITLES,
    _NUMBER,
    _RGB,
    _SCALE,
    _SMALL,
    _TITLE,
    _read,
    _region_pixels,
    compare,
    read_fringe,
)

__all__ = [
    "_HEAD",
    "_NODE_TITLES",
    "_NUMBER",
    "_RGB",
    "_SCALE",
    "_SMALL",
    "_TITLE",
    "_read",
    "_region_pixels",
    "compare",
    "read_fringe",
    "main",
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("png", type=Path)
    parser.add_argument("--quantity", choices=sorted(_TITLE), default="von_mises")
    parser.add_argument("--reference", type=Path, help="JSON with time and values keyed by EID")
    args = parser.parse_args()
    try:
        decoded = read_fringe(args.png, quantity=args.quantity)
        if args.reference:
            ref = json.loads(args.reference.read_text(encoding="utf-8"))
            values = {int(k): v for k, v in ref["values"].items()}
            decoded["mismatches"] = compare(decoded, time=ref["time"], values=values, quantity=args.quantity)
    except (ValueError, OSError, ArithmeticError, KeyError, TypeError, AttributeError) as exc:
        parser.error(str(exc))
    print(json.dumps(decoded))
    return int(bool(decoded.get("mismatches")))


if __name__ == "__main__":
    raise SystemExit(main())
