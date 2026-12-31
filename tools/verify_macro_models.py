"""Verify local copies of the five A05 example archives. No downloads, executable code or solver calls."""
import argparse
import hashlib
import json
import math
from pathlib import Path
from zipfile import ZipFile


def check(ok, case):
    if not ok:
        raise ValueError(f"Public A05 reference differs for {case}")


def verify(archives, item):
    case = item["case"]
    archive = archives / f"{case}.zip"
    check(hashlib.sha256(archive.read_bytes()).hexdigest() == item["archive_sha256"], case)
    with ZipFile(archive) as source:
        check(source.namelist() == [item["member"]], case)
        raw = source.read(item["member"])
    check(len(raw) == item["size_bytes"] and hashlib.sha256(raw).hexdigest() == item["sha256"], case)
    # Fixed columns are specific to these hash-pinned references, not a general keyword reader.
    points, members, card = {}, set(), ""
    anchor = item["part_element"]
    anchor_seen = False
    for line, row in enumerate(raw.decode("ascii").splitlines(), 1):
        if not row.strip() or row.lstrip().startswith("$"):
            continue
        if row.startswith("*"):
            card = row.strip().upper()
        elif card == "*NODE":
            uid = int(row[:8])
            xyz = [float(row[k:k + 16]) for k in (8, 24, 40)]
            check(uid not in points, case)
            points[uid] = xyz
            if uid == item["node"]["id"]:
                check(dict(id=uid, xyz=xyz, ordinal=len(points), line=line) == item["node"], case)
        elif card in ("*ELEMENT_SHELL", "*ELEMENT_SOLID") and int(row[8:16]) == item["chosen_part"]:
            end = 48 if card == "*ELEMENT_SHELL" else 80
            conn = {int(row[k:k + 8]) for k in range(16, end, 8) if row[k:k + 8].strip()}
            members.update(conn - {0})
            if line == anchor["line"]:
                check(item["node"]["id"] in conn and int(row[:8]) == anchor["id"]
                      and card == "*ELEMENT_" + anchor["type"].upper(), case)
                anchor_seen = True
    check(anchor_seen and len(points) == item["node_count"]
          and len(members) == item["chosen_part_nodes"] and members <= points.keys(), case)
    parts, plane, sphere = item["selector"]["predicate"]["operands"]
    check(parts == {"kind": "parts", "ids": [item["chosen_part"]]}, case)
    for key, predicates in [("selector", [parts, plane, sphere]), ("ambiguous_selector", [parts, plane])]:
        check(item[key] == {"entity_type": "node", "predicate": dict(
            kind="boolean", operator="intersection", operands=predicates)}, case)
    check(set(plane) == {"kind", "normal", "origin", "tolerance"} and plane["kind"] == "plane"
          and set(sphere) == {"kind", "center", "radius"} and sphere["kind"] == "sphere"
          and math.hypot(*plane["normal"]) == 1 and sphere["radius"] > 0, case)
    face = [n for n in members if abs(sum((x - origin) * direction for x, origin, direction in
            zip(points[n], plane["origin"], plane["normal"], strict=True))) <= plane["tolerance"]]
    selected = [n for n in face if math.dist(points[n], sphere["center"]) <= sphere["radius"]]
    check(len(face) == item["ambiguous_count"] > 1 and selected == [item["node"]["id"]], case)
    print(case, "node", selected[0], "without sphere", len(face))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", type=Path)
    parser.add_argument("archives", type=Path)
    args = parser.parse_args()
    for entry in json.loads(args.models.read_text(encoding="utf8"))["cases"]:
        verify(args.archives, entry)
