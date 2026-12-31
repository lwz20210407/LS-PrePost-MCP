"""I01/I03/P11. Run explicitly with a real headless LS-PrePost installation."""
import hashlib
import json
import os
import struct
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.engine.environment import locate_config
from ls_prepost_mcp.native.versions import profile
from ls_prepost_mcp.service import Service
from tests.test_transform_roundtrip import plate_model


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def expected_topology():
    # Independent oracle in the native registry order of this two-instance fixture.
    parts, connectivity, nodes = hashlib.sha256(), hashlib.sha256(), hashlib.sha256()
    connectivity.update(b"shell" + struct.pack("!q", 2))
    for pid, eid, first in [(301, 201, 101), (601, 401, 201)]:
        parts.update(struct.pack("!3q", pid, 1, eid))
        ids = struct.pack("!4q", *range(first, first + 4))
        nodes.update(ids)
        connectivity.update(struct.pack("!2q", eid, 4) + ids)
    for label in (b"solid", b"beam"):
        connectivity.update(label + struct.pack("!q", 0))
    return dict(part_membership=parts.hexdigest(), node_ids=nodes.hexdigest(), connectivity=connectivity.hexdigest())


@pytest.mark.native
@pytest.mark.parametrize("fixed", [False, True], ids=["free", "fixed"])
def test_transform_native_read_save_reopen(pytestconfig, record_property, fixed):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Requires an explicitly selected native installation")
    path = pytestconfig.getoption("--native-executable")
    if not path:
        pytest.fail("Set --native-executable")
    executable = Path(path)
    config = locate_config(executable, os.environ)
    assert config is not None
    config_sha = sha(config)
    root = pytestconfig._native_root / ("fixed" if fixed else "free")
    root.mkdir()
    source = plate_model(root / "model", fixed=fixed)
    original = {p.name: sha(p) for p in source.parent.iterdir()}
    service = Service(Settings(root / "work", executable, (root,), timeout=90))
    expected = {101: (10, -2, 3), 102: (11, -2, 3), 103: (11, -1, 3), 104: (10, -1, 3),
                201: (0, 0, 0), 202: (0, 1, 0), 203: (-1, 1, 0), 204: (-1, 0, 0)}
    evidence = root / "verified.json"
    record_property("evidence", str(evidence))
    proof = dict(status="failed", executable_sha256=sha(executable), installation=profile(executable),
                 source_sha256=original, jobs=[], rows={})
    try:
        result = service.save_model(str(source), expected_counts={"nodes": 8, "elements": 2},
                                    expected_part_ids=[301, 601])
        proof["save"] = result["data"]
        assert result["status"] == "succeeded", result.get("error")
        assert any(check["name"] == "native_transform_geometry" for check in result["checks"])
        output = Path(result["data"]["main"])
        assert {p.name: sha(p) for p in output.parent.iterdir()} == original
        for phase, model in (("before_save", source), ("after_reopen", output)):
            obs = result["data"]["observations"][phase]
            proof["jobs"].append(obs["job_id"])
            assert obs["part_ids"] == [301, 601]
            assert expected_topology().items() <= obs["mesh_digest"].items()
            if phase == "after_reopen":
                assert obs["input_open"]["normalized"] is False
                assert Path(obs["input_open"]["resolved_main"]).resolve() == output.resolve()
            query = service.list_nodes(str(model))
            assert query["status"] == "succeeded", query.get("error")
            proof["jobs"].append(query["job_id"])
            rows = query["data"]["rows"]
            proof["rows"][phase] = rows
            assert len(rows) == 8 and {r[0] for r in rows} == set(expected)
            for uid, *xyz in rows:
                assert xyz == pytest.approx(expected[uid], abs=1e-6)
        for job in proof["jobs"]:
            process = service.jobs.get(job)["process"]
            assert not process["graphics"] and "-nographics" in process["argv"]
            assert process["returncode"] == 0 and not process["timed_out"]
        proof["status"] = "succeeded"
    finally:
        proof["originals_unchanged"] = {p.name: sha(p) for p in source.parent.iterdir()} == original
        proof["config_unchanged"] = sha(config) == config_sha
        if not proof["originals_unchanged"] or not proof["config_unchanged"]:
            proof["status"] = "failed"
        evidence.write_text(json.dumps(proof, indent=2), encoding="utf8")
        assert proof["originals_unchanged"] and proof["config_unchanged"]


@pytest.mark.native
def test_transform_rejects_duplicate_section_despite_matching_counts(pytestconfig):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Requires an explicitly selected native installation")
    path = pytestconfig.getoption("--native-executable")
    if not path:
        pytest.fail("Set --native-executable")
    root = pytestconfig._native_root / "duplicate-section"
    root.mkdir()
    source = plate_model(root / "model")
    # Remove the two section ID offsets only. Nodes, shells and Part IDs still match.
    source.write_bytes(source.read_bytes().replace(b"\n600\n", b"\n0\n").replace(b"\n1200\n", b"\n0\n"))
    original = {p.name: sha(p) for p in source.parent.iterdir()}
    service = Service(Settings(root / "work", Path(path), (root,), timeout=90))
    result = service.save_model(str(source), expected_counts={"nodes": 8, "elements": 2},
                                expected_part_ids=[301, 601])
    (root / "rejected.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    assert result["status"] == "failed" and not result["artifacts"]
    assert "duplicate" in result["error"]["message"].lower(), result["error"]
    assert "section" in result["error"]["message"].lower()
    assert {p.name: sha(p) for p in source.parent.iterdir()} == original


@pytest.mark.native
@pytest.mark.parametrize("variant", ["ordinary", "transform"])
def test_owned_include_through_corpus_runner(pytestconfig, variant):
    """Exercise the actual I04 verdict on our own inputs, outside the registered corpus."""
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Select a real LS-PrePost installation explicitly")
    path = pytestconfig.getoption("--native-executable")
    if not path:
        pytest.fail("Set --native-executable")
    from tests import test_public_corpus_native as runner
    from tools.public_corpus_manifest import verify_case_inputs
    from tools.public_corpus_preflight import input_tree

    root = pytestconfig._native_root / ("owned-" + variant)
    root.mkdir()
    source = plate_model(root / "input")
    if variant == "ordinary":
        source.write_bytes(b"*KEYWORD\n*INCLUDE\nplate.k\n*END\n")
    catalog = {p.relative_to(root).as_posix(): dict(sha256=sha(p), size=p.stat().st_size)
               for p in source.parent.iterdir()}
    tree, identities = input_tree(source, [source], keyword=True, allowed_roots=(source.parent,))
    verify_case_inputs(root, catalog, [source], identities)
    service = Service(Settings(root / "work", Path(path), (source.parent,), timeout=90))
    record = dict(input_tree=tree, tree_sha256=tree["tree_sha256"], checks=[], fixture="owned-" + variant)
    try:
        runner.test_public_corpus({"kind": "keyword"}, (service, source, record), None)
        if variant == "transform":
            assert record["native_variant_observation"] == {"nodes": 8}
            assert record["native_variant_process"]["nographics"]
        assert {"save_keyword", "reopen_inventory", "reopened_nodes_0"} <= {
            item["name"] for item in record["checks"] if item["status"] == "succeeded"}
        assert {p.relative_to(root).as_posix(): dict(sha256=sha(p), size=p.stat().st_size)
                for p in source.parent.iterdir()} == catalog
    finally:
        (root / "checks.json").write_text(json.dumps(record, indent=2), encoding="utf8")
