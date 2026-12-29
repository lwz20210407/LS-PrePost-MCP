"""An enum rejected by a PyDYNA setter must produce a failed, recoverable edit receipt."""

import json

import pytest

from examples.workflows import fixture_roundtrip, material_bindings
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import KeywordDeck, cards
from ls_prepost_mcp.domain.model.fields import FieldError
from ls_prepost_mcp.service import Service


@pytest.mark.parametrize("error", [Exception("vp must be 0 or 1"), RuntimeError("provider bug")])
def test_field_setter_preserves_original_cause_and_unrelated_errors(monkeypatch, error):
    class Card:
        _cards = ()

        @property
        def vp(self):
            return 0

        @vp.setter
        def vp(self, value):
            raise error

    monkeypatch.setattr(cards, "_pydyna_class", lambda name: (Card, name))
    if type(error) is Exception:
        with pytest.raises(FieldError, match=r"\*MAT_003\.vp: vp must be 0 or 1") as caught:
            cards.card_text("*MAT_003", {"vp": 7.125})
        assert caught.value.__cause__ is error
    else:
        with pytest.raises(RuntimeError) as caught:
            cards.card_text("*MAT_003", {"vp": 7.125})
        assert caught.value is error


@pytest.fixture
def context(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    model = tmp_path / "impact.k"
    model.write_bytes(fixture_roundtrip.fixture())
    return model, Service(Settings(tmp_path))


@pytest.mark.parametrize("family,field,allowed", [
    ("003", "vp", 1.0), ("015", "vp", 1.0), ("015", "rateop", 3.0), ("015", "it", 1.0),
    ("020", "couple", 1.0), ("020", "cmo", -1.0), ("024", "vp", 3.0),
])
def test_rejected_enum_is_a_failed_recipe_job_and_valid_retry_reads_back(context, family, field, allowed):
    model, service = context
    original = model.read_bytes()
    row, = [r for r in service.find_recipe(task_id="P03", channel="keyword", include_candidates=True)
            if r["id"].startswith("model:mat-" + family + "-")]
    params = dict(material_bindings.parameters("mm-t-s"))[row["id"]]
    keyword, key, ident, _ = material_bindings.CARDS[row["id"]]
    params["params"][field] = 7.125
    bad = service.run_recipe(row["reference"], parameters=params, model=str(model))
    assert bad["operation"] == "run_recipe" and bad["status"] == "failed"
    assert bad["error"]["failed_edit"] == bad["data"]["failed_edit"] == 0
    assert keyword + "." + field in bad["error"]["message"]
    assert "must be" in bad["error"]["message"] and bad["data"]["applied_before_failure"] == 0
    assert not bad["artifacts"] and not bad["data"]["recipe"]["native_executed"]
    job = model.parent / "jobs" / bad["job_id"]
    assert not (job / "deck").exists() and model.read_bytes() == original
    assert json.loads((job / "recipe-result.json").read_bytes()) == bad
    manifest = json.loads((job / "job.json").read_bytes())
    assert manifest["action"] == "edit_keywords" and manifest["status"] == "failed"
    assert manifest["result"]["status"] == "failed"
    params["params"][field] = allowed
    ok = service.run_recipe(row["reference"], parameters=params, model=str(model))
    assert ok["status"] == "succeeded" and ok["job_id"] != bad["job_id"]
    deck = KeywordDeck.load(ok["data"]["main"])
    (block, index), = deck.find(keyword, **{key: ident})
    assert deck.get(block, field, row=index).value == allowed and model.read_bytes() == original


def test_multiedit_rejected_enum_does_not_publish_the_preceding_card(context):
    model, service = context
    original = model.read_bytes()
    edits = [
        dict(op="add_material", recipe="elastic", mid=303, units="mm-t-s", params=dict(material_bindings.STEEL)),
        dict(op="add_material", recipe="plastic_kinematic", mid=304, units="mm-t-s",
             params=dict(material_bindings.STEEL, sigy=350, vp=7.125)),
    ]
    bad = service.edit_keywords(str(model), edits)
    assert bad["status"] == "failed" and bad["data"]["failed_edit"] == 1
    assert bad["data"]["applied_before_failure"] == 1
    assert not bad["artifacts"] and model.read_bytes() == original
    job = model.parent / "jobs" / bad["job_id"]
    assert not (job / "deck").exists()
    assert json.loads((job / "job.json").read_bytes())["status"] == "failed"
