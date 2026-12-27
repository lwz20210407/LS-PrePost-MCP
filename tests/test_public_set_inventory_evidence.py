"""Published P01 declarations. No model downloads or native process needed in CI."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path


def observed():
    base = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/p01-public-declarations"
    raw = (base / "observations.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "d0f617814f30987e1862dea82948387f1328aceb7e78b9bd3519b011e0086f48"
    return json.loads(raw)


def test_public_decks_have_identifiable_inputs_and_distinct_observations():
    data = observed()
    assert [c["commit"][:7] for c in data["captures"]] == ["c40b085", "8ccb9f3"]
    assert data["dataset_versions"] == {"bprm9mpdnb": 1, "zz4k82w7bs": 1}
    models = data["models"]
    assert len(models) == len({m["case"] for m in models}) == 18
    assert sum(len(m["inputs"]) for m in models) == 25
    for model in models:
        assert all(Path(k).name == k and re.fullmatch("[0-9a-f]{64}", v) for k, v in model["inputs"].items())
        assert len(model["elapsed_ms"]) == 2
        for pair in model["elapsed_ms"]:
            assert set(pair) == {"compact", "full"} and min(pair.values()) > 0


def test_funnel_reports_generated_rules_without_claiming_membership():
    model, = [m for m in observed()["models"] if m["dataset"] == "bprm9mpdnb"]
    assert model["keyword_blocks"] == 123
    assert set(model["inputs"]) == {"main_compliant.k", *model["include_tree"]}
    assert Counter(model["include_tree"].values()) == {"*INCLUDE": 5, "*INCLUDE_TRANSFORM": 2}
    assert model["elements"] == {"*ELEMENT_SHELL": 12188, "*ELEMENT_DISCRETE": 16, "*ELEMENT_SOLID": 352500}
    assert [model[k] for k in ("parts", "materials", "sections", "contacts")] == [9, 5, 4, 2]
    assert model["sets_after"] == model["sets_before"] + len(model["added"]) == 26
    added = model["added"]
    assert len({(s["file"], s["line"]) for s in added}) == 8
    assert {s["sid"]: s["members"] for s in added if s["member_form"] == "list"} == dict.fromkeys(
        (43, 44, 53, 54), 4)
    rules = [s for s in added if s["member_form"] == "general"]
    assert {s["sid"] for s in rules if s["members"] is None} == {980, 981, 3355, 2244}
    assert Counter(s["keyword"] for s in rules) == model["unchecked_blocks"] == {
        "*SET_NODE_GENERAL_TITLE": 2, "*SET_SEGMENT_GENERAL": 2}


def test_concrete_decks_cover_each_sensitivity_input_once():
    models = [m for m in observed()["models"] if m["dataset"] == "zz4k82w7bs"]
    entries = {m["archive_entry"] for m in models}
    assert len(entries) == 17 and sum("/14_sensitivity_checks/" in p for p in entries) == 4
    assert all(m["archive_entry"].endswith("/" + m["case"] + "/main.k")
               and m["sets_before"] == m["sets_after"] for m in models)
    assert sum(m["sets_after"] for m in models) == 49
    assert sum(sum(m["elements"].values()) for m in models) == 19532
    assert sum(m["materials"] for m in models) == 33
    assert sum(m["erosion_modifiers"] for m in models) == 12
