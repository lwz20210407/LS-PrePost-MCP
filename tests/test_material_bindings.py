"""Pin the P03 demonstration to reviewed source bytes and reject silent reassignment."""

import asyncio
import hashlib
import json

import pytest

from examples.workflows import fixture_roundtrip as fixture
from examples.workflows import material_bindings as bindings


@pytest.fixture(scope="module")
def case(tmp_path_factory):
    pytest.importorskip("ansys.dyna.core")
    output = tmp_path_factory.mktemp("p03") / "result"
    report = asyncio.run(bindings.run(output, "mm-t-s"))
    assert json.loads((output / "report.json").read_bytes()) == report
    model = output / "work" / "jobs" / report["recipes"][-1]["job_id"] / "deck/impact.k"
    return report, model


def test_all_nine_pinned_recipes_run_through_stdio(case):
    report, model = case
    assert report["status"] == "host_only" and report["native"] is None and report["solver_validated"] is False
    rows = report["recipes"]
    assert len({row["job_id"] for row in rows}) == len({row["sha256"] for row in rows}) == 9
    assert [row["reference"].split("@")[0] for row in rows] == [*bindings.CARDS, bindings.ASSEMBLY]
    assert hashlib.sha256(model.read_bytes()).hexdigest() == rows[-1]["sha256"]
    assert fixture.mesh(model) == report["mesh_sha256"] == "1b93ac3b8f1b44b368bb7131c7c453cbe46a1e99966a97afb9e75ce40da0cb7f"
    assert report["host"]["parts"] == [[1, 1, 1, 0], [2, 41, 31, 51]]
    cards = {(item["key"], item["id"]): item["fields"] for item in report["host"]["cards"]}
    assert len(cards) == 14
    assert cards["mid", 31]["cp"] == 4.77e8
    assert cards["mid", 31] == cards["mid", 115]
    assert cards["eosid", 51] == cards["eosid", 202]
    assert cards["secid", 41] == {"elform": 1}


@pytest.mark.parametrize("bad", [None, "", "mm-ms-kg", "mm-t-s ", False, 1])
def test_mismatched_unit_does_not_publish_a_deck(tmp_path, bad):
    with pytest.raises(ValueError, match="mm-t-s"):
        asyncio.run(bindings.run(tmp_path / "out", bad))
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("bad", [
    b"         2         1        31        51",
    b"         2        41       115        51",
    b"         2        41        31       202",
    b"         2        41        31         0",
])
def test_equivalent_or_existing_ids_are_not_the_requested_ids(case, tmp_path, bad):
    _, model = case
    alternate = tmp_path / "alternate.k"
    alternate.write_bytes(model.read_bytes().replace(b"         2        41        31        51", bad))
    assert fixture.mesh(alternate) == fixture.mesh(model)
    with pytest.raises(ValueError, match="Part Data"):
        bindings.check_bindings(alternate)


@pytest.mark.parametrize("old, new, field", [
    (b"  7.83e-09", b"  7.84e-09", "ro"),
    (b" 4570000.0", b" 4780000.0", "c"),
    (b"     792.0", b"     729.0", "a"),
    (b"        41         1\n", b"        41         2\n", "elform"),
])
def test_wrong_fields_cannot_pass_by_counting_cards(case, tmp_path, old, new, field):
    _, model = case
    alternate = tmp_path / "alternate.k"
    alternate.write_bytes(model.read_bytes().replace(old, new))
    with pytest.raises(ValueError, match="Wrong .* " + field + ":"):
        bindings.check_bindings(alternate)


def test_coordinate_change_keeps_counts_but_changes_signature(case, tmp_path):
    _, model = case
    moved = tmp_path / "moved.k"
    moved.write_bytes(model.read_bytes().replace(b"-20.000000", b"-20.010000", 1))
    assert fixture.mesh(moved) != fixture.mesh(model)


def test_fixture_revision_cannot_silently_add_a_third_file(tmp_path, monkeypatch):
    for name in fixture.PINS:
        data = (fixture.FIXTURES / name).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        (tmp_path / name).write_bytes(data)
    original = fixture.fixture()
    monkeypatch.setattr(fixture, "FIXTURES", tmp_path)
    assert fixture.fixture() == original
    with (tmp_path / "impact.k").open("ab") as f:
        f.write(b"*INCLUDE\nunexpected.k\n")
    with pytest.raises(ValueError, match="revision"):
        fixture.fixture()


def grouped_sections(model):
    """Place SECID 41 next to SECID 1 under a single heading, as seen on both native exports."""
    original = model.read_bytes()
    head, tail = original.rsplit(b"*SECTION_SOLID\n", 1)
    tail = tail.removesuffix(b"*END\n")
    assert tail.endswith(b"        41         1\n")
    return head.replace(b"*MAT_ELASTIC\n", tail + b"*MAT_ELASTIC\n", 1) + b"*END\n"


def test_grouped_sections_have_the_same_records(case, tmp_path):
    report, model = case
    grouped = tmp_path / "grouped.k"
    grouped.write_bytes(grouped_sections(model))
    assert grouped.read_bytes().count(b"*SECTION_SOLID") == 1
    assert bindings.check_bindings(grouped) == report["host"]


@pytest.mark.parametrize("replacement", [
    b"        41         2", b"         1         1", b"        40         1", b"41,1",
    b"        41         1\n        42         1", b"        41         1\n        41         1",
])
def test_coalescing_headers_does_not_hide_missing_repeated_or_changed_sections(case, tmp_path, replacement):
    _, model = case
    broken = tmp_path / "broken.k"
    broken.write_bytes(grouped_sections(model).replace(b"        41         1\n", replacement + b"\n"))
    with pytest.raises(ValueError):
        bindings.check_bindings(broken)
