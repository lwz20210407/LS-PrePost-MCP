"""Partial coverage cannot clear an affected threshold or erase a proven violation."""

import pytest

from tests.test_check_model_host_guard import HAS_SDK
from tests.test_incomplete_cell_quality import check


@pytest.mark.parametrize(("limits", "status"), [
    ({"area": 0.5}, "missing"),
    ({"aspect_ratio": 2.5}, "missing"),
    ({"aspect_ratio": 1.5}, "failed"),
    ({"area": 1.1}, "failed"),
    ({"volume": 0.01}, "passed"),
])
def test_limits_report_what_was_actually_evaluable(tmp_path, limits, status):
    result, checks = check(tmp_path, b"*ELEMENT_SHELL\n999,3,301,302,303,9999\n", limits)
    assert checks["caller_quality_limits"] == (status if HAS_SDK else "missing")
    assert not result.data["complete"] and checks["quality_coverage"] == "missing"
    if HAS_SDK:
        assert checks["defect:shells_with_undefined_nodes"] == "failed"
        assert result.data["thresholds_not_applied"] == []
        expected = 16 if limits == {"aspect_ratio": 1.5} else int(status == "failed")
        assert result.data["threshold_violations"] == expected
        if expected == 16:
            cells = result.data["quality"]["solids"]["hexahedra"]
            assert cells["aspect_ratio"]["failing_ids"] == list(range(1, 17))
        if expected == 1:
            assert result.data["quality"]["shells"]["area"]["failing_ids"] == [501]
