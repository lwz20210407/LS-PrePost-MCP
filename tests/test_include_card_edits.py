"""The Bolt A workflow checks fixed-column changes and independently verifies source identity."""

import asyncio
import json

import pytest

from examples.workflows import include_card_edits as edits


def pad(lines, next_line):
    return lines + ["$"] * (next_line - len(lines) - 1)


def model():
    # An owned miniature with the same line positions as the studied tree.
    main = pad(["*KEYWORD", "*PARAMETER", "RtEnd,5.0", "*PARAMETER_EXPRESSION",
                "R   dtPlot       TEnd/100.0", "*INCLUDE", "includes.k"], 80)
    main += ["*CONTROL_TERMINATION", "$", "     &tEnd"]
    main = pad(main, 133) + ["*DATABASE_BINARY_D3PLOT", "$", "&dtPlot", "*END"]
    mat = pad(["*KEYWORD"], 149)
    mat += ["*PART", "$", "test", "$", "        10        10        10",
            "*SECTION_SOLID", "$", "        10         1", "*MAT_PLASTIC_KINEMATIC", "$",
            "        10   7.85e-6     210.0       0.3      0.18     0.672", "*END"]
    return {
        edits.MAIN: ("\n".join(main) + "\n").encode(),
        edits.TARGET: ("\n".join(mat) + "\n").encode(),
        "includes.k": b"*INCLUDE\ncontrol_explicit.k\n*INCLUDE\nbolted_connection_a.k\n",
        "control_explicit.k": b"$ blank\r\n\r\n$ untouched\r\n",
    }


@pytest.fixture
def source(tmp_path, monkeypatch):
    tree = model()
    base = tmp_path / "input"
    base.mkdir()
    for key, body in tree.items():
        (base / key).write_bytes(body)
    monkeypatch.setattr(edits, "SOURCE", edits.digests(tree))
    return base / edits.MAIN


def test_round_trip_through_the_compact_mcp_entry(source, tmp_path):
    pytest.importorskip("ansys.dyna.core")
    output = tmp_path / "result"
    report = asyncio.run(edits.run(source, output, 0.19))
    assert report == json.loads((output / "report.json").read_bytes())
    assert report["status"] == "host_only" and report["version"] is None and not report["saves"]
    assert [(r["operation"], r["line"]) for r in report["edits"]] == [
        ("set", 159), ("insert", 157), ("delete", 157)
    ]
    first, added, last = [r["sha256"] for r in report["edits"]]
    assert first == last and first[edits.TARGET] != added[edits.TARGET]
    assert all(added[k] == first[k] == edits.SOURCE[k] for k in edits.SOURCE if k != edits.TARGET)
    assert report["rejected"]["dangling"] == dict(
        kind="material", id=10, keyword="*PART", file=edits.TARGET, line=153, field="mid", row=10)
    assert [(p["token"], p["source"], p["value"]) for p in report["parameters"]] == [
        ("&tEnd", "5.0", 5.0), ("&dtPlot", "TEnd/100.0", 0.05)
    ]
    assert edits.files(source.parent) == model()
    with pytest.raises(FileExistsError):
        asyncio.run(edits.run(source, output, 0.19))


@pytest.mark.parametrize("change", ["neighbor", "comment", "width", "newline", "include", "main", "missing"])
def test_rejects_off_target_bytes(change):
    old = model()
    updated = old[edits.TARGET].replace(b"0.18", b"0.19")
    after = {**old, edits.TARGET: updated}
    edits.verify_edit(old, after, "set", .19)
    if change == "neighbor":
        after[edits.TARGET] = updated.replace(b"0.672", b"0.673")
    if change == "comment":
        after[edits.TARGET] = updated.replace(b"$", b"$ more", 1)
    if change == "width":
        after[edits.TARGET] = updated.replace(b" 0.19", b"0.19")
    if change == "newline":
        after[edits.TARGET] = updated.replace(b"\n", b"\r\n")
    if change == "include":
        after["control_explicit.k"] = after["control_explicit.k"].replace(b"\r", b"")
    if change == "main":
        after[edits.MAIN] += b"\n"
    if change == "missing":
        del after["includes.k"]
    with pytest.raises(ValueError):
        edits.verify_edit(old, after, "set", .19)


@pytest.mark.parametrize("change", [
    "wrong_id", "offset", "width", "extra", "duplicate", "bad_title",
    "prefix_only", "wrong_column", "shifted_column", "dropped_unused", "comment_crlf", "same_value",
])
def test_fixed_width_insert_and_delete_are_exact_inverses(change):
    old = model()
    header = b"*MAT_ELASTIC\n$#     mid        ro         e        pr        da        db    unused\n"
    values = b"       901  7.85e-06     210.0       0.3\n"
    new = old[edits.TARGET].replace(b"*MAT_PLASTIC_KINEMATIC", header + values + b"*MAT_PLASTIC_KINEMATIC")
    after = {**old, edits.TARGET: new}
    edits.verify_edit(old, after, "insert", .19)
    edits.verify_edit(after, old, "delete", .19)
    if change == "wrong_id":
        new = new.replace(b"901", b"902")
    if change == "offset":
        new = new.replace(header + values, b"").replace(b"*PART", header + values + b"*PART")
    if change == "width":
        new = new.replace(values, values[1:])
    if change == "extra":
        new += b"\n"
    if change == "duplicate":
        new = new.replace(header, header + values + header)
    if change == "bad_title":
        new = new.replace(b"*MAT_ELASTIC\n", b"*MAT_RIGID\n")
    if change == "prefix_only":
        new = new.replace(header, b"*MAT_ELASTIC\n$#   fields\n")
    if change == "wrong_column":
        new = new.replace(header, header.replace(b"ro", b"pr"))
    if change == "shifted_column":
        new = new.replace(header, header.replace(b" ro ", b"ro  "))
    if change == "dropped_unused":
        new = new.replace(header, header.replace(b"    unused", b""))
    if change == "comment_crlf":
        new = new.replace(header, header[:-1] + b"\r\n")
    if change == "same_value":
        new = new.replace(values, values.replace(b"210.0", b"  210"))
    assert new != after[edits.TARGET]
    after[edits.TARGET] = new
    with pytest.raises(ValueError):
        edits.verify_edit(old, after, "insert", .19)
    with pytest.raises(ValueError):
        edits.verify_edit(after, old, "delete", .19)


@pytest.mark.parametrize("value", [True, "0.19", -5, 0, .18, float("nan"), float("inf")])
def test_invalid_yield_cannot_start_a_job(source, tmp_path, value):
    output = tmp_path / "no"
    with pytest.raises(ValueError, match="SIGY"):
        asyncio.run(edits.run(source, output, value))
    assert not output.exists()


def test_source_and_destination_checks_precede_the_server(source, tmp_path):
    with pytest.raises(ValueError, match="separate"):
        asyncio.run(edits.run(source, source.parent / "inside", .19))
    source.write_bytes(source.read_bytes().replace(b"TEnd/100.0", b"TEnd/101.0"))
    with pytest.raises(ValueError, match="revision"):
        asyncio.run(edits.run(source, tmp_path / "changed", .19))
    assert not (tmp_path / "changed").exists()
