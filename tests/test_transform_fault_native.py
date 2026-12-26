"""P11. Exercise physical drift on a disposable copy between save and raw reopen."""
import json
import shutil
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/native/include_transform"


@pytest.mark.native
@pytest.mark.parametrize("field,name,before,after", [
    ("coordinates", "main.k", b"TRANSL,10.0", b"TRANSL,11.0"),
    ("connectivity", "plate.k", b"1,1,1,2,3,4", b"1,1,1,4,3,2"),
], ids=["translation", "shell-order"])
def test_native_reopen_rejects_equal_counts_with_different_mesh(
    pytestconfig, monkeypatch, field, name, before, after,
):
    if not pytestconfig.getoption("--run-native"):
        pytest.skip("Select a real LS-PrePost batch installation explicitly")
    exe = pytestconfig.getoption("--native-executable")
    if not exe:
        pytest.fail("Set --native-executable")
    root = pytestconfig._native_root / field
    source = root / "source"
    shutil.copytree(EXAMPLE, source)

    def read_tree(folder):
        return {p.name: p.read_bytes() for p in folder.iterdir()}

    original = read_tree(source)
    service = Service(Settings(root / "work", Path(exe), (source,), timeout=90))
    native = service._native

    def inject(action, parameters, model, raw_keyword_tree=False):
        if not raw_keyword_tree:
            return native(action, parameters, model=model)
        target = Path(model).parent / name
        assert target.resolve().is_relative_to((root / "work").resolve())
        # Only the owned copy differs, only while the real second process reads
        # it. Restore bytes before final file checks to isolate the mesh check.
        saved = target.read_bytes()
        assert saved.count(before) == 1
        try:
            target.write_bytes(saved.replace(before, after))
            return native(action, parameters, model=model, raw_keyword_tree=True)
        finally:
            target.write_bytes(saved)

    monkeypatch.setattr(service, "_native", inject)
    result = service.save_model(str(source / "main.k"), expected_counts={"nodes": 8, "elements": 2},
                                expected_part_ids=[301, 601])
    (root / "rejected.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    assert result["status"] == "failed" and not result["artifacts"]
    data = result["data"]
    assert [(d["phase"], d["field"]) for d in data["differences"]] == [("after_reopen", field)]
    left, right = (data["observations"][key] for key in ("before_save", "after_reopen"))
    assert left["status"] == right["status"] == "succeeded"
    assert left["counts"] == right["counts"] and left["part_ids"] == right["part_ids"]
    assert right["input_open"]["normalized"] is False
    assert original == read_tree(source) == read_tree(Path(data["main"]).parent)
