"""Numeric Contact Check exports remain tied to the reported count, vector IDs and nominal precision."""

from types import SimpleNamespace

import pytest

from examples.workflows.fixture_roundtrip import fixture
from ls_prepost_mcp.automation import contact_check as cc
from tests.test_contact_check_options import preflight
from tests.test_contact_check_recipe import native_log, script


def log_check(peak, count=1):
    steps = script("parts").splitlines()
    text = native_log(steps, count, True).replace("0.400000", peak)
    return cc.parse_log(text, steps, dump=True)


PAIR = SimpleNamespace(keyword=cc.SURFACE, slave={101}, master={38})


@pytest.mark.parametrize("peak,component", [
    ("1", "-1.000000"),
    ("1.0", "-1.000000"),
    ("5e-05", "-0.000050"),
    ("5E-05", "-5.000000e-05"),
    ("0.0123456", "-0.012346"),
    ("10.1235", "-10.123456"),
    ("3.01234e+06", "-3.012342E+06"),
    ("1e-08", "-1.000000e-08"),
])
def test_six_significant_figures_and_six_decimal_dump(peak, component):
    count, maximum = log_check(peak)
    assert count == 1 and maximum == float(peak)
    row, = cc.parse_vectors(f"101 0.000000 0.000000 {component}", PAIR, count, maximum)
    assert row == dict(node=101, side="A", vector=[0., 0., float(component)], depth=abs(float(component)))


@pytest.mark.parametrize("bad", [
    "0", "-0.", "0.000000", "NaN", "inf", "2e+309", "5e-999", "0x1.F", "1,0", "2 mm", "1.0 1.0",
    "1_000", "-1", ".5", "1e+", "1e1e2", "1.e-4", "0.400000\nLargest penetration. dist.: 0.400000",
])
def test_missing_ambiguous_or_non_finite_maximum_is_not_a_numeric_observation(bad):
    with pytest.raises(ValueError):
        log_check(bad)


@pytest.mark.parametrize("vector,peak", [
    ("-0.000000", 5e-8), ("1.000000E+310", 1.), ("1.000000e-999", 1.),
    ("-10.123400", 10.1235), ("-10.123552", 10.1235), ("-10.124000", 10.1235),
    ("-0.399995", .4), ("-0.399998", .4), ("-0.400002", .4),
    ("-0.999996", 1.), ("-0.000060", .00005), ("-1.000000e-06", .00005),
])
def test_significant_figures_never_permit_arbitrary_mismatch_or_rounded_zero(vector, peak):
    with pytest.raises(ValueError):
        cc.parse_vectors(f"101 0.000000 0.000000 {vector}", PAIR, 1, peak)


def test_validate_every_node_before_bounding_inline_rows():
    slave = set(range(1001, 1145))
    master = set(range(2001, 2122))
    host = {"complete": False, "candidates": []}
    plan = SimpleNamespace(keyword=cc.SURFACE, slave=slave, master=master, host=host, reverse_host=host,
                           identity={"sha256": "a" * 64}, contact_id=None, erosop=None)
    rows = [f"{n} 0.000000 0.000000 -0.125000" for n in sorted(slave)]
    rows += [f"{n} 0.000000 0.000000 0.125000" for n in sorted(master)]
    count, peak = log_check("0.125", len(rows))
    parsed = cc.parse_vectors("\n".join(rows), plan, count, peak)
    assert {row["node"] for row in parsed if row["side"] == "A"} == slave
    assert {row["node"] for row in parsed if row["side"] == "B"} == master
    report = cc._summary(plan, [{"count": count, "max_depth": peak, "file_version": "test"}], parsed)
    assert report["nodes_truncated"] and report["nodes"] == parsed[:100]
    assert report["side_counts"] == {"A": 144, "B": 121} and report["native_count"] == 265
    for bad in (rows[0], rows[-1].replace("2121 ", "9999 "), rows[-1].replace("0.125000", "0.175000")):
        with pytest.raises(ValueError):
            cc.parse_vectors("\n".join([*rows[:-1], bad]), plan, count, peak)


def contact_file(folder, *, suffix="_ID", a="2,1,3,3,0,0,0,0", b=".2,.1,0,0,0,0,0,1e20",
                 c="1,1,0.0,0.0,1,1,1,1", eroding=None):
    path = folder / "export.k"
    extra = "" if eroding is None else eroding + "\n"
    keyword = cc.SURFACE if eroding is None else cc.ERODING
    text = f"{keyword}{suffix}\n17,Exported defaults\n{a}\n{b}\n{c}\n{extra}"
    path.write_bytes(fixture().replace(b"*END", text.encode("ascii") + b"*END"))
    return path


@pytest.mark.parametrize("options", [
    {}, {"suffix": "_TITLE"}, {"b": "", "c": ""}, {"c": ""},
    {"eroding": "0,1,0"}, {"eroding": "0,0,0"},
])
def test_explicit_defaults_reopen_without_changing_original(tmp_path, options):
    pytest.importorskip("ansys.dyna.core")
    path = contact_file(tmp_path, **options)
    raw = path.read_bytes()
    kind = "eroding" if "eroding" in options else "parts"
    plan = preflight(path, kind)
    assert plan.contact_id == 17 and plan.host["complete"]
    assert plan.erosop == (int(options["eroding"].split(",")[1]) if kind == "eroding" else None)
    assert plan.commands[-1].startswith("inipene check contact 2 1 3 3 ")
    assert path.read_bytes() == raw


@pytest.mark.parametrize("options", [
    {"a": "2,1,3,3,1,0,0,0"}, {"a": "2,1,3,3,0,-1,0,0"}, {"b": ".2,.1,0,0,0,1,0,1e20"},
    {"b": ".2,.1,0,0,10,0,0,1e20"}, {"c": "1,1,1.0,0.0,1,1,1,1"}, {"c": ".5,1,0.,0.,1,1,1,1"},
    {"eroding": "1,1,0"}, {"eroding": "0,1,1"}, {"eroding": "0,2,0"},
])
def test_explicit_non_default_options_remain_rejected(tmp_path, options):
    pytest.importorskip("ansys.dyna.core")
    path = contact_file(tmp_path, **options)
    raw = path.read_bytes()
    with pytest.raises(ValueError):
        preflight(path, "eroding" if "eroding" in options else "parts")
    assert path.read_bytes() == raw


def test_fixed_six_places_do_not_gain_a_wider_significant_digit_interval():
    with pytest.raises(ValueError):
        cc.parse_vectors("101 0.000000 0.000000 -10.123456", PAIR, 1, 10.1235, peak_token="10.123500")
    with pytest.raises(ValueError):
        cc.parse_vectors("101 0.000000 0.000000 -10.123456", PAIR, 1, 10.1235, peak_token="10.1234")


@pytest.mark.parametrize("n4,accepted", [(0, True), (3, True), (-1, False), (4, False)])
def test_triangular_segment_still_matches_oriented_exterior_face(tmp_path, n4, accepted):
    pytest.importorskip("ansys.dyna.core")
    from ls_prepost_mcp.domain.model import KeywordDeck

    path = tmp_path / "segment.k"
    path.write_text(f"*KEYWORD\n*SET_SEGMENT\n        88\n         1         2         3{n4:10d}\n*END\n", encoding="ascii")
    deck = KeywordDeck.load(path)
    if accepted:
        assert cc._segments(deck, 88, {(1, 2, 3)}) == {1, 2, 3}
    else:
        with pytest.raises(ValueError):
            cc._segments(deck, 88, {(1, 2, 3)})
    with pytest.raises(ValueError):
        cc._segments(deck, 88, {(1, 3, 2)})
