"""P09 review cases: only N4 may be padding and only evaluated limits can pass."""

import pytest

from tests.test_check_model_host_guard import HAS_SDK
from tests.test_incomplete_cell_quality import check

pytestmark = pytest.mark.skipif(not HAS_SDK, reason="requires the keyword schema")


@pytest.mark.parametrize("index", [0, 1, 2])
def test_missing_required_shell_corner_is_not_triangular_padding(tmp_path, index):
    connectivity = [301, 302, 303, 304]
    connectivity[index] = 0
    line = ",".join(map(str, [999, 3, *connectivity]))
    job, checks = check(tmp_path, f"*ELEMENT_SHELL\n{line}\n".encode(), {"area": 0.1})
    assert checks["defect:shells_with_undefined_nodes"] == "failed"
    assert checks["caller_quality_limits"] == checks["quality_coverage"] == "missing"
    assert not job.data["complete"] and not job.data["ok"]
    assert job.data["quality"]["shells"]["count"] == 1
    assert job.data["quality"]["quality_coverage"]["not_evaluated"][0]["ids"] == [999]


@pytest.mark.parametrize("last", [0, 303])
def test_supported_triangle_padding_retains_all_three_corners(tmp_path, last):
    job, checks = check(tmp_path, f"*ELEMENT_SHELL\n999,3,301,302,303,{last}\n".encode(), {"area": 0.1})
    assert job.data["quality"]["shells"]["triangles"] == 1
    assert checks["quality_coverage"] == checks["caller_quality_limits"] == "passed"


@pytest.mark.parametrize(("metric", "limit", "status"), [
    ("aspect_ratio", 3.0, "missing"), ("volume", 0.01, "missing"),
    ("area", 0.1, "passed"), ("aspect_ratio", 1.5, "failed"),
])
def test_ungraded_pyramid_only_blocks_affected_metrics(tmp_path, metric, limit, status):
    job, checks = check(tmp_path, b"*ELEMENT_SOLID\n999,4,401,402,403,404,301,301,301,301\n", {metric: limit})
    assert checks["quality_coverage"] == "missing"
    assert checks["caller_quality_limits"] == status
    quality = job.data["quality"]
    solid = quality["solids"]["other_degenerate_solids"]
    entry, = quality["quality_coverage"]["not_evaluated"]
    assert entry["keyword"] == "*ELEMENT_SOLID" and entry["reason"] == "unsupported solid connectivity"
    assert entry["count"] == solid["count"] == 1
    assert entry["ids"] == solid["ids"] == [999]
    assert entry["ids_truncated"] is solid["ids_truncated"] is False
    if status == "missing":
        assert job.data["quality"]["quality_coverage"]["thresholds_incomplete"] == [metric]


def test_solid_with_too_few_vertices_is_an_objective_error(tmp_path):
    job, checks = check(tmp_path, b"*ELEMENT_SOLID\n999,4,401,402,403,403,403,403,403,403\n")
    assert checks["objective_defects"] == "failed" and not job.data["ok"]
    assert checks["caller_quality_limits"] == "not_applicable"
    issue, = [r for r in job.data["errors"] if r["kind"] == "insufficient_solid_nodes"]
    assert issue["ids"] == [999] and issue["count"] == 1


@pytest.mark.parametrize("limit", [None, {"volume": 0.01}])
def test_ungraded_solid_ids_exclude_missing_nodes_and_retain_the_total(tmp_path, limit):
    # The missing node and the defined but unsupported six-corner solids have different causes.
    rows = ["999,4,401,402,403,404,301,9999,9999,9999"]
    rows.extend(f"{eid},4,401,402,403,404,301,302,302,302" for eid in range(1001, 1202))
    job, checks = check(tmp_path, ("*ELEMENT_SOLID\n" + "\n".join(rows) + "\n").encode(), limit)
    quality = job.data["quality"]
    missing, unsupported = quality["quality_coverage"]["not_evaluated"]
    assert missing["ids"] == [999] and missing["reason"] == "undefined node references"
    assert unsupported["reason"] == "unsupported solid connectivity"
    assert unsupported["keyword"] == "*ELEMENT_SOLID"
    assert quality["solids"]["hexahedra"]["count"] == 24
    assert quality["solids"]["tetrahedra"]["count"] == 1
    for group in (unsupported, quality["solids"]["other_degenerate_solids"]):
        assert group["count"] == 201 and group["ids_truncated"] is True
        assert group["ids"] == list(range(1001, 1201))
    assert checks["quality_coverage"] == "missing"
    assert checks["caller_quality_limits"] == ("missing" if limit else "not_applicable")
