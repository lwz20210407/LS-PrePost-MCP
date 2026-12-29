"""Reproduce the review cases over both MCP profiles and compare each written byte with D74."""
import asyncio
import hashlib
import json
import re
from pathlib import Path

import pytest

from examples.workflows.engineering_request import call, connect
from tests.material_contract_history import HERE, control_route, digest

FILE = HERE / "stdio-d74.json"
DATA = json.loads(FILE.read_bytes())
CASES = DATA["inputs"]
CHECKS = ["edits_applied", "no_new_dangling_references", "saved_deck_reloads"]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def inputs():
    """Synthetic cases are reproduced inline. Bolt A is independently bound to its published digest."""
    child = b"$ preceding line\r\n*MAT_ELASTIC\r\n" + b"".join(
        s.rjust(20) for s in b"1 1 1 0.3".split()
    ) + b"\r\n$ trailing comment\r\n"
    part = (b"*PART\none\n1,1,1\n$ preserve this comment\ntwo\n2,1,1\n*NODE\n11,0,0,0\n37,1,1,1\n"
            b"*ELEMENT_BEAM\n3,1,11,37\n*SECTION_BEAM\n1,1\n1,1,1,1\n*MAT_ELASTIC\n1,1,1,.3\n")
    contact = (b"*PART_CONTACT\nbracket\n17,32,48\n0.2,0.1,0,0,0,0,0,0\n*SECTION_SOLID\n32,1\n"
               b"*MAT_ELASTIC\n48,1,1,.3\n*MAT_ELASTIC\n61,1,1,.3\n")
    parameter = b"*PARAMETER_EXPRESSION\nR third   1.0/3.0\n*CONTROL_TERMINATION\n    &third\n"
    long_parameter = f"{'R rate':20}{2.5:20}{'I nsteps':20}{22:20}".encode()
    entries = {
        "bom-first": b"\xef\xbb\xbf*MAT_ELASTIC\r\n1,1,1,0.3\r\n$ x\x80\r\n*END\r\n",
        "long-parameter": b"*KEYWORD LONG=Y\r\n*PARAMETER\r\n" + long_parameter + b"\r\n*END\r\n",
        "free-width": b"*MAT_ELASTIC\n1,1,1,0.3\n",
        "part-contact": contact,
        "duplicate-part": b"*PART\nbody\n17,32,48\n" + contact,
        **dict.fromkeys(("third", "third-changed", "third-invalid"), parameter),
        **dict.fromkeys(("boolean-mid", "curve-zero", "hourglass-card", "hourglass-text", "mat098"), b""),
        **dict.fromkeys(("part-1", "part-2", "part-mid-empty", "part-mid-zero", "part-secid-empty", "part-secid-zero"), part),
    }
    files = {name: {"main.k": raw if raw.endswith(b"*END\r\n") else b"*KEYWORD\n" + raw + b"*END\n"}
             for name, raw in entries.items()}
    for name in ("long-child", "wrong-anchor"):
        files[name] = {"main.k": b"*KEYWORD LONG=Y\r\n*INCLUDE\r\nchild.k\r\n*END\r\n", "child.k": child}
    return files


def test_stdio_is_bound_to_the_reviewed_checkout_and_each_actual_request():
    assert digest(FILE) == "dba2e2ff6899ec1ba3905f11e5209e5f68b86927d1fabc8640d4257684223b54"
    route = control_route()
    assert all(DATA[k] == route[k] for k in ("head", "tree", "count", "snapshot"))
    assert DATA["scope"] == ["P02", "P03"] and DATA["transport"] == "stdio" and DATA["unchanged"]
    assert DATA["dirty"] is DATA["native"] is DATA["solver"] is DATA["acceptance_changed"] is False
    assert set(DATA["profiles"]) == {"full", "compact"}
    jobs, hashes = set(), set()
    for group in DATA["profiles"].values():
        assert group["records"].keys() == CASES.keys() and len(CASES) == 22
        for name, rec in group["records"].items():
            assert ("job" in rec) == ("manifest" in rec) == (name != "third")
            if "job" in rec:
                assert re.fullmatch("[a-f0-9]{32}", rec["job"]) and rec["job"] not in jobs
                jobs.add(rec["job"])
            for field in rec.keys() - {"job"}:
                assert re.fullmatch("[a-f0-9]{64}", rec[field]) and rec[field] not in hashes
                hashes.add(rec[field])
    assert len(jobs) == 42 and len(hashes) == 130
    assert sum(case["status"] == "failed" for case in CASES.values()) == 13
    assert CASES.keys() == inputs().keys() | {"bolt-parameter"}
    bolt = CASES["bolt-parameter"]
    assert bolt["input"] == json.loads((HERE.parent / "p02-five-builds/evidence.json").read_bytes())["source"]
    assert bolt["arguments"] == dict(edits=[dict(op="delete", keyword="*PARAMETER")])
    assert bolt["status"] == "failed" and bolt["diagnostic"] == "Undefined parameter 'tend' in 'TEnd/100.0'"
    for name, files in inputs().items():
        assert CASES[name]["input"] == {key: sha(raw) for key, raw in files.items()}


def test_field_width_and_insertion_location_have_independent_byte_oracles():
    data = inputs()
    child = data["long-child"]["child.k"]
    guide = b"$#" + b"mid".rjust(18) + b"".join(word.rjust(20) for word in b"ro e pr da db unused".split())
    row = b"".join(value.rjust(20) for value in b"901 7.8e-09 210000.0 0.3".split())
    card = b"*MAT_ELASTIC\r\n" + guide + b"\r\n" + row + b"\r\n"
    offset = child.index(b"*MAT_ELASTIC")
    target = CASES["long-child"]
    assert target["location"] == dict(file="child.k", line=2, exact=True)
    assert target["output"]["main.k"] == target["input"]["main.k"]
    assert target["output"]["child.k"] == sha(child[:offset] + card + child[offset:])
    bom = data["bom-first"]["main.k"]
    assert CASES["bom-first"]["output"]["main.k"] == sha(bom[:3] + b"*TITLE\r\nsample\r\n" + bom[3:])
    for name, old, new in [
        ("part-2", b"two\n2,1,1\n", b""),
        ("part-contact", b"17,32,48\n", b"17,32,61\n"),
        ("free-width", b"1,1,1,0.3", b"1,1,1.23456789,0.3"),
        ("long-parameter", b"2.5I nsteps", b"3.5I nsteps"),
        ("third-changed", b"1.0/3.0", b"2.0/3.0"),
    ]:
        original = data[name]["main.k"]
        assert original.count(old) == 1 and CASES[name]["output"]["main.k"] == sha(original.replace(old, new))
    assert CASES["free-width"]["location"]["exact"] is False
    assert CASES["third"]["read"] == dict(raw="&third", expression="1.0/3.0", value=1 / 3)


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_synthetic_review_cases_over_stdio(tmp_path, profile):
    pytest.importorskip("ansys.dyna.core")

    async def exercise():
        async with connect(tmp_path, profile) as session:
            for name, files in inputs().items():
                root = tmp_path / name
                root.mkdir()
                for filename, raw in files.items():
                    (root / filename).write_bytes(raw)
                reference = CASES[name]
                operation = "model_info" if name == "third" else "edit_keywords"
                args = dict(reference["arguments"], model=str(root / reference["entry"]))
                reply = await call(session, profile, operation, **args)
                assert reply["status"] == reference["status"], name
                assert {p.name: p.read_bytes() for p in root.iterdir()} == files
                if name == "third":
                    field = reply["data"]["results"][0]["fields"]["endtim"]
                    assert field["raw"] == "&third" and field["value"] == 1 / 3
                    assert field["definition"]["raw"] == "1.0/3.0" and field["definition"]["expression"]
                    assert reply["data"]["read_only"] and not reply["job_id"]
                    continue
                deck = tmp_path / "jobs" / reply["job_id"] / "deck"
                if reply["status"] == "failed":
                    assert reference["diagnostic"] in reply["error"]["message"]
                    assert reply["data"]["applied_before_failure"] == reply["data"]["failed_edit"] == 0
                    assert not reply["artifacts"] and not deck.exists()
                    continue
                assert [c["name"] for c in reply["checks"]] == reference["checks"] == CHECKS
                assert all(c["required"] and c["status"] == "passed" for c in reply["checks"])
                assert Path(reply["data"]["main"]) == deck / "main.k"
                change, = reply["data"]["changes"]
                assert reference["location"] == dict(file=Path(change["file"]).name, line=change["line"], exact=change["exact"])
                assert {p.name: sha(p.read_bytes()) for p in deck.iterdir()} == reference["output"]
                if name == "mat098":
                    row = (deck / "main.k").read_bytes().splitlines()[-2]
                    assert row == b"".join(v.rjust(10) for v in b"350.0 275.0 0.36 0.022 1e+17".split())
        assert not list(tmp_path.rglob("engine-result.json"))

    asyncio.run(exercise())
