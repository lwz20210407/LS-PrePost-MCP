"""Independently replay one archived THOR geometry pair. No solver or project reader."""

import argparse
import csv
import hashlib
import json
import re
import zlib
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/q03-vtti-d3plot"
FOLDER = "T2_Injury_Risk/TL5CMB2_last/THOR/"
MEASUREMENTS = "5aa25cefbb25ea014ad021fafcffa45ec49d6f6e3209b888f6295e8cf776ee70"
PAIR = "987df558a97cd3566e7ebce7a319812b8986e287c2ba2371fa1f7987d2918504"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def document(name, digest):
    raw = (EVIDENCE / name).read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == digest
    return json.loads(raw)


def originals(folder, sources, root):
    """Read only the pinned names. An INCLUDE card never supplies a filesystem path."""
    paths = {}
    for source in sources:
        name = source["path"].removeprefix(root)
        assert re.fullmatch(r"[A-Za-z0-9_]+(?:[.]k)?", name) and source["path"] == root + name
        path = folder / name
        assert path.is_file() and not path.is_symlink() and name.lower() not in paths
        raw = path.read_bytes()
        assert len(raw) == source["uncompressed"] and sha(raw) == source["sha256"], name
        assert zlib.crc32(raw) == source["crc32"]
        paths[name.lower()] = path
    return paths


def blocks(path):
    """Only the exact archived layout is supported. No parameter or transformation evaluation."""
    key, rows = "", []
    with path.open(encoding="latin1") as stream:
        for line, value in enumerate(stream, 1):
            text = value.strip()
            if text.startswith("*"):
                if key:
                    yield key, rows
                key, rows = re.split(r"[ ,\t]", text[1:].upper(), maxsplit=1)[0], []
            elif text and not text.startswith("$") and not key.startswith("DEFINE_CURVE"):
                rows.append((line, value.rstrip("\r\n")))
    yield key, rows


def ids(row, width):
    fields = next(csv.reader([row], strict=True)) if "," in row else [
        row[i : i + 10] for i in range(0, width * 10, 10)
    ]
    return [v.strip() for v in fields[:width]]


def keyword_tables(files):
    visited, parts, materials, constraints = [], {}, {}, []
    elements, nodes, kinds = defaultdict(list), [], Counter()
    layouts = {"ELEMENT_SOLID": ("solid", 10), "ELEMENT_SHELL": ("shell", 6),
               "ELEMENT_BEAM": ("beam", 4), "ELEMENT_SEATBELT": ("beam", 4),
               "ELEMENT_DISCRETE": ("beam", 4)}

    def walk(name):
        path = files[name.lower()]
        assert path.name not in visited
        visited.append(path.name)
        # The eight PM2 files contain only prescribed motion curves, all hash checked above.
        if name.lower().startswith("pm2"):
            return
        for card, rows in blocks(path):
            if card == "INCLUDE":
                for _, ref in rows:
                    walk(ref.strip())
            elif card.startswith(("INCLUDE_", "PARAMETER", "DEFINE_TRANSFORM")):
                raise ValueError(card)
            elif card in {"PART", "PART_CONTACT"}:
                line, row = rows[-1 if card == "PART" else -2]
                pid, sec, mid = map(int, ids(row, 3))
                assert pid > 0 and pid not in parts
                title = rows[0][1].strip() if rows[0][0] != line else ""
                parts[pid] = (sec, mid, title, path.name, line)
                kinds[card] += 1
            elif card.startswith("MAT_"):
                line, row = rows[int(card.endswith("_TITLE"))]
                mid = int(ids(row, 1)[0])
                assert mid not in materials
                materials[mid] = (card, path.name, line)
            elif card == "CONSTRAINED_NODAL_RIGID_BODY":
                line, row = rows[0]
                first, _, third = ids(row, 3)
                constraints.append([path.name, line, int(first), int(third)])
            elif card == "NODE":
                raw = b"".join(row[:56].encode("ascii") for _, row in rows)
                assert len(raw) == 56 * len(rows)
                nodes.append(np.frombuffer(raw, dtype=[("id", "S8"), ("xyz", "S16", 3)]))
            elif card in layouts:
                family, width = layouts[card]
                raw = b"".join(row[: 8 * width].encode("ascii") for _, row in rows)
                assert len(raw) == 8 * width * len(rows)
                elements[family].append(np.frombuffer(raw, dtype="S8").astype("<i4").reshape(-1, width))
                kinds[card] += len(rows)

    walk("mainTHOR.k")
    assert len(visited) == len(files) == 21 and all(p[1] in materials for p in parts.values())
    points = np.concatenate(nodes)
    tables = {"nodes": (points["id"].astype("<i4"), points["xyz"].astype("<f4"))}
    for family, series in elements.items():
        values = np.vstack(series)
        tables[family] = (values[:, 0], values[:, 1:])
    return tables, visited, parts, materials, constraints, kinds


def plot_tables(raw):
    """Read the 4-byte little-endian geometry and NARBS block for these two pinned members."""
    words = np.frombuffer(raw, dtype="<i4")
    header = words[:64]
    assert header[[11, 15, 16, 23, 28, 31, 40, 51, 57]].tolist() == [1, 4, 274694, 453094, 680, 105862, 0, 617, 0]
    count = int(sum(header[[24, 29, 32, 41]]))
    assert count == 499
    pos = 64 + 3 * header[16]
    positions = words[64:pos].view("<f4").reshape(-1, 3)
    tables, packed = {}, {}
    for family, n, width in (("solid", header[23], 9), ("beam", header[28], 6), ("shell", header[31], 5)):
        packed[family] = words[pos : pos + n * width].reshape(-1, width)
        pos += n * width
    numbering, end = words[pos : pos + 16], pos + header[39]
    assert numbering[0] < 0 and numbering[1] + numbering[0] == header[16]
    assert numbering[[5, 6, 7, 8, 13, 14, 15]].tolist() == [274694, 453094, 680, 105862, 617, 118, 617]
    pos += 16
    node_ids = words[pos : pos + header[16]]
    tables["nodes"] = (node_ids, positions)
    pos += len(node_ids)
    owner, sorted_owner, ordering = words[end - 3 * header[51] : end].reshape(3, header[51])
    assert not sorted_owner[count:].any() and not ordering[count:].any()
    assert np.array_equal(np.sort(ordering[:count]), np.arange(1, count + 1))
    assert np.array_equal(owner[ordering[:count] - 1], sorted_owner[:count])
    assert len(np.unique(owner[:count])) == count and words[end].view("<f4") == -999999.0
    assert words[end + 1 : end + 3].tolist() == [90001, count]
    titles = np.frombuffer(raw, dtype=[("id", "<i4"), ("name", "S72")], count=count, offset=4 * (end + 3))
    assert np.array_equal(titles["id"], owner[:count])
    names = {int(t["id"]): t["name"].decode("latin1").strip(" \0") for t in titles}
    for family, packed_rows in packed.items():
        ids = words[pos : pos + len(packed_rows)]
        pos += len(ids)
        slots = packed_rows[:, -1]
        assert 0 < slots.min() <= slots.max() <= count
        nodes = packed_rows[:, :2] if family == "beam" else packed_rows[:, :-1]
        assert 0 <= nodes.min() <= nodes.max() <= len(node_ids)
        refs = np.where(nodes > 0, node_ids[nodes - 1], 0)
        tables[family] = (ids, np.column_stack([owner[slots - 1], refs]))
    assert pos + 3 * header[51] == end
    return tables, names, owner[count:].tolist(), header


def alignment(first, second):
    a, u = first
    b, v = second
    assert len(a) == len(np.unique(a)) and len(b) == len(np.unique(b))
    shared, i, j = np.intersect1d(a, b, assume_unique=True, return_indices=True)
    assert len(a) == len(shared) and np.isfinite(u[i]).all()
    assert np.array_equal(u[i], v[j]) and u[i].tobytes() == v[j].tobytes()
    return dict(keyword=len(a), plot=len(b), shared=len(shared), ids=sha(shared.astype("<i4").tobytes()),
                keyword_hash=sha(u[i].tobytes()), plot_hash=sha(v[j].tobytes()),
                plot_only=np.setdiff1d(b, a).tolist())


def compare(files, result):
    card, visited, parts, materials, constraints, kinds = keyword_tables(files)
    raw = result["d3plot"].read_bytes()
    data, titles, tail, header = plot_tables(raw)
    checked = {k: alignment(card[k], data[k]) for k in data}
    assert all(titles[pid] == row[2] for pid, row in parts.items())
    units = files["mainthor.k"].read_text("latin1").splitlines()[3].split()
    assert units[:2] == ["$", "units:"]
    declarations = [row[2] for row in constraints]
    summary = dict(includes=visited, matched=checked, cards=kinds, materials=Counter(x[0] for x in materials.values()),
                   unit_comment=units[2:], plot_title=raw[:40].decode("ascii").strip(),
                   blank_titles=sum(not row[2] for row in parts.values()),
                   parts=[len(parts), len(titles)], plot_only_parts={p: titles[p] for p in titles.keys() - parts.keys()},
                   cnrb=constraints, trailing_slots=tail, distinct=[len(set(declarations)), len(set(tail))],
                   numeric_overlap=len(set(tail) & set(declarations)))
    same_number = {}
    for family in ("solid", "shell"):
        element, values = data[family]
        index, = np.flatnonzero(element == 50071260)
        same_number[family] = values[index].tolist()
    summary["id_50071260"] = same_number
    assert header[[18, 20, 21, 22, 27, 34]].tolist() == [4329, 1, 1, 1, 22, 15]
    # Time and globals, three nodal vectors, then one record per solid. Sxx..Sxz, plastic strain, HSV1..9, strain.
    start = 1 + int(header[18]) + 9 * int(header[16])
    state = np.frombuffer(result["d3plot01"].read_bytes(), dtype="<f4")
    width = int(header[27])
    solid = state[start : start + int(header[23]) * width].reshape(-1, width)
    value = solid[:, 7 + 4]
    assert np.isfinite(value).all()
    owners = data["solid"][1][:, 0]
    mapping = {int(p): [parts[p], materials[parts[p][1]]] for p in np.unique(owners[value > 0])}
    summary["slot5"] = dict(positive=int((value > 0).sum()), negative=int((value < 0).sum()),
                            zero=int((value == 0).sum()), raw=sha(value.tobytes()), positive_parts=mapping)
    return json.loads(json.dumps(summary, allow_nan=False))


def replay(deck, results):
    record = document("paired-keyword.json", PAIR)
    old = document("measurements.json", MEASUREMENTS)["archive"]
    files = originals(deck, record["keywords"], FOLDER)
    result = originals(results, old["sources"][:2], FOLDER + "results/")
    observed = compare(files, result)
    assert observed == record["observations"]
    assert files == originals(deck, record["keywords"], FOLDER)
    assert result == originals(results, old["sources"][:2], FOLDER + "results/")
    return observed


def test_public_keyword_pair_uses_the_same_vtti_archive_and_preserves_original_member_hashes():
    report = document("paired-keyword.json", PAIR)
    archive = document("measurements.json", MEASUREMENTS)["archive"]
    assert report["measurements_lf"] == MEASUREMENTS
    assert report["doi"] == archive["doi"] == "10.15787/VTT1/D9UA9N"
    assert report["license"] == archive["license"] == "CC0 1.0"
    assert report["index"] == archive["index"] and report["source_root"] == FOLDER
    assert [entry["path"] for entry in archive["sources"][:2]] == [
        FOLDER + "results/d3plot", FOLDER + "results/d3plot01"
    ]
    files, entries = report["keywords"], report["observations"]["includes"]
    assert len(files) == len(entries) == len(set(entries)) == 21
    assert entries[0] == "mainTHOR.k"
    assert sum(e["uncompressed"] for e in files) == 191811938
    assert {e["path"] for e in files} == {FOLDER + name for name in entries}
    assert all(re.fullmatch("[0-9a-f]{64}", e["sha256"]) and 0 <= e["crc32"] < 2**32 for e in files)
    assert [(e["file"], e["folder"], e["retained"], e["crc_passed"]) for e in report["archives"]] == [
        (1918, 16, 17, 107), (1918, 17, 4, 4)
    ]


def test_public_keyword_pair_keeps_shared_rows_and_distinct_domains_with_the_same_number():
    record = document("paired-keyword.json", PAIR)["observations"]
    assert record["cards"] == {
        "PART": 495, "PART_CONTACT": 3, "ELEMENT_SOLID": 453094, "ELEMENT_SHELL": 105861,
        "ELEMENT_BEAM": 121, "ELEMENT_SEATBELT": 553, "ELEMENT_DISCRETE": 6,
    }
    extras = [52610695, 52610696, 52610697, 52610698]
    expected = {"nodes": (274690, extras), "solid": (453094, []), "shell": (105861, [50071260]), "beam": (680, [])}
    for family, (shared, extra) in expected.items():
        measured = record["matched"][family]
        assert measured["keyword"] == measured["shared"] == shared
        assert measured["plot_only"] == extra and measured["plot"] == shared + len(extra)
        assert measured["keyword_hash"] == measured["plot_hash"] != measured["ids"]
    assert record["parts"] == [498, 499] and record["blank_titles"] == 33
    assert record["plot_only_parts"] == {"50000430": "null shells for visualization"}
    assert record["id_50071260"]["shell"] == [50000430, *extras]
    solid = record["id_50071260"]["solid"]
    assert solid[0] == 50000215 and len(solid) == 9 and set(solid[1:]).isdisjoint(extras)


def test_constraints_do_not_imply_a_one_to_one_map_from_trailing_slots():
    record = document("paired-keyword.json", PAIR)["observations"]
    source = document("measurements.json", MEASUREMENTS)["numbering"]
    cards, tail = record["cnrb"], record["trailing_slots"]
    assert tail == source["raw_ids"][499:] and len(tail) == 118
    assert Counter(c[0] for c in cards) == {"cabin.k": 26, "interior.k": 70, "beltTHOR.k": 4, "dummyTHOR.k": 22}
    declared = {entry[2] for entry in cards}
    assert [len(declared), len(set(tail))] == record["distinct"] == [122, 96]
    assert record["numeric_overlap"] == len(declared.intersection(tail)) == 69
    assert set(source["raw_ids"][:499]).intersection(tail) == {27, 28, 29, 30}
    duplicates = {i for i, count in Counter(tail).items() if count > 1}
    assert duplicates == set(range(31, 54)) - {40}


def test_both_unit_strings_and_stored_slot_five_are_kept_without_a_thickness_interpretation():
    record = document("paired-keyword.json", PAIR)["observations"]
    assert record["unit_comment"] == ["ton", "mm", "s", "N", "MPa", "N-mm"]
    assert record["plot_title"] == "LS-DYNA THOR-NT model mm kg kN ms"
    assert sum(record["materials"].values()) == 266
    history = record["slot5"]
    assert (history["positive"], history["negative"], history["zero"]) == (5536, 4, 447554)
    assert sum(history[k] for k in ("positive", "negative", "zero")) == record["matched"]["solid"]["plot"]
    assert history["raw"] == "957bfa5a9bc55388a38d1c661d243ff83e0e0093eddf656789f21b656faec82e"
    owners = history["positive_parts"]
    assert set(map(int, owners)) == {50000049, 50000050, 50000215, 50000270, 50000393, 50000403}
    assert {material[0].removesuffix("_TITLE") for _, material in owners.values()} == {
        "MAT_ELASTIC", "MAT_BLATZ-KO_RUBBER"
    }


def test_pair_reader_rejects_missing_ids_duplicate_ids_and_coordinate_drift():
    from pytest import raises

    ids = np.array([31, 32], dtype="<i4")
    coords = np.array([[1.0, 2.0, 0.0], [4.0, 5.0, 6.0]], dtype="<f4")
    source = (ids, coords)
    replayed = alignment(source, (ids[::-1], coords[::-1]))
    assert replayed["shared"] == 2 and replayed["keyword_hash"] == replayed["plot_hash"]
    with raises(AssertionError):
        alignment(source, (ids[:1], coords[:1]))
    with raises(AssertionError):
        alignment(source, (np.array([31, 31], dtype="<i4"), coords))
    with raises(AssertionError):
        alignment(source, (ids, np.nextafter(coords, np.float32(10.0))))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O to enable all checks.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("keywords", type=Path)
    parser.add_argument("results", type=Path)
    args = parser.parse_args()
    print(json.dumps(replay(args.keywords, args.results), ensure_ascii=False, indent=2, sort_keys=True))
