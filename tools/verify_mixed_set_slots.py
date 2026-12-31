"""Offline P04.4 cross-check of the controlled 4.13 mixed-set capture.

A node slot uses one-based rank on this build. Shell, solid and part slots
carry the user ID. Only apply those rules after covering every registered ID
with an independent single-member set and checking the reversible SDK table.
The exported deck supplies the segment comparison. The reader has no
DataCenter.Type.SEGMENT and cannot attest segment slots.
"""
import argparse
import hashlib
import json
import stat
from pathlib import Path

from ls_prepost_mcp.export_order import LIMIT, compare, read_sets

BUILD = "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"
KINDS = ("node", "shell", "solid", "part")


def _need(test, detail):
    if not test:
        raise ValueError(detail)


def _integers(ids):
    return type(ids) is list and all(type(x) is int and 0 < x < 100_000_000 for x in ids)


def read_order(raw, groups, binary):
    """Return the observed IDs without sorting either side of the comparison."""
    _need(binary == BUILD and raw["python"] == [3, 10, 18], "Uncalibrated reader or build")
    _need("SEGMENT" not in raw["types"] and raw["unavailable"] == [["segment", "type"]],
          "Unexpected native reader coverage")
    _need(all(set(raw[key]) == set(KINDS) for key in ("registry", "mapping", "slots")),
          "Incomplete or unrecognized registry")
    actual = {}
    for kind in KINDS:
        _need(kind.upper() in raw["types"], "Missing entity type")
        ids = raw["registry"][kind]
        _need(_integers(ids) and ids and ids == sorted(set(ids)), "Invalid native registry")
        table = raw["mapping"][kind]
        _need(type(table) is list and all(type(row) is list and all(type(v) is int for v in row) for row in table)
              and table == [[uid, rank, uid] for rank, uid in enumerate(ids)], "Invalid native ID round trip")
        slots = raw["slots"][kind]
        targets = {str(sid): members for (name, sid), members in groups.items() if name == kind}
        _need(set(slots) == set(targets), "Missing or extra native set IDs")
        users = {rank+1 if kind == "node" else uid: uid for uid, rank, _ in table}
        controls = set()
        for sid, members in targets.items():
            vector = slots[sid]
            _need(_integers(vector) and len(vector) == len(set(vector)) and all(v in users for v in vector),
                  "Invalid native set member")
            reread = [users[v] for v in vector]
            _need(sorted(members) == sorted(reread), "Native membership differs")
            if len(members) == 1:
                controls.add(members[0])
            actual[kind, int(sid)] = reread
        _need(controls == set(ids), "Require singleton controls for every registered user ID")
    return actual


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _snapshot(paths):
    result = {}
    for i, path in enumerate(paths):
        info = path.lstat()
        limit = 4 * 1024**2 if i in (2, 3) else LIMIT
        _need(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit, "Invalid file type or size")
        identity = info.st_dev, info.st_ino
        _need(identity not in result, "Need distinct input, saved and observation files")
        result[identity] = (i, digest(path))
    return result


def _object(pairs):
    fields = dict(pairs)
    _need(len(fields) == len(pairs), "Duplicate observation key")
    return fields


def verify(model, saved, before, after, first_export, last_export, binary):
    """Compare actual set observations and both exports, including order and triangle winding."""
    paths = model, saved, before, after, first_export, last_export
    snapshot = _snapshot(paths)
    token = digest(model)
    _need(token == digest(saved), "Saved data differs from source")
    original = read_sets(model, token)
    _need({kind for kind, sid in original} == {*KINDS, "segment"}, "Expected all five set families")
    observed, exported, reports = [], [], []
    for path, capture, output in ((model, before, first_export), (saved, after, last_export)):
        record = json.loads(capture.read_bytes(), object_pairs_hook=_object)
        resolved = read_order(record, original, binary)
        fingerprint = digest(output)
        groups = read_sets(output, fingerprint)
        _need(set(groups) == set(original), "Exported set inventory differs")
        _need(all(groups[key] == members for key, members in resolved.items()), "Export disagrees with native IDs")
        observed.append(record)
        exported.append(groups)
        report = compare(path, output, token, fingerprint)
        _need(report["status"] in ("changed", "unchanged"), "Incomplete export comparison")
        reports.append(report)
    _need(observed[0] == observed[1], "Native registry or set slots changed on reopen")
    _need(exported[0] == exported[1], "Exported member sequence changed on reopen")
    _need(snapshot == _snapshot(paths), "Files changed during comparison")
    return dict(native_set_count=len(resolved), segment_set_exports=len(original)-len(resolved),
                segment_slots_checked=False, stable_on_reopen=True,
                definition_order_preserved=all(r["status"] == "unchanged" for r in reports), exports=reports)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "saved", "before", "after", "first_export", "last_export"):
        parser.add_argument("--" + name.replace("_", "-"), type=Path, required=True)
    parser.add_argument("--binary", required=True, help="Observed executable SHA256")
    verdict = verify(**vars(parser.parse_args()))
    print(json.dumps(verdict, indent=2))
    raise SystemExit(0 if verdict["definition_order_preserved"] else 2)
