"""Check all dense-contact rows, including those beyond the 100-node MCP preview."""
import hashlib
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CAPTURE = ROOT / "docs/decisions/evidence/p06-dense-correction/observations.json"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def dense_input():
    lines = ["*KEYWORD", "*TITLE", "Two offset solid grids with fixed initial depth",
             "$ mm, tonne, s, N, MPa", "*PART", "Outer plate", "461,21,33", "*PART",
             "Inset pad", "902,21,33", "*SECTION_SOLID", "21,1", "*MAT_ELASTIC", "33,7.85e-9,210000.,0.3", "*NODE"]
    solids = []
    for pid, base, step, width, xy, z in ((461, 8001, 7, 13, 0., -1.), (902, 29001, 11, 12, .5, -.125)):
        span = width * width
        for k in (0, 1):
            for j in range(width):
                for i in range(width):
                    uid = base + step * (i + width*j + span*k)
                    lines.append(f"{uid:8d}{xy+i:16.9f}{xy+j:16.9f}{z+k:16.9f}")
                    if k == 0 and i+1 < width and j+1 < width:
                        offsets = (0, 1, width+1, width)
                        nodes = [uid + step*(offset+layer) for layer in (0, span) for offset in offsets]
                        solids.append([4000 + 5*len(solids), pid, *nodes])
    lines.append("*ELEMENT_SOLID")
    lines.extend("".join(f"{x:8d}" for x in row) for row in solids)
    lines.extend(["*CONTACT_AUTOMATIC_SURFACE_TO_SURFACE_ID", "        25Overlap dense", "902,461,3,3,0,0,0,0",
                  "0.20,0.14,0,0,0,0,0,1e20", "1,1,0,0,1,1,1,1", "*END"])
    return ("\n".join(lines) + "\n").encode("ascii")


def read():
    raw = CAPTURE.read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == "5199c9e171a9456b27e08bc585c49519502af3729ad339e144302a5ca2a2f8e3"
    return json.loads(raw)


def test_full_vectors_and_independent_native_exports_match():
    data = read()
    assert data["head"] == "648be4db083f78f8b7304190093100e4593787ae" and data["solver_executed"] is False
    assert data["snapshot"] == "4cd698456e62e7d08a9dc6a5798407cd0c23349a9f89732956d5642c51e00e47"
    assert data["initial_assertion"] == dict(condition="printed depth equals analytic overlap",
                                             expected=.125, observed=.12499, verdict="failed", source_build="4.13.0.1")
    # Inset nodes on the bottom layer and interior nodes of the outer top layer.
    a = {29001+11*i for i in range(144)}
    b = {8001+7*(169+13*j+i) for j in range(1, 12) for i in range(1, 12)}
    table = data["vectors"]
    assert len(table) == len(a | b) == 265 and {r["node"] for r in table} == a | b
    dump = []
    for row in table:
        x, y, z = row["vector"]
        assert x == y == 0. and abs(z) == row["depth"] == .12499
        assert (row["side"], z) == (("A", -.12499) if row["node"] in a else ("B", .12499))
        dump.append(f"{row['node']:10d}{x:16.6f}{y:16.6f}{z:16.6f}\r\n")
    assert {(r["version"], r["profile"]) for r in data["runs"]} == {("4.13.0.1", "full"), ("4.14.0.1", "compact")}
    ids = []
    for run in data["runs"]:
        before, after = (run["stages"][key] for key in ("before", "after"))
        assert before["deck"] == sha(dense_input()) != after["deck"]
        assert before["control"]["dump"] == before["dump"] == sha("".join(dump).encode("ascii"))
        assert before["geometric_depth"] == .125 and before["native_depth"] == .12499
        assert not before["exact_depth_match"] and before["delta"] == .125-.12499
        assert before["native_count"] == 265 and after["native_count"] == 0
        assert [r["phase"] for r in run["jobs"]] == ["before", "before", "after"]
        ids.extend([run["job"], before["control"]["job"], *(r["job"] for r in run["jobs"])])
        assert (run["nodes"], run["solids"], run["moved"]) == (626, 265, 288)
        for key, count, total in (("a_to_b", 144, 288), ("b_to_a", 121, 338)):
            assert before["directions"][key] == dict(count=count, searched=total, total=total, outside=0, max_depth=.125)
            assert after["directions"][key] == dict(count=0, searched=total, total=total, outside=0, max_depth=0.)
    assert len(set(ids)) == len(ids) == 10 and all(re.fullmatch("[a-f0-9]{32}", i) for i in ids)


def test_host_reproduces_verified_copy_and_keeps_original(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    from ls_prepost_mcp.config import Settings
    from ls_prepost_mcp.service import Service

    original = tmp_path / "pad.k"
    original.write_bytes(dense_input())
    request = dict(op="correct_contact", part_id=902, translate=[0., 0., .25], tolerance=1e-10)
    result = Service(Settings(tmp_path)).mesh_ops(str(original), [request])
    assert result["status"] == "succeeded", result["error"]
    d = result["data"]
    assert d["remaining_penetration"] is False and d["moved_nodes"] == 288 and d["max_coordinate_error"] == 0.
    assert original.read_bytes() == Path(d["backup"]).read_bytes() == dense_input()
    for run in read()["runs"]:
        assert run["request"] == dict(request, native_contact=True)
        assert sha(Path(d["main"]).read_bytes()) == run["stages"]["after"]["deck"]
        for phase in ("before", "after"):
            assert d[phase]["directions"] == run["stages"][phase]["directions"]
