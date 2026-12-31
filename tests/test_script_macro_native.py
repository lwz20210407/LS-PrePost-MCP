"""A05 opt-in batch checks. Read back actual user IDs, independent of the export contract."""

import hashlib
import json
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service

DATA = Path(__file__).resolve().parents[1] / "examples/native/macro_pick"


@pytest.mark.native
@pytest.mark.parametrize("name,key,kind,uid,selected", [
    ("pick_node", "N1", "node", 79, 79),
    ("pick_shell", "E1", "shell", 103, 103),
    ("shells_of_part", "P1", "part", 7, 103),
])
def test_macro_pick_native(tmp_path, pytestconfig, name, key, kind, uid, selected):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Requires explicit --run-native")
    exe = pytestconfig.getoption("--native-executable")
    if not exe:
        if pytestconfig.getoption("--native-strict"):
            pytest.fail("Provide --native-executable to run the macro pick checks")
        pytest.skip("Set --native-executable")
    pytest.importorskip("ansys.dyna.core")
    service = Service(Settings(tmp_path, Path(exe), allowed_roots=(DATA,), timeout=60))
    model = DATA / "plate.k"
    before = model.read_bytes()
    code = (DATA / "pick.mac").read_text(encoding="utf8")
    selector = (json.loads((DATA / "node.json").read_text()) if kind == "node" else
                dict(entity_type=kind, predicate=dict(kind="ids", ids=[uid])))
    query = service.query_entities(str(model), selector)
    assert query["status"] == "succeeded", query
    result = JobResult.model_validate(service.run_script(
        "macro", code, macro_name=name, macro_pick_jobs={key: query["job_id"]}, model=str(model),
        outputs=[{"name": "picked.k", "kind": "keyword"}], expected_counts={"nodes": 4, "elements": 1},
    ))
    assert result.status == "succeeded", result.error
    assert result.data["native_echo"]["errors"] == []
    assert result.data["selection"] == {"count": 1, "user_ids": [selected]}
    assert result.data["native_macro"]["name"] == name
    assert result.data["macro_pick_binding"]["picks"][key] == dict(
        entity_type=kind, entity_id=uid, job_id=query["job_id"])
    job = service.jobs.get(result.job_id)
    directory = Path(job["job_directory"])
    assert job["process"]["graphics"] is False and "-nographics" in job["process"]["argv"]
    assert job["process"]["configuration"]["source_modified"] is False
    assert (directory / "selection.txt").read_text().split() == ["1", str(selected)]
    assert (directory / "input_data").read_bytes() == model.read_bytes() == before
    output, = result.artifacts
    assert output.verification == "verified" and Path(output.path) == directory / "picked.k"
    assert output.sha256 == hashlib.sha256(Path(output.path).read_bytes()).hexdigest()
    assert "*ELEMENT_SHELL" in Path(output.path).read_text(errors="replace")
