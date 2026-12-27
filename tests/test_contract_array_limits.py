"""Array bounds in published contracts must agree with runtime validation."""

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from ls_prepost_mcp.core.contracts import FieldSpec, ModelRef, Selector, StateIndices


def test_nested_and_standalone_arrays_use_json_schema_item_limits():
    schema = Selector.model_json_schema()
    schemas = schema["$defs"]
    limits = [
        (schemas["BooleanSelection"], "operands", 2, 32),
        (schemas["FeatureAngleSelection"], "part_ids", 1, None),
        (schemas["FeatureAngleSelection"], "seed_shell_ids", 1, 20_000),
        (schemas["SurfaceSelection"], "part_ids", 1, None),
        *((schemas[name], "ids", 1, None) for name in ("IdSelection", "PartSelection", "SetSelection")),
        (ModelRef.model_json_schema(), "files", 1, None),
        (FieldSpec.model_json_schema(), "components", 1, None),
        (StateIndices.model_json_schema(), "indices", 1, None),
    ]
    for model, field, minimum, maximum in limits:
        array = model["properties"][field]
        assert array["type"] == "array"
        assert "minLength" not in array and "maxLength" not in array
        assert (array.get("minItems"), array.get("maxItems")) == (minimum, maximum)
    assert FieldSpec.model_json_schema()["properties"]["components"]["items"]["minLength"] == 1


@pytest.mark.parametrize("predicate", [
    dict(kind="ids", ids=[]), dict(kind="sets", set_type="shell", ids=[]), dict(kind="parts", ids=[]),
    dict(kind="surface", part_ids=[]),
    dict(kind="feature_angle", part_ids=[], seed_shell_ids=[1], feature_angle_degrees=0),
    dict(kind="feature_angle", part_ids=[1], seed_shell_ids=[], feature_angle_degrees=0),
    dict(kind="boolean", operator="union", operands=[{"kind": "all"}]),
    dict(kind="boolean", operator="union", operands=[{"kind": "all"}] * 33),
])
def test_empty_and_out_of_range_operands_are_rejected_by_both_layers(predicate):
    payload = dict(entity_type="shell", predicate=predicate)
    assert not Draft202012Validator(Selector.model_json_schema()).is_valid(payload)
    with pytest.raises(ValidationError):
        Selector.model_validate(payload)


def test_shell_seed_limit_and_list_freezing_match_in_both_layers():
    validator = Draft202012Validator(Selector.model_json_schema())
    seeds = list(range(1, 20_001))
    predicate = dict(kind="feature_angle", part_ids=[1], seed_shell_ids=seeds, feature_angle_degrees=45)
    payload = dict(entity_type="shell", predicate=predicate)
    validator.validate(payload)
    selected = Selector.model_validate(payload)
    assert selected.predicate.part_ids == (1,) and selected.predicate.seed_shell_ids == tuple(seeds)
    seeds.append(20_001)
    assert len(selected.predicate.seed_shell_ids) == 20_000
    assert not validator.is_valid(payload)
    with pytest.raises(ValidationError):
        Selector.model_validate(payload)
