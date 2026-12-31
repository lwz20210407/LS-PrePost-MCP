"""Exercise the writer and native preflight together with non-ordinal contact IDs."""
from pathlib import Path

import pytest

from examples.workflows.contact_readback import contact
from examples.workflows.fixture_roundtrip import fixture
from ls_prepost_mcp.automation import contact_check as cc
from ls_prepost_mcp.automation.native_contact_audit import _request
from ls_prepost_mcp.automation.recipes import ROOT, load_recipe
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.script_parameters import render_cfile
from ls_prepost_mcp.jobs import fingerprint
from ls_prepost_mcp.service import Service


@pytest.fixture(scope="module")
def sources(tmp_path_factory):
    pytest.importorskip("ansys.dyna.core")
    root = tmp_path_factory.mktemp("identified-contact")
    path = root / "model.k"
    path.write_bytes(fixture())
    service = Service(Settings(root))
    rows = {}
    for key in ("parts", "nodes", "eroding"):
        edit = contact("nodes" if key == "nodes" else "surface")
        if key == "eroding":
            edit["recipe"] = "eroding_surface_to_surface"
            edit["params"]["erosop"] = 1
        if key == "nodes":
            edit["a"] = {"node_set": 31}
            from examples.workflows.contact_readback import NODES
            steps = [dict(op="create_set", kind="node", sid=31, ids=NODES)]
        else:
            steps = []
        edit.update(cid=17, title="Side A to B")
        result = service.create_entities(str(path), [*steps, edit])
        assert result["status"] == "succeeded", result["error"]
        rows[key] = Path(result["data"]["main"]).read_bytes()
    return rows


def preflight(path, kind):
    service = Service(Settings(path.parent))
    recipe, values = _request(service, path, fingerprint(path))
    assert recipe == "contact_check_" + kind
    _, program, *_ = load_recipe(ROOT / recipe / "recipe.yaml")
    return cc.prepare(service, recipe, str(path), values, render_cfile(program, values))


@pytest.mark.parametrize("kind", ["parts", "nodes", "eroding"])
@pytest.mark.parametrize("suffix", [b"_ID", b"_TITLE"])
def test_named_contact_routes_by_actual_side_ids_and_retains_card_name(tmp_path, sources, kind, suffix):
    path = tmp_path / "named.k"
    raw = sources[kind].replace(b"_ID\n", suffix + b"\n")
    assert suffix + b"\n" in raw
    path.write_bytes(raw)
    plan = preflight(path, kind)
    assert plan.keyword == cc.FAMILIES["contact_check_" + kind].keyword + suffix.decode()
    assert plan.contact_id == 17 and plan.host["complete"]
    assert (plan.erosop == 1) == (kind == "eroding")
    assert plan.commands[-1].startswith("inipene check contact " + ("31 1 4 3 " if kind == "nodes" else "2 1 3 3 "))
    proof = cc._summary(plan, [dict(file_version="host-only", count=0, max_depth=0)], [])
    assert proof["contact_index_1based"] == 1 and proof["contact_id"] == 17
    assert proof["keyword"] == plan.keyword
    assert proof.get("erosop") == plan.erosop
    if kind != "nodes":
        master = min(plan.master)
        assert cc.parse_vectors(f"{master} 0.000000 0.000000 0.100000", plan, 1, .1)[0]["side"] == "B"
    assert path.read_bytes() == raw


@pytest.mark.parametrize("original,replacement", [
    (b"        17Side", b"         0Side"),
    (b"        17Side", b"        -2Side"),
    (b"_ID\n", b"_ID_TITLE\n"),
    (b"                   1\n", b"                   2\n"),
    (b"                   1\n", b"         1         1\n"),
    (b"                   1\n", b"                   1         1\n"),
    (b"                   1\n", b"                   1\n         0\n"),
])
def test_id_or_eroding_option_is_never_silently_dropped(tmp_path, sources, original, replacement):
    raw = sources["eroding"]
    assert original in raw
    path = tmp_path / "invalid.k"
    path.write_bytes(raw.replace(original, replacement))
    with pytest.raises((ValueError, KeyError)):
        preflight(path, "eroding")
