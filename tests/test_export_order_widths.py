"""The export guard must compare both widths, independently of native formatting."""
import pytest

from ls_prepost_mcp.export_order import compare, warning
from tests.test_checked_set_export import SETS, deck, sha
from tests.test_long_set_selectors import HEADERS, expected, row


def long_deck(header):
    lines = []
    for line in SETS.decode("ascii").splitlines():
        lines.append(line if line.startswith("*") else row(*(line[i:i+10].strip() for i in range(0, len(line), 10))))
    return ("\n".join([header, *lines, "*END"]) + "\n").encode("ascii")


def assess(tmp_path, before, after):
    source, target = tmp_path / "source.k", tmp_path / "model.k"
    source.write_bytes(before)
    target.write_bytes(after)
    result = compare(source, target, sha(before), sha(after))
    assert source.read_bytes() == before and target.read_bytes() == after
    return result


@pytest.mark.parametrize("header", HEADERS)
def test_both_directions_identify_order_and_segment_orientation(tmp_path, header):
    short = deck(SETS)
    long = long_deck(header)
    for before, after in ((long, short), (short, long), (long, long_deck(HEADERS[1]))):
        proof = assess(tmp_path, before, after)
        assert proof["status"] == "unchanged" and not warning(proof)
        assert proof["input_sets"] == proof["output_sets"] == 5
    for source, replacement, reason in (
        ((71, 21), (21, 71), "reordered"),
        ((692, 198, 401, 401), (692, 401, 198, 198), "members_changed"),
    ):
        changed = long.replace(row(*source).encode(), row(*replacement).encode())
        for before, after in ((short, changed), (changed, short)):
            result = assess(tmp_path, before, after)
            change, = result["differences"]
            assert result["status"] == "changed" and change["reason"] == reason
            assert warning(result)


def test_seven_sets_from_the_mcp_long_deck_with_titled_and_multiline_cards(tmp_path):
    result = assess(tmp_path, *(expected(header) for header in HEADERS))
    assert result["status"] == "unchanged" and result["input_sets"] == 7


@pytest.mark.parametrize("bad", [
    "*KEYWORD_LONG\n*SET_NODE_LIST\n         1\n" + row(3),
    "*KEYWORD_LONG\n*SET_NODE_LIST\n" + row(1) + "\n         1         2",
    "*KEYWORD_LONG\n*SET_NODE_LIST\n" + row(1) + "\n" + row(3) + "         4",
    "*KEYWORD_LONG\n*SET_NODE_LIST\n" + row(1) + "\n" + row(10000000000),
    "*KEYWORD_LONG\n*SET_NODE_LIST\n" + row(1) + "\n" + row(*range(1, 10)),
    "*KEYWORD LONG=N\n*SET_NODE_LIST\n" + row(1) + "\n" + row(3),
    "*KEYWORD\n*SET_NODE_LIST\n" + row(1) + "\n" + row(3),
])
def test_partial_mixed_and_unrecognized_layouts_are_never_verified(tmp_path, bad):
    model = (bad + "\n*END\n").encode("ascii")
    for before, after in ((model, deck(SETS)), (deck(SETS), model), (model, model)):
        result = assess(tmp_path, before, after)
        assert result["status"] == "unverified" and warning(result)
