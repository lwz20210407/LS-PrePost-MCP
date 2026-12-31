"""Reconstruct the two three-node Joint definitions and verify the measured raw reopens."""

import hashlib
import json
import re
from datetime import datetime

import pytest

from tests.test_cylindrical_point_receipts import POINT, RECORD, deck_bytes

FOLDER = RECORD.parent.parent / "p12-point-reopen"
DISCLOSURE = FOLDER / "observations.json"
NATIVE = {
    "4.13": "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414",
    "4.10": "063e9ea35ae44b04ff08a03f5935fd84e9a18e030fb1145909df9a0c42891c24",
}
CARD = dict(keyword="*CONSTRAINED_JOINT_CYLINDRICAL_ID", heading="elastic pin", jid=7, kind="CYLINDRICAL",
            n1=201, n2=209, n4=210, n5=0, n6=0, damp=0.0, rps=1.0)
GEOMETRY = "ef2707e8d82de293f2e98dcb12be532c340ed06f6bcd90186bc2f11826e8def3"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def token(value):
    assert re.fullmatch("[0-9a-f]{64}", value)


def measured():
    raw = DISCLOSURE.read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == "3ff7d1628545e5d90cb585b25ae7399526a177224b4f4f1264154c2e97854a90"
    assert not re.search(rb"(?i)[a-z]:[\\/]|\\\\|pythonwoking|appdata|lspost.msg|users/", raw)
    data = json.loads(raw)
    assert not data["solver"] and not data["typed_joint"]
    previous = json.loads(RECORD.read_bytes())["versions"][1]
    head = data["header"]
    assert head["clean"] and head["head"] == previous["head"]
    assert head["snapshot"] == previous["snapshot"] and head["count"] == previous["source_count"]
    assert head["sources"].keys() == head["sources_lf"].keys()
    assert head["extra_git_lf"]["examples/workflows/engineering_request.py"] == (
        previous["sources"]["examples/workflows/engineering_request.py"])
    for key, value in previous["sources"].items():
        if key in head["sources"]:
            assert head["sources_lf"][key] == value
    assert "src/ls_prepost_mcp/domain/model/joint_checks.py" in head["sources"]
    for name in ("driver", "controller", "before", "after"):
        token(head[name])
    for value in head["sources"].values():
        token(value)
    assert head["check"] == dict(
        nodes=26, elements=3, geometry=GEOMETRY, dangling=0, duplicates=0, uncertain=0,
        owners={"201": [], "205": [], "209": [["part", 2]], "210": [["part", 2]]},
        errors=[], warnings=[], ok=True, complete=True, checked=1, unchecked=0,
        summary=[dict(keyword=CARD["keyword"], jid=7, kind="CYLINDRICAL",
                      **{k: POINT[k] for k in ("nodes", "body_a", "body_b", "free", "constrained_dof")})],
    )
    return data


def reconstruct(data, row):
    raw = ("\n".join(data["projections"][row["projection"]]) + "\n").encode("ascii")
    assert sha(raw) == row["projection"]
    assert raw.startswith(b"*KEYWORD\n") and raw.endswith(b"*END\n") and b"*INCLUDE" not in raw
    return raw


def read_lines(raw):
    lines = raw.decode("ascii").splitlines()
    assert sum(line.startswith("*CONSTRAINED_JOINT") for line in lines) == 1
    i = lines.index(CARD["keyword"])
    title, values = lines[i+1:i+3]
    assert title == "         7elastic pin" and lines[i+3].startswith("*")
    assert len(values) in (40, 80)
    cells = [values[i:i+10].strip() for i in range(0, len(values), 10)]
    assert cells[0:2] == ["201", "209"] and cells[3] == "210" and cells[2] in ("0", "")
    if len(cells) == 8:
        assert cells[4:6] == ["0", "0"] and list(map(float, cells[6:])) == [1.0, 0.]
    return [title, values], None if cells[2] == "" else int(cells[2])


def test_check_zero_and_blank_separately_and_keep_native_format_changes():
    data = measured()
    history = json.loads(RECORD.read_bytes())
    seen, times, cases = set(), [], set()
    for row in data["runs"]:
        version, name = row["version"], row["case"]
        cases.add((version, name))
        assert row["profile"] == {"valid": "full", "blank": "compact"}[name]
        assert row["binary"] == NATIVE[version]
        policy = row["policy"]
        assert policy["version_source"] == "file_version_resource" and policy["file_version"] == version + ".0.1"
        assert policy["resource_conflict"] is (version == "4.10")
        assert policy["fixed_file_version"] == ("4.9.0.1" if version == "4.10" else "4.13.0.1")
        assert row["warnings"] == [0, 0]
        assert row["save_checks"] == dict.fromkeys(
            ("input_tree_unchanged", "saved_bytes_verified", "native_reopen_counts", "native_reopen_parts"), "passed",
        )
        before, after = deck_bytes(history, name), reconstruct(data, row)
        assert sha(before) == row["source"] == row["saved"]
        for item in ("before", "after", "config", "capture", "save_response", "export_response", "export"):
            token(row[item])
        for raw, label, n3 in ((before, "before", 0 if name == "valid" else None), (after, "after", 0)):
            lines, actual = read_lines(raw)
            assert lines == row["raw_" + label] and actual == n3
            assert row[label + "_card"] == dict(CARD, n3=n3)
        save = row["save"]
        assert save["raw_reopen"] and save["root"] == "joints.k" and sorted(save["part_ids"]) == [1, 2, 3]
        assert save["counts"]["nodes"] == 26 and save["counts"]["elements"] == 3
        token(save["tree_sha256"])
        assert save["native_jobs"] == [j["job"] for j in row["jobs"][:2]]
        seen.add(save["save_job"])
        for job, role in zip(row["jobs"], ("inspect_model", "inspect_model", "export_keyword"), strict=True):
            assert job["role"] == role and job["engine"] == "unverified" and job["exit"] == 0
            assert job["status"] == "succeeded" and job["native_warnings"] == job["diagnostics"] == 0
            assert job["graphics"] is job["config_modified"] is False
            assert (job["launch_mode"], job["isolation"]) == ("c", "windows_job")
            seen.add(job["job"])
            times.append((datetime.fromisoformat(job["start"]), datetime.fromisoformat(job["end"])))
            files = job["files"]
            assert {"request.json", "job.json", "engine-result.json", "response.json"} <= files.keys()
            for value in files.values():
                token(value)
            if role == "export_keyword":
                assert files["input_data"] == row["saved"] and files["model.k"] == row["export"]
    assert len(data["runs"]) == 4 and cases == {(v, n) for v in NATIVE for n in ("valid", "blank")}
    assert len(seen) == 16 and all(re.fullmatch("[a-f0-9]{32}", uid) for uid in seen)
    assert len(times) == 12 and all(a < b for a, b in times)
    assert all(a[1] <= b[0] for a, b in zip(times, times[1:]))
    assert len(data["projections"]) == 2
    assert data["projections"].keys() == {row["projection"] for row in data["runs"]}
    for version in NATIVE:
        assert len({r["projection"] for r in data["runs"] if r["version"] == version}) == 1


@pytest.mark.parametrize("index", range(4))
def test_unchanged_geometry_and_constraint_on_archived_native_output(tmp_path, index):
    pytest.importorskip("ansys.dyna.core")
    from ls_prepost_mcp.domain.model import KeywordDeck, geometry
    from ls_prepost_mcp.domain.model.operations import check_deck
    from tools.verify_p12_joint_roundtrip import joint_records

    data = measured()
    row = data["runs"][index]
    path = tmp_path / "reread.k"
    for raw, label in [(deck_bytes(json.loads(RECORD.read_bytes()), row["case"]), "before"),
                       (reconstruct(data, row), "after")]:
        path.write_bytes(raw)
        deck = KeywordDeck.load(path)
        n, x = geometry.nodes(deck)
        e, pid, c = geometry.elements(deck, "*ELEMENT_SOLID", 8)
        assert len(set(n)) == len(n) == 26 and len(set(e)) == len(e) == 3
        points = {str(i): y for i, y in zip(n.tolist(), x.tolist(), strict=True)}
        assert points["201"] == points["209"] == [30, -5, -10] and points["210"] == [30, -5, 10]
        cells = {str(i): [k, *v] for i, k, v in zip(e.tolist(), pid.tolist(), c.tolist(), strict=True)}
        assert cells == {str(i): [1+i//100, *range(i, i+8)] for i in (1, 101, 201)}
        projection = dict(nodes=points, cells=cells)
        assert sha(json.dumps(projection, separators=(",", ":"), sort_keys=True).encode()) == GEOMETRY
        block, = deck.blocks(CARD["keyword"])
        assert joint_records(deck, block) == [row[label + "_card"]]
        current = check_deck(str(path), include_mesh=True)
        assert current["ok"] and current["complete"] and not current["errors"] and not current["warnings"]
        assert not current["references"]["dangling"] and not current["joints"]["not_checked"]
        joint, = current["joints"]["summary"]
        fields = {k: v for k, v in joint.items() if k not in ("file", "line")}
        assert json.loads(json.dumps([fields])) == data["header"]["check"]["summary"]
        assert path.read_bytes() == raw


@pytest.mark.parametrize("a,b", [(b"       209", b"       210"), (b"       210", b"       209"),
                                  (b"       201", b"       101"), (b"         0", b"       205")])
def test_changed_joint_fields_are_not_accepted(a, b):
    raw = deck_bytes(json.loads(RECORD.read_bytes()), "valid")
    prefix, body = raw.split(CARD["keyword"].encode())
    assert a in body and read_lines(raw)[1] == 0
    with pytest.raises(AssertionError):
        read_lines(prefix + CARD["keyword"].encode() + body.replace(a, b, 1))
