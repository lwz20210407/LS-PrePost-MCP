"""P06. Match native K re-exports to the actual create_entities files and the two-block fixture."""

import hashlib
import json
import re
from collections import Counter
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import numpy as np

from examples.workflows.fixture_roundtrip import fixture
from tests.preprocess_entry_replay import _sources

PROJECT = Path(__file__).resolve().parents[1]
DIRECTORY = PROJECT / "docs/decisions/evidence/p06-contact-creation"
SUMMARY = DIRECTORY / "reopen.json"
HOST = json.loads((DIRECTORY / "evidence.json").read_bytes())
DATA = json.loads(SUMMARY.read_bytes())
REPLAY = json.loads((DIRECTORY / "replay.json").read_bytes())
CASES = {
    "single": ("automatic_single_surface-part_set-none", 712),
    "tied": ("tied_surface_to_surface_offset-segment_set-part_set", 729),
    "sliding": ("automatic_surface_to_surface-part_set-segment_set", 706),
    "eroding": ("eroding_surface_to_surface-segment_set-part", 719),
    "nodal": ("automatic_nodes_to_surface-node_set-segment_set", 733),
}
PROFILES = {"410": "full", "411": "compact", "412": "full", "413": "full", "414": "compact"}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(value):
    return sha(json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode("ascii"))


def test_immutable_export_source_and_separate_negative_controls():
    raw = SUMMARY.read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == "16a4afcda62ea071dccda159cc18c997b5cc59127460e473fdffafbd0728bcfe"
    assert not re.search(rb"[A-Za-z]:[\\/]|\\\\|/Users/|/home/", raw)
    assert DATA["schema"] == 1 and DATA["native_operation"] == "export_keyword"
    assert DATA["task"] == "P06" and DATA["acceptance_changed"] is DATA["solver"] is False
    assert DATA["source"] == {
        "head": "4c0127043e33faf7cd5dab0c10f45aeb9de580e9",
        "tree": "9b52e042ae3f961409b79c5a68822c3cae0a5fd6",
        "snapshot": "b3701ed10dea9bfa74dff7ef0e65046f6b611e335f162c47b56d29c5e41c4be5",
        "count": 1200,
    }
    files = DATA["source_files_lf"]
    assert len(files) == 20
    for path, token in HOST["source"]["files"].items():
        assert files[path] == token
    # Native re-open is historical. Resolve all twenty files from the exact
    # assembly used to run it. The latest host replay below binds its input bytes.
    _sources(DATA["source"]["head"], files)
    assert REPLAY["native"] is False and REPLAY["source"]["head"] != DATA["source"]["head"]
    assert REPLAY["cards"] == HOST["cards"]
    controls = DATA["controls"]
    assert controls["native"] is False and controls["source"] == DATA["source"]["head"]
    names = {"cid", "heading", "keyword", "side-a", "invert-face", "node-coordinate"}
    expected = {(key, name) for key in CASES for name in names}
    expected.update((key, "side-b") for key in CASES if key != "single")
    expected.update((key, name) for key in CASES if key != "tied" for name in ("static-friction", "numeric-format"))
    expected.add(("eroding", "erosop"))
    assert len(controls["cases"]) == len(expected) == 43
    for item in controls["cases"]:
        expected.remove((item["label"], item["name"]))
        assert item["expected_accept"] is item["observed_accept"] is (item["name"] == "numeric-format")
        assert re.fullmatch("[a-f0-9]{64}", item["sha256"])
    assert not expected


def fixture_arrays():
    body = fixture().decode("ascii")
    assert sha(fixture()) == HOST["fixture_sha256"]
    xyz = {}
    for line in body.split("*NODE\n")[1].split("*")[0].splitlines():
        if line and not line.startswith("$"):
            uid, *values = line.split()
            xyz[int(uid)] = [format(Decimal(x).normalize(), "f") if Decimal(x) else "0" for x in values[:3]]
    assert len(xyz) == 77
    renumber, = HOST["renumber"]
    assert renumber == dict(op="renumber", kind="part", mapping={"1": 21, "2": 42})
    elements = []
    for line in body.split("*ELEMENT_SOLID\n")[1].split("*")[0].splitlines():
        if line and not line.startswith("$"):
            eid, pid, *nodes = line.split()
            elements.append([int(eid), renumber["mapping"][pid], *map(int, nodes)])
    directed = DATA["directed_sets"]
    groups = {(kind, sid): rows for kind, sid, rows in directed}
    assert len(directed) == len(groups) == 6
    assert groups["part_set", 71] == [42] and groups["part_set", 83] == [21] and groups["part_set", 91] == [21, 42]
    assert groups["node_set", 31] == list(range(101, 110))
    assert len(elements) == 24
    points = {k: np.array(v, dtype=float) for k, v in xyz.items()}
    for sid, pid, size in ((72, 42, 24), (84, 21, 48)):
        faces = groups["segment_set", sid]
        assert len(faces) == size
        uses, owners = Counter(), {}
        for _, part, *ids in elements:
            if part != pid:
                continue
            bounds = np.stack([points[n] for n in ids])
            for axis in range(3):
                for value in (bounds[:, axis].min(), bounds[:, axis].max()):
                    key = frozenset(n for n in ids if points[n][axis] == value)
                    assert len(key) == 4
                    uses[key] += 1
                    owners[key] = bounds.mean(axis=0)
        assert {frozenset(f) for f in faces} == {f for f, n in uses.items() if n == 1}
        for face in faces:
            a, b, c, d = [points[n] for n in face]
            assert np.cross(b - a, c - a) @ ((a + b + c + d) / 4 - owners[frozenset(face)]) > 0
    parts = [["block", 42, 1, 2, 0, 0, 0, 0, 0], ["plate", 21, 1, 1, 0, 0, 0, 0, 0]]
    return dict(nodes=digest([[i, *xyz[i]] for i in sorted(xyz)]), solids=digest(sorted(elements)),
                directed_sets=digest(directed), part_links=digest(parts))


def check_card(label, entry):
    key, cid = CASES[label]
    archived = HOST["cards"][key]
    keyword, identity, *original = archived["fixed_rows"]
    record = DATA["comparisons"][entry["comparison_sha256"]]
    assert digest(record) == entry["comparison_sha256"]
    assert record["keyword"] == keyword and record["sides"] == archived["sides"]
    assert record["cid"] == cid and record["title"] == "Plate impact"
    assert record["rows"][0] == identity == f"{cid:10}Plate impact"
    assert record["explicit_differences"] == [] and all(record["same_set_order"].values())
    assert record["parts"] == [21, 42] and record["coordinate_count"] == 77 and record["cell_count"] == 24
    assert record["set_sizes"] == {"31": 9, "71": 1, "72": 24, "83": 1, "84": 48, "91": 2}
    assert record["same_set_order"].keys() == record["set_sizes"].keys() == record["set_headers"].keys()
    assert all(sid == header[0] for sid, header in record["set_headers"].items())
    blank, formatted = [], []
    for i, (before, after) in enumerate(zip(original, record["rows"][1:], strict=True), start=1):
        assert len(before) <= 80 and len(after) <= 80
        for j in range(8):
            a = before[j * 10:j * 10 + 10].strip()
            b = after[j * 10:j * 10 + 10].strip()
            if a == b:
                continue
            if a:
                assert b and Decimal(a) == Decimal(b)
                formatted.append([i, j + 1, a, b])
            else:
                assert Decimal(b) == (Decimal("1E20") if label == "single" and (i, j + 1) == (2, 8) else 0)
                blank.append([i, j + 1, a, b])
    assert blank == record["blank_fields_written"] and formatted == record["format_changes"]
    if label == "eroding":
        assert int(record["rows"][4][10:20]) == 1


def test_all_five_native_exports_per_installed_build_and_same_mesh():
    canonical = fixture_arrays()
    assert DATA["cases"] == {label: v[0] for label, v in CASES.items()}
    assert len(DATA["observations"]) == 5 and {r["version"] for r in DATA["observations"]} == set(PROFILES)
    assert len({r["executable"] for r in DATA["observations"]}) == 5
    executable_map = json.loads((DIRECTORY.parent / "p06-identified-contact-replay/recipes.json").read_bytes())["versions"]
    ids, used, times = set(), set(), []
    program = 'new\nrunpython "bootstrap.py"\nsave keyword "model.k"\nexit\n'
    for run in DATA["observations"]:
        version = run["version"]
        file_version = f"4.{version[1:]}.0.1"
        assert all(run[k] == DATA["source"][k] for k in ("head", "tree", "snapshot"))
        assert run["original_input"] == sha((DIRECTORY / "evidence.json").read_bytes().replace(b"\r\n", b"\n"))
        assert run["mode"] == PROFILES[version]
        assert run["executable"] == executable_map[file_version]["executable_sha256"]
        assert set(run["cases"]) == set(CASES)
        for label, job in zip(CASES, run["jobs"], strict=True):
            row = run["cases"][label]
            host = HOST["runs"][run["mode"]]["calls"][CASES[label][0]]
            assert row["original"] == host["job_id"] != row["job"] == job["job"]
            assert row["model"] == host["saved_sha256"] != row["output"]
            replay = REPLAY["runs"][run["mode"]]["calls"][CASES[label][0]]
            assert replay["saved_sha256"] == row["model"] and replay["job_id"] != row["original"]
            assert row["references"] is row["host_complete"] is True and row["host_check"] == "passed"
            assert row["ref_summary"] == dict(duplicates=0, dangling=0, unverified_dangling=0)
            assert row["warnings"] == row["diagnostics"] == 0
            for name in ("raw_check", "raw_export", "raw_readback", "output"):
                assert re.fullmatch("[a-f0-9]{64}", row[name])
            used.add(row["comparison_sha256"])
            check_card(label, row)
            assert re.fullmatch("[a-f0-9]{32}", row["job"])
            ids.add(job["job"])
            assert job["canonical"] == canonical and job["file_version"] == file_version
            assert job["fixed_file_version"] == ("4.9.0.1" if version in ("410", "411") else file_version)
            assert job["resource_conflict"] is (version in ("410", "411")) and job["runtime_verified"] is False
            assert job["action"] == "export_keyword" and job["program_sha256_lf"] == sha(program.encode("ascii"))
            assert job["engine"] == "unverified" and job["isolation"] == "windows_job"
            assert job["returncode"] == 0 and job["pid"] > 0
            for name in ("manifest", "log_sha256", "recorded_sha256", "request_sha256", "response_sha256"):
                assert re.fullmatch("[a-f0-9]{64}", job[name])
            times.append((datetime.fromisoformat(job["started"]), datetime.fromisoformat(job["ended"])))
    assert used == set(DATA["comparisons"]) and len(ids) == len(times) == 25
    times.sort()
    assert all(a < b <= c < d for (a, b), (c, d) in zip(times, times[1:]))
