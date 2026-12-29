"""D79 to D80 MCP observations for transformed instances and ordinary nested INCLUDE."""
import hashlib
import json
import re
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.test_transform_roundtrip import plate_model


def evidence():
    root = Path(__file__).resolve().parents[1]
    path = root / "docs/decisions/evidence/p08-assembly-guard/observations.json"
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "31c26284d0c6d45152417754745eeb1395cccc52ce84b22ae2effd2771e18310"
    return json.loads(raw)


def files(model):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in model.parent.glob("*.k")}


def test_capture_identity_and_job_provenance():
    observed = evidence()
    assert not observed["native"] and not observed["solver"]
    assert observed["previous"]["head"] == "ecfc14c6f4c1d07c3f37e2a2da76cbe507d22858"
    assert observed["current"]["head"] == "3b497c6068c2c70b976ac9592892546dedab384b"
    assert observed["previous"]["snapshot"] == "7b8ed58792a1c93395e10d96bca548143c7dab713da67a0e654182cceb66b039"
    assert observed["current"]["snapshot"] == "3e04c8da4e7e6fe5f10268387ee2007a600004e847fa8d65664a8868dc4dacf1"
    jobs = set()
    for family, count in (("offset", 24), ("plain", 22)):
        item = observed[family]
        assert set(item["profiles"]) == {"full", "compact"}
        for rows in item["profiles"].values():
            assert len(rows) == count
            for name, pair in rows.items():
                assert set(pair) == {"previous", "current"}
                for reply in pair.values():
                    for field in ("request", "response"):
                        assert re.fullmatch("[0-9a-f]{64}", reply[field])
                    uid = reply["job_id"]
                    if name == "check":
                        assert uid is None
                    else:
                        assert re.fullmatch("[0-9a-f]{32}", uid) and uid not in jobs
                        jobs.add(uid)
    assert len(jobs) == 180


def test_archived_candidates_show_the_wrong_plate_edit_and_then_no_writes(tmp_path):
    data = evidence()["offset"]
    wrong = {"ids", "selector", "box", "legacy", "edit"}
    assert set(data["operations"]) == wrong | {"global", "query", "make"}
    assert set(data["inputs"]) == {"single", "repeat", "auto"}
    for family, source in data["inputs"].items():
        model = plate_model(tmp_path / family, repeat=family == "repeat")
        keyword = "*INCLUDE_AUTO_OFFSET" if family == "auto" else "*INCLUDE_TRANSFORM"
        model.write_bytes(model.read_bytes().replace(b"*INCLUDE_TRANSFORM", keyword.encode()))
        assert files(model) == source
        plate = model.with_name("plate.k").read_bytes()
        altered = plate.replace(b"\n1,0,0,0\r\n", b"\n1,0.0,1.0,0.0\r\n")
        assert altered != plate
        candidate = {"main.k": source["main.k"], "plate.k": hashlib.sha256(altered).hexdigest()}
        for profile in data["profiles"].values():
            for name in data["operations"]:
                pair = profile[family + "-" + name]
                prior, fixed = pair["previous"], pair["current"]
                if name in wrong:
                    assert prior["status"] == "succeeded" and prior["candidate"] == candidate
                else:
                    assert prior["status"] == "failed" and prior["candidate"] is None
                assert fixed["status"] == "failed" and fixed["candidate"] is None and not fixed["artifacts"]
                if name not in {"query", "make"}:
                    assert "transform_nodes" in fixed["error"] and keyword in fixed["error"]
                    assert ("main.k:8." if family == "repeat" else "main.k:5.") in fixed["error"]


def test_set_members_and_directed_faces_before_and_after_guard():
    data = evidence()["plain"]
    all_nodes = list(range(1, 17))
    top = [5, 6, 7, 8, 13, 14, 15, 16]
    expected = dict(ids=[3, 8, 16], parts=all_nodes, box=[2, 3, 6, 7, 9, 12, 13, 16],
                    sphere=[1, 2, 4, 5], plane=top, surface=all_nodes, shell=[501],
                    solid=[2], part=[1, 2], faces=top)
    assert data["groups"]["faces"] == [top[:4], top[4:]]
    ops = data["operations"]
    edits = ops["create"]["arguments"]["entities"]
    assert len(edits) == len(expected)
    for index, (name, members) in enumerate(expected.items()):
        assert [v for row in data["groups"][name] for v in row] == members
        edit = edits[index]
        assert edit["op"] == "create_set" and edit["sid"] == index + 101
        assert edit["selector"] == ops[name]["arguments"]["selector"]
        selection = ops["set-" + name]["arguments"]["selector"]
        assert selection["predicate"] == dict(kind="sets", ids=[edit["sid"]], set_type=edit["kind"])
        for profile in data["profiles"].values():
            for rev in ("previous", "current"):
                assert profile[name][rev]["ids"] == profile["set-" + name][rev]["ids"] == members
    assert edits[-1]["direction"] == [0, 0, 1] and edits[-1]["angle"] == 1
    for profile in data["profiles"].values():
        for rev in ("previous", "current"):
            assert all(pair[rev]["status"] == "succeeded" for pair in profile.values())
            assert profile["create"][rev]["output"] == data["inputs"]["saved"]["main.k"]
            check = profile["check"][rev]
            assert check["complete"] and check["ok"] and not check["errors"]
            assert check["duplicates"] == check["dangling"] == 0
            for kind, count in (("node", 6), ("part", 1), ("solid", 1), ("shell", 1), ("segment", 1)):
                assert check["defined"][kind + "_set"] == count


def test_replay_long_keyword_members_from_recorded_request(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    from tests.test_set_review_width_and_direction import write_mesh

    data = evidence()["plain"]
    mesh = write_mesh(tmp_path / "mesh.k", long=True, cubes=2)
    mesh.write_bytes(b"".join(mesh.read_bytes().splitlines(keepends=True)[1:-1]))
    (tmp_path / "assembly.k").write_bytes(b"*INCLUDE\nmesh.k\n")
    main = tmp_path / "main.k"
    main.write_bytes(b"*KEYWORD_LONG\n*INCLUDE\nassembly.k\n*END\n")
    original = data["inputs"]["original"]
    assert files(main) == original
    service = Service(Settings(tmp_path))
    edits = data["operations"]["create"]["arguments"]["entities"]
    result = service.create_entities(str(main), edits)
    assert result["status"] == "succeeded", result["error"]
    saved = Path(result["data"]["main"])
    assert saved != main and files(main) == original
    assert files(saved) == data["inputs"]["saved"]
    assert all(files(saved)[name] == original[name] for name in ("mesh.k", "assembly.k"))
    for name, rows in data["groups"].items():
        kwargs = data["operations"]["set-" + name]["arguments"]
        reply = service.query_entities(str(saved), kwargs["selector"])
        assert reply["status"] == "succeeded", reply["error"]
        assert [r["entity_id"] for r in reply["data"]["entities"]] == [v for row in rows for v in row]
    check = service.check_model(str(saved))["data"]
    assert check["ok"] and check["complete"] and not check["errors"]
    assert check["references"]["dangling"] == 0
