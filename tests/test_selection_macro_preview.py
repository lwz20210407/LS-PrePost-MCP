"""No execution API is involved. A05 sees only a verified, stable reference user ID."""

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from examples.workflows import selection_macro_preview as preview


@pytest.fixture
def saved():
    return dict(state=3, time=1.25, reference_ids=[11], deformed_ids=[11], entered=[], left=[],
                selector=dict(entity_type="node", predicate=dict(kind="ids", ids=[11])), units="as_stored")


def test_stable_node(saved):
    selector, uid = preview.unique_node(saved, 3, 1.25)
    assert uid == 11 and selector.state is None and selector.configuration == "reference"


@pytest.mark.parametrize("change", [
    {"state": 4}, {"state": 3.0}, {"time": 1.25000000000001}, {"units": "s"},
    {"reference_ids": []}, {"reference_ids": [11, 12]}, {"deformed_ids": []},
    {"deformed_ids": [11, 12]}, {"deformed_ids": [15]}, {"left": [11]}, {"entered": [12]},
    {"deformed_ids": [True], "reference_ids": [True]},
    {"selector": dict(entity_type="shell", predicate=dict(kind="ids", ids=[11]))},
    {"selector": dict(entity_type="node", predicate=dict(kind="ids", ids=[11]),
                      configuration="deformed", state=3)},
])
def test_reject_before_preparing_a05(tmp_path, saved, change, monkeypatch):
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    model, plot, macro, report = (tmp_path / n for n in ("model.k", "d3plot", "pick.mac", "summary.json"))
    for path in (model, plot, macro):
        path.touch()
    report.write_text(json.dumps({**saved, **change}), encoding="utf8")
    call = AsyncMock()
    monkeypatch.setattr(preview.replay, "run", call)
    with pytest.raises(ValueError):
        asyncio.run(preview.run(model, plot, report, macro, "pick_node", 3, 1.25, tmp_path / "out"))
    call.assert_not_called()
    assert not (tmp_path / "out").exists()


def test_reject_replaced_keyword_before_accessing_binary(tmp_path, saved, monkeypatch):
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    model, plot, macro, report = (tmp_path / n for n in ("input.k", "d3plot", "pick.mac", "summary.json"))
    for path in (model, plot, macro):
        path.touch()
    saved.update(model_sha256=preview.digest(model), keyword_files={model.name: preview.digest(model)})
    report.write_text(json.dumps(saved), encoding="utf8")
    model.write_text("*KEYWORD\n*END\n", encoding="ascii")
    with pytest.raises(ValueError, match="same single keyword"):
        asyncio.run(preview.run(model, plot, report, macro, "pick_node", 3, 1.25, tmp_path / "out"))


def test_disallow_non_job_receipt(tmp_path):
    with pytest.raises(ValueError, match="Invalid G03 job"):
        preview.read_receipt(tmp_path, {"job_id": "../another-job"}, "query_entities", {})


def test_hat_preview_public_evidence():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    doc = root / "docs/decisions/evidence/a05-state-preview/evidence.json"
    result = json.loads(doc.read_bytes())
    item = result["binding"]
    assert result["projection"]["geometry_sha256"] == item["model_sha256"]
    assert result["projection"]["source_sha256"] != item["model_sha256"]
    assert item["node_id"] == 1001466 and item["state"] == 3
    # The recorded run used the LF checkout. Live previews still hash the exact input bytes.
    macro = root / "examples/native/macro_pick/pick.mac"
    assert item["source_sha256"] == preview.replay.sha(macro.read_bytes().replace(b"\r\n", b"\n"))
    xyz = item["coordinates"]
    assert xyz["deformed"][2] - xyz["reference"][2] == item["history"]["value"]
    assert result["profiles"] == ["compact", "full"] and result["status"] == "prepared"
    assert result["actions_per_profile"] == ["prepare_native_program"] * 2 + ["query_entities"]
    assert len(result["rejected"]) == 11
