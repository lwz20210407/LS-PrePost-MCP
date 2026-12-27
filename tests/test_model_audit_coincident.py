"""P09. Real host calculations with the native process replaced by fixed offline output."""

import pytest

from ls_prepost_mcp.automation.model_audit import COMMANDS
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service
from tests.test_p09_1_check_model_audit import _fake_keyword_script


def deck_bytes(nodes):
    rows = ["*KEYWORD", "*NODE"]
    rows += [f"{uid:8d}{x:16.8f}{y:16.8f}{z:16.8f}" for uid, x, y, z in nodes]
    return ("\n".join([*rows, "*END", ""])).encode("ascii")


SIGNED = [(3, -0.0, +0.0, 1.0), (1, +0.0, -0.0, 1.0), (2, +0.0, +0.0, 1.0)]
NEAR = [(11, -0.0, 0.0, 1.0), (13, 0.0, 0.0, 1.000001)]
DENSE = [(i, 0.0, -0.0 if i % 2 else +0.0, 1.0) for i in range(21, 0, -1)]


@pytest.mark.parametrize(
    "nodes, tolerance, mode, count, truncated, status",
    [
        pytest.param(SIGNED, None, "exact", 3, False, "failed", id="signed-zero"),
        pytest.param(NEAR, None, "exact", 0, False, "passed", id="near-is-not-exact"),
        pytest.param(NEAR, 0.00001, "within_tolerance", 1, False, "failed", id="requested-proximity"),
        pytest.param(SIGNED, 1e-100, "unchecked", None, False, "missing", id="grid-overflow"),
        pytest.param(DENSE, None, "exact", 210, True, "failed", id="truncated"),
        pytest.param(
            DENSE[1:] + [(n, 2.0, 0.0, 1.0) for n in range(22, 27)], None, "exact", 200, False, "failed",
            id="exactly-at-sample-bound",
        ),
    ],
)
def test_host_keyword_check_and_recipe_keep_identical_coincidence_diagnostics(
    tmp_path, monkeypatch, nodes, tolerance, mode, count, truncated, status
):
    model = tmp_path / "nodes.k"
    original = deck_bytes(nodes)
    model.write_bytes(original)
    service = Service(Settings(tmp_path))
    calls = []

    def execute(language, code, **kwargs):
        assert language == "cfile" and code.splitlines() == COMMANDS
        assert kwargs["model"] == str(model)
        calls.append(code)
        return _fake_keyword_script(service, model, counts=dict(nodes=len(nodes), elements=0, states=1))

    monkeypatch.setattr(service, "run_script", execute)
    parameters = {} if tolerance is None else {"coincident_tolerance": tolerance}
    host = JobResult.model_validate(service.check_model(str(model), **parameters))
    assert not calls
    t1 = JobResult.model_validate(service.check_model(str(model), native_keyword_check=True, **parameters))
    t2 = JobResult.model_validate(service.run_recipe("model_audit", parameters, model=str(model)))
    assert len(calls) == 2 and model.read_bytes() == original
    for job in (host, t1, t2):
        assert job.execution_accepted, job.error
        check, = (c for c in job.checks if c.name == "coincident_nodes")
        assert check.status == status
    for job in (t1, t2):
        for name in ("caller_quality_limits", "unused_definitions"):
            assert sum(check.name == name for check in job.checks) == 1
    expected = host.data["quality"]["coincident_nodes"]
    assert expected["mode"] == mode and expected["tolerance"] == tolerance
    assert expected["count"] == count and expected["truncated"] is truncated
    assert len(expected["pairs"]) == min(count or 0, 200)
    assert expected == t1.data["quality"]["coincident_nodes"] == t2.data["check_model"]["quality"]["coincident_nodes"]
    assert host.data["complete"] == t2.data["check_model"]["complete"]
    for job in (t1, t2):
        report = job.data["model_audit"]
        assert report["coincident_nodes"] == expected
        if count is None:
            assert not host.data["complete"] and not report["complete"]
            assert expected["reason"] in report["coverage_gaps"]
        if truncated:
            assert not report["complete"] and "Coincident node pairs truncated" in report["coverage_gaps"]
        if nodes == SIGNED and mode == "exact":
            assert expected["pairs"] == [dict(a=a, b=b, distance=0.0) for a, b in [(1, 2), (1, 3), (2, 3)]]
        if count == 200:
            assert "Coincident node pairs truncated" not in report["coverage_gaps"]


@pytest.mark.parametrize("split", [False, True], ids=["same-block", "across-blocks"])
def test_duplicate_node_ids_block_both_native_entrypoints_before_launch(tmp_path, monkeypatch, split):
    model = tmp_path / "ambiguous.k"
    original = deck_bytes([SIGNED[0], SIGNED[1], SIGNED[1]])
    if split:
        lines = original.splitlines(keepends=True)
        lines.insert(-2, b"*NODE\n")
        original = b"".join(lines)
    model.write_bytes(original)
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(service, "run_script", lambda *a, **kw: pytest.fail("Duplicate IDs reached native"))
    host = JobResult.model_validate(service.check_model(str(model)))
    assert host.status == "succeeded" and host.check_status == "failed"
    assert not host.data["complete"] and not host.data["mesh_checked"]
    expected = host.data["quality"]["coincident_nodes"]
    assert expected["mode"] == "unchecked" and expected["count"] is None
    assert expected["pairs"] == [] and expected["truncated"] is False
    assert "duplicate" in expected["reason"].lower()
    t1 = JobResult.model_validate(service.check_model(str(model), native_keyword_check=True))
    assert not t1.execution_accepted and t1.job_id is None
    assert t1.data["quality"]["coincident_nodes"] == expected
    with pytest.raises(ValueError, match="incomplete host operation"):
        service.run_recipe("model_audit", {}, model=str(model))
    assert not list(service.jobs.root.glob("*/job.json"))
    assert model.read_bytes() == original


def test_recipe_preserves_host_verdict_for_unread_or_unused_materials(tmp_path, monkeypatch):
    model = tmp_path / "materials.k"
    model.write_bytes(deck_bytes([(1, 0.0, 0.0, 1.0)]).replace(
        b"*END", b"*MAT_ELASTIC\n901,1,1000,.3\n*END"))
    service = Service(Settings(tmp_path))
    monkeypatch.setattr(
        service, "run_script", lambda *args, **kwargs: _fake_keyword_script(
            service, model, counts=dict(nodes=1, elements=0, states=1),
        ),
    )
    host = JobResult.model_validate(service.check_model(str(model)))
    recipe = JobResult.model_validate(service.run_recipe("model_audit", {}, model=str(model)))
    assert recipe.execution_accepted, recipe.error
    refs = host.data["references"]
    expected = "missing" if "material" in refs["unverified_kinds"] else "failed"
    host_unused, = (c for c in host.checks if c.name == "unused_definitions")
    recipe_unused, = (c for c in recipe.checks if c.name == "unused_definitions")
    assert recipe_unused.status == host_unused.status == expected
    assert recipe_unused.source_path == ("data", "check_model", "references", "unused")
    assert recipe.data["check_model"]["references"] == refs
    for check in host.checks:
        merged, = (c for c in recipe.checks if c.name == check.name)
        assert (merged.status, merged.required) == (check.status, check.required)
        if check.source_path:
            assert merged.source_path == ("data", "check_model", *check.source_path[1:])


def test_audit_keeps_parameter_entities_and_omits_unresolved_ids(tmp_path):
    from ls_prepost_mcp.automation.model_audit import prepare, summarize

    model = tmp_path / "nodes.k"
    model.write_bytes(deck_bytes([(5, 0.0, 0.0, 1.0)]))
    plan = prepare(Service(Settings(tmp_path)), str(model), {}, "\n".join(COMMANDS))
    plan["host"].data["errors"] = [
        dict(kind="parameter_field", count=3, sample=[
            dict(kind="undefined_parameter", entity="part", id=10, field="mid"),
            dict(kind="undefined_parameter", entity="node", id=5, field="x"),
            dict(kind="undefined_parameter", field="nid"),
        ]),
        dict(kind="shell_with_undefined_nodes", count=1, sample=[dict(kind="shell", id=7)]),
    ]
    native = dict(issues_truncated=False, log_truncated=False, log_warning_or_error_count=0, issues=[])
    report = summarize(plan, native, dict(nodes=1, states=1, elements=0))
    assert [(i["kind"], i["entity"], i["entity_id"]) for i in report["issues"]] == [
        ("parameter_field", "part", 10), ("parameter_field", "node", 5),
        ("shell_with_undefined_nodes", "shell", 7),
    ]
    assert not report["complete"]
    assert "No unique entity ID for parameter_field" in report["coverage_gaps"]
