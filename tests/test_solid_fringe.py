"""Q02 and Q04. Check physical membership separately from native visibility."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from examples.workflows import solid_fringe as client

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/q02-solid-fringe"


def test_selection_and_visibility_have_to_agree():
    scl, program = client.make_program(102, 5.0, 10, 0.1, 1.0, "isometric")
    assert "pid==10" in scl and '"current_state")!=102' in scl
    assert program.splitlines()[:4] == ["state 102", "m 10", "isometric x", "ac"]
    assert program.index("range avgfrng none") < program.index("print png")
    scl, program = client.make_program(16, 70.0, None, 0.1, 1.0, "right")
    assert "pid==" not in scl and "if(()" not in scl
    assert program.splitlines()[:3] == ["state 16", "right", "ac"]
    for bad in (0, True, -1, "1\nexit"):
        with pytest.raises(ValueError):
            client.make_program(1, 1.0, bad, 0.1, 1.0, "isometric")


def test_part_identity_and_native_time_are_required():
    overview = SimpleNamespace(operation="result_info", status="succeeded", error=None,
                               checks=[SimpleNamespace(name="backends_agree", status="passed")],
                               data=dict(times=[0., 1.], states=2, state_index_base=1,
                                         part_id_scope="stored_user_ids", parts=[dict(id=3)]))
    assert client.time_at(overview, 2, 3) == 1
    for state, part_id in [(0, None), (3, None), (True, 3), (1, 1), (1, False)]:
        with pytest.raises(ValueError):
            client.time_at(overview, state, part_id)
    overview.data["part_id_scope"] = "unconfirmed_title_ids"
    with pytest.raises(ValueError):
        client.time_at(overview, 2, 3)
    overview.status = "partial"
    overview.checks.append(SimpleNamespace(name="part_identity", status="missing"))
    assert client.time_at(overview, 2, None) == 1
    overview.checks[0].status = "failed"
    with pytest.raises(ValueError):
        client.time_at(overview, 2, None)


def test_visibility_does_not_imply_physical_validity():
    population = {10: 0., 20: None, 30: 3., 40: None}
    live = {10: 0., 30: 3.}
    client.check_population(live, population)
    with pytest.raises(ValueError):
        client.check_population({20: 0., 30: 3.}, population)
    rows = [[1, 0., eid, 1, value or 0.] for eid, value in population.items()]
    for known in (rows, rows[::2], rows[::-1]):
        assert client.compare_rows(known, population) == (live, 0.)
    # Even identical extrema do not admit an incomplete live set or some deleted IDs.
    for bad in (rows[:3], rows[1:], rows + rows[:1], rows + [[1, 0., 42, 1, 3.]],
                rows[:2] + [[1, 0., 30, 1, 2.99]] + rows[-1:]):
        with pytest.raises(ValueError):
            client.compare_rows(bad, population)


def test_reader_requires_stored_flags_and_matches_every_csv_row(tmp_path):
    data = dict(family="solid", quantity="von_mises", units="as_stored", state=2, time=0.5,
                mask="alive", mask_policy=dict(deletion_status="stored"), part_ids=None,
                sampling=dict(kind="mean_stored_points", count=1), row_count=2, element_count=3,
                excluded_by_mask=1, ids=[1, 5], values=[1., 2.], alive=[True, True])
    path = tmp_path / "field.csv"
    path.write_text("id,value,alive\n1,1,1\n5,2,1\n")
    assert client.reader_values(data, path, 2, .5, None, "alive") == {1: 1., 5: 2.}
    for change in (dict(state=1), dict(time=.4), dict(ids=[1, 1]), dict(values=[1., 2.01]),
                   dict(element_count=4), dict(alive=[True, False]), dict(mask="all"), dict(part_ids=[10]),
                   dict(mask_policy=dict(deletion_status="unknown")),
                   dict(sampling=dict(kind="mean_stored_points", count=2))):
        with pytest.raises(ValueError):
            client.reader_values(data | change, path, 2, .5, None, "alive")


def test_reject_changed_or_foreign_artifact(tmp_path):
    directory = tmp_path / "jobs" / ("f"*32)
    directory.mkdir(parents=True)
    path = directory / "expected.csv"
    path.write_bytes(b"ABC")
    artifact = SimpleNamespace(path=str(path), kind="csv", size_bytes=3, verification="verified",
                               sha256=hashlib.sha256(b"ABC").hexdigest())
    job = SimpleNamespace(job_id=directory.name, operation="test", status="succeeded", error=None,
                          artifacts=[artifact])
    expected = {"expected.csv": "csv"}
    assert client.artifact_paths(job, tmp_path, expected) == {path.name: path}
    with pytest.raises(ValueError):
        client.artifact_paths(job, directory, expected)
    path.write_bytes(b"BAD")
    with pytest.raises(ValueError):
        client.artifact_paths(job, tmp_path, expected)


def test_real_readbacks_preserve_case_identity_and_wrong_visibility_control():
    report = json.loads((EVIDENCE / "checks.json").read_bytes())
    seen = set()
    for row in report["runs"]:
        source = report["sources"][row["case"]]
        assert source["family_sha256"] == row["family_sha256"]
        key = (row["case"], row["state"], row["file_version"])
        assert key not in seen
        seen.add(key)
        ex = row["extrema"]
        reference = {ex[k]["id"]: ex[k]["value"] for k in ("min", "max")}
        assert not client.compare(row["image"], time=row["time"], values=reference)
        assert row["alive"] == ex["count"] == row["total_in_scope"] - row["deleted"]
        assert row["native_rows"] in (row["alive"], row["total_in_scope"])
        if key[:2] == ("projectile", 16):
            assert row["alive"] == 5050 and row["deleted"] == 614 and row["native_rows"] == 5664
        if key[:2] == ("bolt", 102):
            assert row["part_id"] == 10
            assert client.compare(report["wrong_visibility"]["image"], time=row["time"],
                                  values=reference) == ["min", "min_id"]
    for i in range(10, 14):
        for name, state in (("bolt", 102), ("ansys-solid", 22), ("projectile", 16)):
            assert (name, state, f"4.{i}.0.1") in seen


def test_adjacent_projectile_states_need_time_even_with_equal_extrema():
    report = json.loads((EVIDENCE / "checks.json").read_bytes())
    pair = {r["state"]: r for r in report["runs"]
            if r["case"] == "projectile" and r["file_version"] == "4.13.0.1"}
    before, after = pair[15], pair[16]
    assert before["image"]["ticks"] == after["image"]["ticks"]
    ex = after["extrema"]
    values = {ex[k]["id"]: ex[k]["value"] for k in ("min", "max")}
    assert client.compare(before["image"], time=after["time"], values=values) == ["time"]
