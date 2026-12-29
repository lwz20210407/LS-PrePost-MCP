"""G03 direct d3plot selection shared by Q03, Q04 and Q05, with no LS-PrePost."""

import csv
import hashlib
import json

import numpy as np
import pytest

pytest.importorskip("lasso.dyna")

from ls_prepost_mcp.config import Settings  # noqa: E402
from ls_prepost_mcp.core.contracts import Selector  # noqa: E402
from ls_prepost_mcp.domain.results.export import read_field  # noqa: E402
from ls_prepost_mcp.service import Service  # noqa: E402
from tests.test_history_tools import history_model  # noqa: E402, F401


@pytest.fixture
def source(history_model, tmp_path):  # noqa: F811
    return Service(Settings(tmp_path / "work", allowed_roots=(history_model.parent,))), str(history_model)


def shell_selector():
    return dict(entity_type="shell", configuration="deformed", state=3,
                predicate=dict(kind="boolean", operator="difference", operands=[
                    dict(kind="parts", ids=[300, 400]), dict(kind="ids", ids=[101])]))


def test_scoped_extrema_mask_tensor_files_and_history_match_identification(source):
    svc, path = source
    scope = shell_selector()
    chosen = Selector.model_validate(scope)
    ids = [102, 103, 104]
    result = svc.query_entities(path, selector=scope, source_kind="d3plot", state=3, quantity="sxx", units="MPa")
    assert result["status"] == "partial"
    assert [e["entity_id"] for e in result["data"]["entities"]] == ids
    field = svc.extract_field(path, "shell", "sxx", selector=chosen, state=3, units="MPa", output_format="both")
    tensor = svc.extract_field(path, "shell", "stress", selector=scope, units="MPa", output_format="both")
    history = svc.extract_history(path, "shell", "sxx", selector=scope, units="MPa", time_units="ms")
    for answer in (field, tensor, history):
        assert answer["status"] == "succeeded", answer["error"]
        manifest = svc.jobs.get(answer["job_id"])
        assert manifest["parameters"]["selector"] == chosen.model_dump(mode="json")
        selection = answer["data"]["selection"]
        assert selection["count"] == 3 and selection["state"] == 3 and selection["time"] == 1.
        assert selection["ids_sha256"] == hashlib.sha256(json.dumps(ids, separators=(",", ":")).encode()).hexdigest()
        assert selection["selector"] == manifest["parameters"]["selector"]
    for answer in (field, tensor):
        assert answer["data"]["mask_policy"]["elements"] == 3
        assert answer["data"]["mask_policy"]["excluded"] == 1
        assert answer["data"]["row_count"] == 2
        assert len(answer["artifacts"]) == 2
        for artifact in answer["artifacts"]:
            raw = read_field(artifact["path"])
            assert raw["ids"].tolist() == [103, 104]
            assert raw["meta"]["selection"] == answer["data"]["selection"]
            assert np.array_equal(np.asarray(raw["values"]).reshape(2, -1)[:, 0], [180., 0.])
    assert field["data"]["ids"] == [103, 104]
    assert field["data"]["extrema"]["max"] == dict(id=103, state=3, value=180.)
    assert tensor["data"]["preview"]["ids"] == [103, 104]
    assert [row["entity_id"] for row in history["data"]["curves"]] == ids
    assert svc.jobs.get(history["job_id"])["parameters"]["curve_spec"]["entity_ids"] == ids


def test_deformed_membership_is_fixed_at_one_state_for_the_entire_curve(source):
    svc, path = source
    # At frame 3, node 5 has x=12+2*5=22. No node has x=22 in reference coordinates.
    pred = dict(kind="box", minimum=[21.9, -1., -1.], maximum=[22.1, 100., 100.])
    scope = dict(entity_type="node", configuration="deformed", state=3, predicate=pred)
    history = svc.extract_history(path, "node", "displacement_z", selector=scope, units="mm", time_units="ms")
    assert history["status"] == "succeeded", history["error"]
    assert [r["entity_id"] for r in history["data"]["curves"]] == [5]
    with open(history["artifacts"][0]["path"], encoding="utf8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [float(r["value"]) for r in rows] == [0., 5., 10.]
    with pytest.raises(ValueError, match="empty"):
        svc.extract_history(path, "node", "displacement_z", selector=dict(entity_type="node", predicate=pred),
                            units="mm", time_units="ms")


def test_deletion_selection_at_one_frame_is_separate_from_history_sample_validity(source):
    svc, path = source
    selector = dict(shell_selector(), validity="deleted")
    field = svc.extract_field(path, "shell", "sxx", mask="all", selector=selector, state=3, units="MPa")
    assert field["status"] == "succeeded" and field["data"]["ids"] == [102]
    assert field["data"]["alive"] == [False] and field["data"]["extrema"]["count"] == 1
    history = svc.extract_history(path, "shell", "sxx", selector=selector, units="MPa", time_units="ms")
    assert history["status"] == "succeeded" and [r["entity_id"] for r in history["data"]["curves"]] == [102]


def test_invalid_scope_is_never_interpreted_as_whole_database(source):
    svc, path = source
    selector = shell_selector()
    for option, reason in ((dict(state=2), "state"), (dict(part_ids=[300]), "part_ids"),
                           (dict(native_check=True, stored_point="auto"), "auto")):
        with pytest.raises(ValueError, match=reason):
            svc.extract_field(path, "shell", "stress", selector=selector, units="MPa", **option)
    with pytest.raises(ValueError, match="entity_type"):
        svc.extract_field(path, "solid", "sxx", selector=selector)
    for domain, option, reason in [
        ("shell", dict(entity_ids=[101]), "entity_ids"), ("shell", dict(source_kind="binout"), "d3plot"),
        ("global", {}, "global"), ("part", {}, "entity_type"),
    ]:
        with pytest.raises(ValueError, match=reason):
            svc.extract_history(path, domain, "sxx", selector=selector, units="MPa", time_units="ms", **option)
    with pytest.raises(ValueError, match="state"):
        svc.extract_history(path, "solid", "sxx", selector=dict(entity_type="solid", validity="alive",
                            predicate=dict(kind="all")), units="MPa", time_units="ms")
    for quantity in ("sxx", "stress"):
        for predicate in (dict(kind="none"), dict(kind="ids", ids=[99999])):
            result = svc.extract_field(path, "shell", quantity, selector=dict(selector, predicate=predicate),
                                       units="MPa", output_format="both")
            assert result["status"] == "failed" and not result["artifacts"]
