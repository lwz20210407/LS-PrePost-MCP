"""Bounded, literal member-order comparison for standalone, fixed-width keyword exports."""
import hashlib
import json
import re
import stat
from itertools import zip_longest
from pathlib import Path

LIMIT = 32 * 1024**2
MAX_ROWS = 200_000
MAX_SETS = 1024
WIDTHS = {b"*KEYWORD": 10, b"*KEYWORD_LONG": 20, b"*KEYWORD LONG=Y": 20}
KEYS = {b"*SET_NODE_LIST": "node", b"*SET_PART_LIST": "part", b"*SET_SHELL_LIST": "shell",
        b"*SET_SOLID": "solid", b"*SET_SEGMENT": "segment"}


class Unsupported(ValueError):
    """The exported files cannot be compared within the explicit supported subset."""


def _ensure(ok, reason):
    if not ok:
        raise Unsupported(reason)


def _uid(value):
    _ensure(re.fullmatch(rb"[0-9]{1,10}", value) and int(value) > 0, "invalid or parameterized ID")
    return int(value)


def _fields(line, width):
    _ensure(len(line) <= 8 * width and b"," not in line and b"\t" not in line, "expected fixed-width fields")
    cells = [line[i:i+width] for i in range(0, 8 * width, width)]
    if width == 20:
        # A ten-column row can otherwise be mistaken for a single left-aligned long ID.
        _ensure(all(not cell.strip(b" ") or len(cell) == width and not cell.endswith(b" ") for cell in cells),
                "expected right-aligned 20-column fields")
    return [cell.strip(b" ") for cell in cells]


def _zero(value):
    return not value or re.fullmatch(rb"0+(\.0*)?", value)


def _header(kind, cells):
    if kind == "solid":
        valid = cells[1] in (b"", b"MECH") and _zero(cells[2]) and not any(cells[3:])
    else:
        valid = all(_zero(x) for x in cells[1:5]) and not cells[7]
        if kind == "shell":
            valid = valid and not any(cells[5:7])
        else:
            valid = valid and cells[5] in (b"", b"MECH")
            valid = valid and cells[6] in (b"", {"node": b"1", "segment": b"0", "part": b""}[kind])
    _ensure(valid, "nondefault set header")
    return kind, _uid(cells[0])


def _row(kind, cells):
    if kind == "segment":
        _ensure(all(_zero(x) for x in cells[4:]), "nondefault segment attributes")
        face = tuple(map(_uid, cells[:4]))
        _ensure(len(set(face)) == 4 or len(set(face[:3])) == 3 and face[3] == face[2], "invalid segment")
        return [face]
    while cells and cells[-1] in (b"", b"0"):
        cells.pop()
    _ensure(cells, "empty list row")
    return list(map(_uid, cells))


def read_sets(path: Path, expected_sha256: str):
    """Keep row order, duplicates checked, no sorting or corner normalization."""
    info = path.lstat()
    _ensure(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= LIMIT, "expected a regular file up to 32 MiB")
    token = hashlib.sha256()
    size = total = 0
    width = None
    ended = title = False
    kind = key = None
    groups = {}
    with path.open("rb") as stream:
        for number, raw in enumerate(iter(lambda: stream.readline(4097), b""), 1):
            _ensure(number <= 500_000, "too many keyword records")
            size += len(raw)
            _ensure(size <= LIMIT and len(raw) <= 4096, "file or line exceeds comparison budget")
            token.update(raw)
            line = raw.removesuffix(b"\n").removesuffix(b"\r").rstrip(b" ")
            _ensure(b"\r" not in line and b"\x00" not in line, "unsupported record delimiter")
            if title and not line.strip():
                raise Unsupported("empty or ambiguous set title")
            if not line.strip() or line.lstrip().startswith(b"$"):
                continue
            _ensure(not ended, "unexpected data after END")
            if width is None:
                width = WIDTHS.get(line.upper())
                _ensure(width, "unsupported keyword field width")
                continue
            if line.lstrip().startswith(b"*"):
                _ensure(line.startswith(b"*"), "indented keyword")
                _ensure(not kind or key is not None, "missing set header")
                name = line.upper()
                _ensure(not name.startswith((b"*KEYWORD", b"*INCLUDE", b"*PARAMETER")), "unsupported model scope")
                kind = key = None
                if name.startswith(b"*SET"):
                    kind = KEYS.get(name.removesuffix(b"_TITLE"))
                    _ensure(kind, "unsupported set family or representation")
                    title = name.endswith(b"_TITLE")
                elif name.startswith(b"*END"):
                    _ensure(name == b"*END", "unsupported end card")
                    ended = True
                continue
            if not kind:
                continue
            if title:
                _ensure(not re.fullmatch(rb"[0-9 .+-]+", line), "ambiguous numeric set title")
                title = False
                continue
            cells = _fields(line, width)
            if not key:
                key = _header(kind, cells)
                _ensure(key not in groups and len(groups) < MAX_SETS, "duplicate set or too many sets")
                groups[key] = []
            else:
                members = _row(kind, cells)
                total += len(members)
                _ensure(total <= MAX_ROWS, "too many set members")
                groups[key].extend(members)
    _ensure(ended and width, "incomplete keyword deck")
    _ensure(size == info.st_size and token.hexdigest() == expected_sha256, "file identity changed")
    for (family, _), members in groups.items():
        distinct = {frozenset(m) for m in members} if family == "segment" else set(members)
        _ensure(members and len(distinct) == len(members), "empty or duplicate members")
    return groups


def _digest(rows):
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode("ascii")).hexdigest()


def compare(source, output, source_sha256, output_sha256):
    """Return a bounded summary. A changed set, missing proof or unsupported layout never passes."""
    result = dict(input_sha256=source_sha256, output_sha256=output_sha256)
    if not all(isinstance(x, str) and re.fullmatch("[0-9a-f]{64}", x) for x in (source_sha256, output_sha256)):
        return dict(result, status="unverified", reason="missing file identity")
    try:
        before = read_sets(source, source_sha256)
        after = read_sets(output, output_sha256)
    except Unsupported as error:
        return dict(result, status="unverified", reason=str(error))
    except OSError:
        return dict(result, status="unverified", reason="files could not be read")
    if not before and not after:
        return dict(result, status="absent")
    changed = []
    for kind, sid in sorted(before.keys() | after.keys()):
        a, b = before.get((kind, sid), []), after.get((kind, sid), [])
        if a == b:
            continue
        first = next((i, x, y) for i, (x, y) in enumerate(zip_longest(a, b), 1) if x != y)
        reason = "added" if not a else "removed" if not b else "reordered" if set(a) == set(b) else "members_changed"
        _, left, right = first
        changed.append(dict(kind=kind, sid=sid, reason=reason, index=first[0],
                            before=list(left) if isinstance(left, tuple) else left,
                            after=list(right) if isinstance(right, tuple) else right,
                            before_count=len(a), after_count=len(b), before_sha256=_digest(a), after_sha256=_digest(b)))
    return dict(result, status="changed" if changed else "unchanged", input_sets=len(before), output_sets=len(after),
                card_order_changed=list(before) != list(after), differences=changed[:20], difference_count=len(changed))


def warning(report):
    if report["status"] == "unverified":
        return f"Exported set member order unverified: {report['reason']}"
    if report["status"] == "changed":
        row = report["differences"][0]
        return (f"Export changed {report['difference_count']} set(s). First difference: {row['kind']} SID {row['sid']} "
                f"{row['reason']} at position {row['index']} ({row['before']} to {row['after']}). "
                "Use save_model to preserve the original file.")
    return None
