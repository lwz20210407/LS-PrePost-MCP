"""P06 correction must validate the host deck before publishing geometry-only success."""

import hashlib
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.test_explicit_contact_correction import MOVE, penetration


def _invalid(raw, kind):
    lines = raw.splitlines(keepends=True)
    if kind == "inversion":
        row = next(i for i, s in enumerate(lines) if s.startswith(b"*ELEMENT_SOLID")) + 1
        while lines[row].startswith(b"$"):
            row += 1
        original = lines[row]
        assert len(original.rstrip()) == 80
        lines[row] = original[:16] + original[48:80] + original[16:48] + original[80:]
    elif kind == "offset":
        row = next(i for i, s in enumerate(lines) if b"sfsa" in s.lower()) + 1
        original = lines[row]
        lines[row] = original[:20] + b"       2.0" + original[30:]
    else:
        keyword = b"*UNSUPPORTED_CONTACT_FIX_TEST\n1" if kind == "unknown" else (
            b"*CONSTRAINED_JOINT_SPHERICAL\n1,101"
        )
        return raw.replace(b"*END", keyword + b"\n*END")
    return b"".join(lines)


@pytest.mark.parametrize("kind", ("inversion", "unknown", "offset", "joint"))
def test_correction_rejects_unverified_initial_model_before_edit(tmp_path, monkeypatch, kind):
    path = penetration(tmp_path / "fixture")
    raw = _invalid(path.read_bytes(), kind)
    source = tmp_path / "case.k"
    source.write_bytes(raw)
    service = Service(Settings(tmp_path))
    edits = []
    original = service._edit

    def track(*args, **kwargs):
        edits.append(True)
        return original(*args, **kwargs)

    monkeypatch.setattr(service, "_edit", track)
    result = service.mesh_ops(str(source), [MOVE])
    assert result["status"] == "failed" and result["error"]["type"] == "ValueError"
    assert not edits and not result["artifacts"] and "main" not in result["data"]
    assert "remaining_penetration" not in result["data"] and source.read_bytes() == raw
    if "backup" in result["data"]:
        assert Path(result["data"]["backup"]).read_bytes() == raw


@pytest.mark.parametrize("problem", ("errors", "unchecked", "quality", "references"))
def test_correction_rechecks_after_translation_without_claiming_success(tmp_path, monkeypatch, problem):
    source = penetration(tmp_path / "fixture")
    raw = source.read_bytes()
    service = Service(Settings(tmp_path))
    check = service.check_model
    visited = []

    def observe(path, **kwargs):
        reply = check(path, **kwargs)
        visited.append(Path(path))
        if Path(path).name == "after.k":
            data = reply["data"]
            if problem == "errors":
                data["errors"].append({"kind": "inverted_or_degenerate_hexahedra", "ids": [1]})
            elif problem == "unchecked":
                data["unchecked"].append("Unknown card")
            elif problem == "quality":
                data["quality"]["quality_coverage"]["complete"] = False
            else:
                data["references"]["unverified_kinds"].append("node")
        return reply

    monkeypatch.setattr(service, "check_model", observe)
    result = service.mesh_ops(str(source), [MOVE])
    backup = Path(result["data"]["backup"])
    assert visited == [backup, backup.with_name("after.k")]
    assert backup.name == "before.k" and visited[1].read_bytes() != raw
    assert result["status"] == "failed" and not result["artifacts"]
    assert result["error"]["message"] == "Model contains errors or incomplete mesh or reference checks"
    assert "main" not in result["data"] and "remaining_penetration" not in result["data"]
    assert Path(result["data"]["backup"]).read_bytes() == raw == source.read_bytes()
    assert result["data"]["source_sha256"] == hashlib.sha256(raw).hexdigest()


def test_unrepresentable_translation_reports_precision_and_preserves_input(tmp_path):
    path = penetration(tmp_path / "fixture")
    original = path.read_bytes()
    op = dict(MOVE, translate=[1e-300, 0., 0.], tolerance=0.)
    job = Service(Settings(tmp_path)).mesh_ops(str(path), [op])
    assert job["status"] == "failed" and not job["artifacts"]
    assert "precision" in job["error"]["message"]
    assert path.read_bytes() == original and "main" not in job["data"]
