"""P09 plain INCLUDE expansion. Preserve every original and reject uncertain boundaries."""

import hashlib
import json
from pathlib import Path

import pytest

from ls_prepost_mcp.automation import include_audit
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service
from tests.test_model_audit_recipe import LIMITS, mixed
from tests.test_p09_1_check_model_audit import _fake_keyword_script

OPTIONS = dict(native_keyword_check=True, native_include_snapshot=True)


def assembly(folder, dirty=False):
    expected = mixed(0. if dirty else None)
    before, marker, rest = expected.partition(b"*NODE\n")
    assert marker and rest.endswith(b"*END\n")
    main = folder / "assembly.k"
    main.write_bytes(before + b"*INCLUDE\nblock.k\n*END\n")
    block = folder / "block.k"
    block.write_bytes(b"*KEYWORD\r\n*INCLUDE\r\nmesh.k\r\n*END\r\n")
    mesh = folder / "mesh.k"
    mesh.write_bytes(marker + rest.removesuffix(b"*END\n"))
    return main, expected, {p: p.read_bytes() for p in (main, block, mesh)}


@pytest.mark.parametrize("dirty", [False, True])
def test_three_file_snapshot_bound_to_native_and_host_diagnostics(tmp_path, monkeypatch, dirty):
    pytest.importorskip("ansys.dyna.core")
    main, expected, originals = assembly(tmp_path, dirty)
    service = Service(Settings(tmp_path))
    calls = []

    def native(language, code, **options):
        path = Path(options["model"])
        calls.append(path)
        assert path.is_relative_to(tmp_path / "audit_snapshots") and path.read_bytes() == expected
        return _fake_keyword_script(service, path, report_kind="unused" if dirty else "clean",
                                    counts=dict(nodes=86 if dirty else 85, elements=26, states=1))

    monkeypatch.setattr(service, "run_script", native)
    result = JobResult.model_validate(service.check_model(str(main), thresholds=LIMITS if dirty else None, **OPTIONS))
    assert result.status == "succeeded", result.error
    assert result.check_status == ("failed" if dirty else "passed")
    data = result.data
    assert data["ok"] is (not dirty) and data["complete"] is True
    info = data["assembly"]
    assert info["original"] == str(main) and [Path(info["snapshot"])] == calls
    assert info == json.loads((calls[0].parent / "source.json").read_bytes())
    assert info["snapshot_sha256"] == hashlib.sha256(expected).hexdigest() == data["model_audit"]["model_sha256"]
    assert info["tree_sha256"] == service.settings.native_keyword_report(main)["tree_sha256"]
    assert {Path(item["path"]): item["sha256"] for item in info["files"]} == {
        p: hashlib.sha256(b).hexdigest() for p, b in originals.items()}
    assert all(p.read_bytes() == b for p, b in originals.items())
    if dirty:
        ids = {row["entity_id"] for row in data["model_audit"]["issues"]}
        assert {301, 501, 601, 901} <= ids


@pytest.mark.parametrize("edit", ["snapshot", "main", "member"])
def test_assembly_identity_drift_during_check_invalidates_the_result(tmp_path, monkeypatch, edit):
    pytest.importorskip("ansys.dyna.core")
    main, _, _ = assembly(tmp_path)
    service = Service(Settings(tmp_path))
    reached = []

    def native(language, code, **options):
        path = Path(options["model"])
        output = _fake_keyword_script(service, path, report_kind="clean", counts=dict(nodes=85, elements=26, states=1))
        target = {"snapshot": path, "main": main, "member": tmp_path / "mesh.k"}[edit]
        reached.append(target)
        target.write_bytes(b"$ changed\n" + target.read_bytes())
        return output

    monkeypatch.setattr(service, "run_script", native)
    result = JobResult.model_validate(service.check_model(str(main), **OPTIONS))
    assert reached and result.status == "failed" and result.data["complete"] is result.data["ok"] is False
    assert not any(a.verification == "verified" for a in result.artifacts)


@pytest.mark.parametrize("params", [
    dict(native_include_snapshot=True), dict(OPTIONS, native_include_snapshot=1),
    dict(OPTIONS, native_contact=True), dict(OPTIONS, include_mesh=False),
    dict(native_keyword_check=True),
])
def test_include_audit_is_explicit_and_requires_mesh(tmp_path, monkeypatch, params):
    main, _, _ = assembly(tmp_path)
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "run_recipe", lambda *a, **k: pytest.fail("Unexpected launch"))
    outcome = service.check_model(str(main), **params)
    assert outcome["status"] == "failed" and not (tmp_path / "audit_snapshots").exists()


@pytest.mark.parametrize("card", [
    b"*INCLUDE\nmissing.k", b"*INCLUDE\nmain.k", b"*INCLUDE\nchild.k\nchild.k",
    b"*INCLUDE\nchild.k\n*INCLUDE\nchild.k", b"*INCLUDE_PATH\n.\n*INCLUDE\nchild.k",
    b"*INCLUDE_TRANSFORM\nchild.k", b"*INCLUDE\n&file", b"*INCLUDE\nchild.k\n*END\n*NODE",
    b"*INCLUDE\nchild.k\n*PARAMETER_LOCAL\nRwidth,2.", b"*INCLUDE\nchild.k\n*KEYWORD",
    b"*INCLUDE\nchild.k\n*END\n1,2,3",
])
def test_ambiguous_or_unhandled_input_never_stages_or_launches(tmp_path, monkeypatch, card):
    main = tmp_path / "main.k"
    main.write_bytes(b"*KEYWORD\n" + card + b"\n*END\n")
    (tmp_path / "child.k").write_bytes(b"*NODE\n1,0,0,0\n")
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "run_recipe", lambda *a, **k: pytest.fail("Unexpected launch"))
    result = service.check_model(str(main), **OPTIONS)
    assert result["status"] == "failed" and not (tmp_path / "audit_snapshots").exists()


def test_verify_all_member_bytes_before_compilation(tmp_path):
    main, _, _ = assembly(tmp_path)
    settings = Settings(tmp_path)
    plan = include_audit._tree(settings, main)
    mesh = tmp_path / "mesh.k"
    mesh.write_bytes(mesh.read_bytes() + b"$")
    with pytest.raises(ValueError, match="changed"):
        include_audit._expand(settings, main, plan)
