"""Recreate the four selector bindings and check 4.13 batch and Macro/Exec observations offline."""

import hashlib
import json
import re
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.native_macros import compile_macro
from ls_prepost_mcp.service import Service

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples/native/macro_pick/mixed"
CORE = SAMPLE.parent / "core.k"
SOURCE = (SAMPLE / "mixed.mac").read_text(encoding="ascii")
RECORD = ROOT / "docs/decisions/evidence/a05-mixed-macro-replay/observations.json"
RAW = RECORD.read_bytes().replace(b"\r\n", b"\n")
OBS = json.loads(RAW)
PARAMS = {"Point": 31, "Skin": 201, "Cell": 106, "Core": 10}
SELECTIONS = {"Point": [31], "Skin": [201], "Cell": [106], "Core": [101, 106]}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(rows):
    return sha(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode("ascii"))


def test_receipts_cover_six_independent_runs():
    assert sha(RAW) == "35f604265fd94161a8e3b1c1a69acf07b21772aea1afcbedfda1f061b70c803f"
    assert not re.search(rb"(?i)pythonwoking|[a-z]:[\\/]|appdata|/temp/", RAW)
    assert OBS["commit"] == "fa95be45cdcd25868549bc2e7f4ec1ce3fc82162"
    assert OBS["file_version"] == "4.13.0.1" and OBS["log_version"] == "4.13.4"
    expected = {(p, m) for p in ("full", "compact") for m in ("host", "batch", "panel")}
    jobs, bundles, processes = [], set(), set()
    for row in OBS["routes"]:
        mode = row["mode"]
        expected.remove((row["profile"], mode))
        assert set(row["query_jobs"]) == PARAMS.keys()
        jobs.extend(row["query_jobs"].values())
        jobs.append(row["preview_job"])
        bundles.add(row["bundle"])
        if mode == "host":
            assert "pid" not in row and "selection" not in row
            assert "domain: Point" in row["rejections"]["domain"]
            assert row["rejections"]["types"].startswith("line 16: genselect requires solid")
            continue
        processes.add(row["pid"])
        assert row["selection"] == OBS["selected"] == SELECTIONS
        if mode == "batch":
            jobs.extend((row["prepared_job"], row["executed_job"]))
            assert row["engine_status"] == "unverified" and row["tool_status"] == "succeeded"
            assert row["transport"] == "compiled_cfile" and row["artifacts"] == 5
            assert "trigger" not in row
        else:
            assert "executed_job" not in row
            assert row["node_delimiters"] == [16, 16]
            assert row["trigger"] == {
                "labels": ["AUnused", "Inspect"], "index": 1, "selected": "Inspect",
                "list_control": 10609, "exec_control": 10615,
                "menu_dispatch": "sent", "exec_dispatch": "sent",
            }
    assert not expected and len(jobs) == len(set(jobs)) == 34
    assert len(bundles) == 6 and len(processes) == 4
    assert sum(row["files"] for row in OBS["routes"]) == 342


def test_both_native_transports_preserve_the_order_and_check_each_selection():
    assert sha(SOURCE.encode()) == OBS["source"]
    compiled, bound, info = compile_macro(SOURCE, PARAMS, "Inspect", bound_picks=PARAMS)
    assert info["parameters"] == OBS["parameters"] == PARAMS
    assert info["pick_domains"] == OBS["domains"] == {
        "Point": "node", "Skin": "element", "Cell": "element", "Core": "part",
    }
    assert info["available_macros"] == ["AUnused", "Inspect"]
    assert (info["first_line"], info["last_line"]) == (5, 23)
    assert sha(compiled.encode()) == OBS["compiled"] and sha(bound.encode()) == OBS["bound"]
    assert 'save keyword "wrong.k"' in SOURCE and "wrong.k" not in compiled and "wrong.k" not in bound
    both = SOURCE[:SOURCE.index("*macro begin Inspect")] + bound
    for row in OBS["routes"]:
        if row["mode"] == "panel":
            assert row["panel_before_receipt"] == sha(both.encode()) != row["panel_source"]
    commands = compiled.splitlines()
    assert OBS["batch_commands"] == [
        "new", 'open keyword "input_data"', *commands, 'runscript "selection.scl"',
        'runscript "complete.scl"', "exit",
    ]
    # The 4.13 panel trace echoed each declaration twice and retained two suffixes.
    panel = commands[:4] + commands
    panel = [line.replace("add shell 201", "add shell 201(e)").replace("add part 10", "add part 10(p)")
             for line in panel]
    assert OBS["panel_commands"] == panel
    for i, (name, ids) in enumerate(SELECTIONS.items()):
        script = name.lower() + ".scl"
        assert commands[7 + 4 * i] == f'runscript "{script}"'
        marker = (SAMPLE / script).read_text(encoding="ascii")
        assert sha(marker.encode()) == OBS["markers"][script]
        assert 'SCLGetDataCenterIntArray("selection_ids",' in marker
        assert f'fopen("{name.lower()}.txt","w")' in marker
        expected = "".join(f"{n}\r\n" for n in (len(ids), *ids))
        assert sha(expected.encode()) == OBS["readbacks"][name]


def test_mesh_includes_a_shared_node_and_excludes_the_neighbour_from_the_part_pick():
    text = CORE.read_text(encoding="ascii")
    assert sha(text.replace("\n", "\r\n").encode()) == OBS["model"]
    mesh = OBS["mesh"]
    nodes = []
    for line in text.split("*NODE\n")[1].split("*", 1)[0].splitlines():
        node, *xyz = line.split(",")
        nodes.append([int(node), list(map(float, xyz))])
    assert len(nodes) == mesh["nodes"] == 16 and fingerprint(sorted(nodes)) == mesh["nodes_sha256"]
    assert dict(nodes)[31] == [0, 0, 2]
    solids = sorted([list(map(int, row.split(","))) for row in
                     text.split("*ELEMENT_SOLID\n")[1].split("*", 1)[0].splitlines()])
    shell = list(map(int, text.split("*ELEMENT_SHELL\n")[1].splitlines()[0].split(",")))
    assert fingerprint(solids) == mesh["family_sha256"]["solid"]
    assert fingerprint([shell]) == mesh["family_sha256"]["shell"]
    assert [r[1] for r in solids if 31 in r[2:]] == [10, 15]
    assert [r[0] for r in solids if r[1] == PARAMS["Core"]] == SELECTIONS["Core"]
    assert shell[:2] == [201, 20] and solids[-1][:2] == [117, 15]
    assert mesh["singleton_sets"] == {"8703": [106]} and "*SET_SOLID_LIST\n8703\n106\n" in text


def test_query_jobs_prepare_the_second_block_and_reject_bad_bindings(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    service = Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,)))
    model = tmp_path / "model.k"
    model.write_bytes(CORE.read_bytes())
    selectors = json.loads((SAMPLE / "selectors.json").read_text(encoding="ascii"))
    queries, dependencies, outputs = {}, [], []
    for name, value in PARAMS.items():
        query = service.query_entities(str(model), selectors[name], source_kind="keyword")
        assert query["status"] == "succeeded"
        entity, = query["data"]["entities"]
        assert entity["entity_id"] == value
        if name == "Point":
            assert entity["part_ids"] == [10, 15]
        queries[name] = query["job_id"]
        script = tmp_path / (name.lower() + ".scl")
        script.write_bytes((SAMPLE / script.name).read_text(encoding="ascii").encode())
        dependencies.append(dict(path=str(script), name=script.name, sha256=OBS["markers"][script.name]))
        outputs.append(dict(name=name.lower() + ".txt", kind="text"))
    outputs.append(dict(name="mixed.k", kind="keyword"))
    args = dict(language="macro", code=SOURCE, macro_name="Inspect", dependencies=dependencies,
                expected_counts=dict(nodes=16, elements=4, states=1), outputs=outputs)
    preview = service.prepare_native_program(**args, macro_pick_jobs=queries)
    assert preview["status"] == "prepared"
    data = preview["data"]
    assert data["source_sha256"] == OBS["compiled"]
    assert data["native_macro"]["source_text_sha256"] == OBS["source"]
    assert data["macro_pick_binding"]["picks"] == {
        k: dict(job_id=queries[k], entity_type=selectors[k]["entity_type"], entity_id=v)
        for k, v in PARAMS.items()
    }
    with pytest.raises(ValueError, match="domain: Point"):
        service.prepare_native_program(**args, macro_pick_jobs=dict(queries, Point=queries["Core"]))
    with pytest.raises(ValueError, match="line 16: genselect requires solid"):
        service.prepare_native_program(**args, macro_pick_jobs=dict(queries, Cell=queries["Skin"]))
