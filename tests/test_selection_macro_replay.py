"""State-dependent approvals reject drift before launching the reference replay."""
import json

import pytest

from examples.workflows import selection_macro_replay as guarded


def test_reviewed_bytes_and_profile(tmp_path):
    path = tmp_path / "summary.json"
    item = dict(profile="compact", status="prepared", state_binding={"node_id": 31})
    path.write_bytes(json.dumps(item).encode())
    sha = guarded.digest(path)
    assert guarded.approved(path, sha, "compact") == item["state_binding"]
    with pytest.raises(ValueError, match="profile"):
        guarded.approved(path, sha, "full")
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="SHA-256"):
        guarded.approved(path, sha, "compact")


@pytest.mark.parametrize("field,value", [
    ("macro", "different"), ("source_sha256", "other-source"), ("model_sha256", "other-k"),
    ("bundle_sha256", "other-bundle"), ("entity_id", True), ("selection_kind", "pick_shell"),
    ("expected_selection", [31, 32]), ("entity_id", 32), ("status", "succeeded"),
])
def test_selection_guard_pins_one_bundle_and_one_node(field, value):
    shared = dict(macro="pick_node", source_sha256="source", model_sha256="model", bundle_sha256="bundle")
    binding = dict(shared, node_id=31)
    bundle = dict(shared, entity_id=31, expected_selection=[31], selection_kind="pick_node", status="prepared")
    guarded.confirm(bundle, binding)
    with pytest.raises(ValueError, match="reference pick"):
        guarded.confirm({**bundle, field: value}, binding)


def test_native_reference_selection_readback():
    from pathlib import Path

    folder = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/a05-state-preview"
    runs = json.loads((folder / "verified.json").read_bytes())
    binding = json.loads((folder / "evidence.json").read_bytes())["binding"]
    assert len({row["native_job_id"] for row in runs}) == len(runs) == 4
    assert {row["version"] for row in runs} == {f"4.{n}.0.1" for n in range(10, 14)}
    assert {(row["profile"], row["mode"]) for row in runs} == {
        (p, m) for p in ("compact", "full") for m in ("c", "runc")}
    for row in runs:
        assert row["selection"] == {"count": 1, "user_ids": [binding["node_id"]]}
        assert row["node_count"] == 18446
        assert all(row[k] == binding[k] for k in ("model_sha256", "bundle_sha256", "source_sha256"))
        assert all(len(row[k]) == 64 for k in ("report_sha256", "preview_sha256", "export_sha256"))
