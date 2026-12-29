"""Missing connectivity blocks grading even when other elements have healthy metrics."""

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service
from tests.test_check_model_host_guard import HAS_SDK
from tests.test_model_audit_recipe import mixed


def check(tmp_path, extra, limits=None):
    model = tmp_path / "review.k"
    raw = mixed().replace(b"*END", extra + b"*END")
    model.write_bytes(raw)
    result = JobResult.model_validate(Service(Settings(tmp_path)).check_model(str(model), thresholds=limits))
    assert model.read_bytes() == raw and result.status == "succeeded"
    return result, {c.name: c.status for c in result.checks}


@pytest.mark.parametrize(("keyword", "kind", "line"), [
    ("*ELEMENT_SHELL", "shells", "999,3,301,302,303,9999"),
    ("*ELEMENT_SOLID", "solids", "999,4,401,402,403,9999,9999,9999,9999,9999"),
])
def test_unresolved_connectivity_retains_error_and_ungraded_ids(tmp_path, keyword, kind, line):
    result, checks = check(tmp_path, f"{keyword}\n{line}\n".encode())
    assert not result.data["complete"] and checks["quality_coverage"] == "missing"
    assert checks["caller_quality_limits"] == "not_applicable"
    if not HAS_SDK:
        assert result.data["quality"]["unchecked_mesh_blocks"]
        return
    assert result.check_status == checks["objective_defects"] == "failed"
    assert checks[f"defect:{kind}_with_undefined_nodes"] == "failed"
    assert checks["all_blocks_read"] == "passed"
    quality = result.data["quality"]
    assert quality["shells"]["count"] == quality["solids"]["tetrahedra"]["count"] == 1
    assert quality["solids"]["hexahedra"]["count"] == 24
    coverage = quality["quality_coverage"]
    assert coverage["complete"] is False
    item, = coverage["not_evaluated"]
    assert item["keyword"] == keyword and item["ids"] == [999] and item["count"] == 1
    assert item["ids_truncated"] is False and "undefined" in item["reason"]


def test_all_ungraded_identifiers_are_counted_before_sampling(tmp_path):
    rows = "".join(f"{eid},3,301,302,303,9999\n" for eid in range(1001, 1202))
    result, checks = check(tmp_path, ("*ELEMENT_SHELL\n" + rows).encode())
    assert not result.data["complete"] and checks["quality_coverage"] == "missing"
    if HAS_SDK:
        group, = result.data["quality"]["quality_coverage"]["not_evaluated"]
        assert group["count"] == 201 and group["ids"] == list(range(1001, 1201))
        assert group["ids_truncated"] is True


def test_defined_cells_remain_graded_without_implicit_limits(tmp_path):
    result, checks = check(tmp_path, b"")
    assert checks["caller_quality_limits"] == "not_applicable"
    if HAS_SDK:
        assert checks["quality_coverage"] == "passed" and result.data["complete"]
        assert "threshold" not in result.data["quality"]["shells"]["area"]
    else:
        assert checks["quality_coverage"] == "missing" and not result.data["complete"]
