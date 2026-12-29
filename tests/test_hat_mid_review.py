"""The original HAT mismatch and a separate four-Gauss-point numerical explanation."""
import hashlib
import shutil

import numpy as np
import pytest

from examples.workflows import hat_mid_review as review


def test_historical_native_rows_reject_every_single_point_and_match_exactly_one_group():
    for name, expected in {
        "observations.json": "bff6c3951bbee21b3d30a225e58309a0e0092900c49dd737f846a81719b915f3",
        "hat-slots.csv": "91524a332bd5b7d1021ac86e00eae7e65b8d7cd5a16d88401675d5f7cc058d97",
    }.items():
        raw = (review.EVIDENCE / name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == expected
    _, probe, stored, native = review.samples()
    result = review.compare(probe, stored, native)
    assert result["native_job"] == "0a8ada96ebee4106898eda7462ea52ac"
    assert result["native_executed"] is False and result["single_point_matches"] == []
    assert result["user_ids"] == [1000001, 1000502, 1001004, 1001505, 1002009, 1002517, 1003019, 1003521]
    groups = result["groups"]
    assert [row["exact_components"] for row in groups] == [48, 0, 0, 0, 0]
    assert [row["slots"] for row in groups if row["equal_f32_bits"]] == [[1, 6, 11, 16]]
    assert groups[0]["max_error_f64"] == 1.862645149230957e-9
    assert all(g["max_error_f64"] > .18 for g in groups[1:])
    assert not np.allclose(stored.mean(axis=1), native, rtol=2e-5, atol=1e-6 * np.max(abs(native), axis=0))


@pytest.mark.parametrize("fault", ["native_row", "duplicate_point", "missing_point", "changed_component"])
def test_archived_counterexample_rejects_malformed_or_changed_rows(tmp_path, fault):
    for name in ("observations.json", "hat-slots.csv", "hat-native-mid.csv"):
        shutil.copyfile(review.EVIDENCE / name, tmp_path / name)
    target = tmp_path / ("hat-native-mid.csv" if fault == "native_row" else "hat-slots.csv")
    lines = target.read_text(encoding="ascii").splitlines()
    if fault == "native_row":
        lines[1] = lines[1].replace("1000001", "1000002")
    if fault == "duplicate_point":
        lines[-1] = lines[1]
    if fault == "missing_point":
        lines.pop()
    if fault == "changed_component":
        lines[1] = lines[1].rsplit(",", 1)[0] + ",7"
    target.write_text("\n".join(lines) + "\n", encoding="ascii")
    with pytest.raises(ValueError, match="Native sample|duplicate HAT|Incomplete stored|did not reproduce"):
        _, probe, stored, native = review.samples(tmp_path)
        review.compare(probe, stored, native)
