"""Synthetic data only. No result files or LS-PrePost required."""

import hashlib
import json
import logging
import math
from pathlib import Path

import numpy as np
import pytest

from examples.workflows import shell_state_pair as pair


def sample():
    stress = np.zeros((2, 4, 3, 6))
    stress[:, 1, 2, 0] = [14, -6]
    stress[:, 3, 2, 3] = [3, 4]
    return {
        "timesteps": np.array([0.01, 0.01000000001]),
        "element_shell_ids": np.array([18, 7, 33, 101]),
        "element_shell_part_indexes": np.array([1, 0, 1, 0]),
        "part_ids": np.array([98, 112]),
        "element_shell_is_alive": np.array([[2, 1, 2, 1], [2, 1, 0, 1]]),
        "element_shell_stress": stress,
    }


def test_zero_stress_with_nonunit_code_is_active_and_deleted_neighbour_is_absent():
    a, b = pair.pair(sample(), [1, 2], 112, 3, [18])
    assert list(a["ids"]) == [18, 33] and list(b["ids"]) == [18]
    assert a["total"] == b["total"] == 2
    assert a["live_codes"] == b["live_codes"] == [2]
    assert a["time"] < b["time"] and round(a["time"], 8) == round(b["time"], 8)
    assert np.all(a["values"] == 0) and np.all(b["tensors"] == 0)


def test_user_order_and_mises_from_physical_shear():
    a, b = pair.pair(sample(), [1, 2], 98, 3, [101, 7])
    assert a["selected"] == b["selected"] == [1, 0]
    assert np.allclose(a["values"], [14, math.sqrt(3) * 3])
    assert np.allclose(b["values"], [6, math.sqrt(3) * 4])
    assert pair.equivalent(np.array([[6.0, 6, 6, 0, 0, 0]])).item() == 0


@pytest.mark.parametrize(
    "states,part,point,ids",
    [
        ([0, 2], 98, 3, [7]),
        ([1, 3], 98, 3, [7]),
        ([2, 1], 98, 3, [7]),
        ([1, 1], 98, 3, [7]),
        ([True, 2], 98, 3, [7]),
        ([1, 2], 98, True, [7]),
        ([1, 2], 98, 4, [7]),
        ([1, 2], 98, 0, [7]),
        ([1, 2], 98, 3, [7, 7]),
        ([1, 2], 98, 3, []),
        ([1, 2], 112, 3, [33]),
        ([1, 2], 2, 3, [18]),
        ([1, 2], 98, 3, [18]),
        ([1, 2], 98, 3, [999]),
    ],
)
def test_unconfirmed_state_part_point_or_live_id_is_rejected(states, part, point, ids):
    with pytest.raises(ValueError):
        pair.pair(sample(), states, part, point, ids)


@pytest.mark.parametrize("change", ["time", "reversed", "code", "duplicate", "infinite"])
def test_bad_input_is_not_silently_fixed(change):
    data = sample()
    if change == "time":
        data["timesteps"][1] = data["timesteps"][0]
    elif change == "reversed":
        data["timesteps"][1] = 0
    elif change == "code":
        data["element_shell_is_alive"][1, 0] = 1
    elif change == "duplicate":
        data["element_shell_ids"][3] = 7
    else:
        data["element_shell_stress"][0, 0, 2, 3] = np.inf
    with pytest.raises(ValueError):
        pair.pair(data, [1, 2], 112, 3, [18])


@pytest.mark.parametrize("field", ["stress", "von_mises"])
def test_verify_order_is_free_but_id_value_pairing_is_exact(field):
    first, _ = pair.pair(sample(), [1, 2], 98, 3, [7])
    ids, alive = np.array([101, 7]), np.ones(2, dtype=bool)
    values = first["tensors" if field == "stress" else "values"]
    pair.verify_rows(ids, alive, values[::-1], first, field, ".npz")
    for bad in (np.array([7, 7]), np.array([7, 18]), np.array([7]), np.array([101.0, 7.0])):
        with pytest.raises(ValueError):
            pair.verify_rows(bad, alive, values, first, field, ".npz")
    with pytest.raises(ValueError):
        pair.verify_rows(ids, alive, values, first, field, ".npz")
    with pytest.raises(ValueError):
        pair.verify_rows(ids, ~alive, values[::-1], first, field, ".npz")


def test_scalar_csv_rounding_does_not_relax_npz_or_change_zero():
    first, _ = pair.pair(sample(), [1, 2], 98, 3, [7])
    ids, alive = first["ids"], np.ones(2, dtype=bool)
    values = first["values"] * (1 + 3e-9)
    pair.verify_rows(ids, alive, values, first, "von_mises", ".csv")
    with pytest.raises(ValueError):
        pair.verify_rows(ids, alive, values, first, "von_mises", ".npz")
    zero, _ = pair.pair(sample(), [1, 2], 112, 3, [18])
    with pytest.raises(ValueError):
        pair.verify_rows(zero["ids"], alive, np.full(2, 1e-25), zero, "von_mises", ".csv")


def test_header_decoding_warning_is_recorded():
    hook = pair.TitleWarnings()
    try:
        hook.emit(logging.makeLogRecord({"msg": "Unrelated reader warning"}))
        assert not hook.failed
        hook.emit(logging.makeLogRecord({"msg": "header.title failed with UnicodeDecodeError"}))
        assert hook.failed
    finally:
        hook.close()


def test_host_receipts_keep_two_distinct_states_and_both_nonzero_codes():
    base = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/q03-shell-state-pair"
    raw = (base / "observations.json").read_text(encoding="utf8")
    assert (
        hashlib.sha256(raw.encode()).hexdigest()
        == "08a9645735cc061f96e7dd16db57f8ca96739e561d62ae32cefac221c012587d"
    )
    data = json.loads(raw)
    assert data["title_decode_warning_observed"] and data["native_executed"] is False
    assert data["stored_points"] == data["chosen_point"] == 3 and data["states"] == 7
    assert data["chosen_states"] == [6, 7] and 0 < data["delta_time"] < 5e-8
    assert data["no_deleted_shells_in_source"] and set(data["source_sha256"]) == {
        "d3plot",
        "d3plot01",
        "d3plot02",
    }
    client = Path(pair.__file__).read_text(encoding="utf8")
    assert hashlib.sha256(client.encode()).hexdigest() == data["client_lf_sha256"]
    cases = data["cases"]
    assert [(c["profile"], c["part_id"], c["observed_code"], c["zero_tensors_per_state"]) for c in cases] == [
        ("compact", 1, 1, 0),
        ("full", 3, 2, 1443),
    ]
    assert [c["element_count"] for c in cases] == [10200, 1443]
    assert [c["nonzero_changes"] for c in cases] == [3, 0]
    assert len({j["job_id"] for c in cases for j in c["requests"]}) == 8
    for c in cases:
        assert {(j["state"], j["quantity"]) for j in c["requests"]} == {
            (state, quantity) for state in (6, 7) for quantity in ("stress", "von_mises")
        }


def test_native_layer_receipts_separate_unique_matches_and_zeros():
    base = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/q03-shell-state-pair"
    raw = (base / "native.json").read_text(encoding="utf8")
    assert (
        hashlib.sha256(raw.encode()).hexdigest()
        == "6abe4731b64034a7690b5263587808ff1501f7cde410a8984283bc6d217a73c2"
    )
    native = json.loads(raw)
    host = (base / "observations.json").read_text(encoding="utf8")
    assert native["host_receipt_sha256"] == hashlib.sha256(host.encode()).hexdigest()
    assert native["git_revision"] == json.loads(host)["service_git_revision"]
    assert native["file_version"] == "4.13.0.1" and native["state"] == 7
    assert native["sampling_channel"] == "scl" and native["time_distinguished_from_previous"]
    first, zero = native["cases"]
    assert (first["part"], first["status"], first["selected"], first["exit_code"]) == (1, "matched", 3, 0)
    assert (zero["part"], zero["status"], zero["selected"], zero["exit_code"]) == (3, "rejected", 2, 2)
    records = [r for case in native["cases"] for r in case["observations"]]
    assert all(case["title_decode_warning_observed"] for case in native["cases"])
    assert all(row["time_checked_against_two_states"] for row in records)
    assert [row["selector"] for row in records] == ["mid", "inner", "outer", "mid"]
    assert [row["matching_points"] for row in records] == [[1], [2], [3], [1, 2, 3]]
    assert [row["all_native_components_zero"] for row in records] == [False, False, False, True]
    assert all(row["maximum_absolute_error_at_matches"] > 0 for row in records[:3])
    assert records[3]["maximum_absolute_error_at_matches"] == 0
    all_ids = [j["job_id"] for c in json.loads(host)["cases"] for j in c["requests"]]
    all_ids.extend(row["job_id"] for row in records)
    all_ids.extend(job for c in native["cases"] for job in c["reader_jobs"])
    assert len(all_ids) == len(set(all_ids)) == 18
