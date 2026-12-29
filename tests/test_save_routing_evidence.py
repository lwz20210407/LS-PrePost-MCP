"""Real stdio save requests must fail before dispatch or plan a valid disk operation."""

import hashlib
import json
import re
from pathlib import Path

from tests.export_notice_evidence import SERVICE_NAME, check_nonexport_service

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence/p11-save-stdio"
MODEL = {"model": "mainboltaexpl.k"}
INVALID = (
    ("typo", {"expected_counts": {"node": 1}}, "literal_error"),
    ("negative", {"expected_counts": {"nodes": -1}}, "greater_than_equal"),
    ("empty", {"expected_counts": {}}, "too_short"),
    ("zero-id", {"expected_part_ids": [0]}, "greater_than_equal"),
    ("duplicate", {"expected_part_ids": [1, 1]}, "value_error"),
    ("path", {"output_dir": "should_not_exist"}, "extra_forbidden"),
)


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_save_stdio_previews_and_execution_reject_the_same_inputs_before_writing():
    path = FOLDER / "save-routing.json"
    assert digest(path) == "adc35206e9019c80edf57a172c18aaabce7b9313beb4be24d578e3f18da9a09f"
    data = json.loads(path.read_bytes())
    assert data["driver"] == "0d1f8ced682645394a438174f4a3af0e840c5f77969079050693e146d7f2c94a"
    assert data["complete_sha256"] == "9386e44bdba088c0600878468e9962e5ded1ae8f21f93bb51721608f0e446ecd"
    assert data["pin"]["head"] == "5e3412a86e86a682b83b30334c798104d2e32ad5"
    assert data["pin"]["snapshot"] == "d052d1b8054efedda0d7fae17d925ae77aa2d01fc28a3ccb81575c962405ae82"
    assert len(data["source_lf"]) == 8
    for name, token in data["source_lf"].items():
        if name == SERVICE_NAME:
            check_nonexport_service(ROOT / name, token)
        else:
            assert digest(ROOT / name) == token, name
    assert data["inputs"] == json.loads((FOLDER / "zero-counts.json").read_bytes())["input_tree"]["files"]
    assert data["input_tree_unchanged"] is True and data["native"] is False
    assert data["jobs"] == data["outputs"] == 0
    full, compact = data["rows"]["full"], data["rows"]["compact"]
    assert (len(full), len(compact)) == (8, 34)
    hashes = {row["hash"] for row in full + compact}
    assert len(hashes) == 42 and all(re.fullmatch("[0-9a-f]{64}", v) for v in hashes)
    for i, (alias, fields) in enumerate((("export_keyword", MODEL), ("checkpoint_gui_session", {"session_id": "offline"}))):
        arguments = dict(fields, output_dir="should_not_exist")
        assert full[i]["request"] == arguments and full[i]["name"] == alias
        assert compact[i]["request"] == dict(operation=alias, execution="direct", arguments=arguments)
        assert compact[i]["name"] == "lspp_run_operation"
        for row in (full[i], compact[i]):
            assert row["error"] is True and "output_dir" in row["diagnostic"]
    for row, (name, args, kind) in zip(full[2:], INVALID, strict=True):
        assert row["name"] == "save_model" and row["case"] == name + "-execute"
        assert row["request"] == {**MODEL, **args}
        _assert_error(row, args, kind)
    for op, rows in (("save_model", compact[2:18]), ("model.save_model", compact[18:])):
        _check_compact(op, rows)


def _assert_error(row, args, kind):
    assert row["error"] is True and next(iter(args)) in row["diagnostic"]
    assert f"type={kind}," in row["diagnostic"]


def _check_compact(op, rows):
    assert rows[0]["name"] == "lspp_describe_operation"
    assert all(row["name"] == "lspp_run_operation" for row in rows[1:])
    for row, mode in zip(rows[:3], ("describe", "preview", "execute"), strict=True):
        args = dict(operation=op, execution="gui", session_id="not-an-owned-session")
        if mode != "describe":
            args.update(arguments=MODEL, preview=mode == "preview")
        assert row["request"] == args and row["error"] is True
        assert "has no GUI session route" in row["diagnostic"]
        assert "no automatic batch fallback" in row["diagnostic"]
    for i, (name, args, kind) in enumerate(INVALID):
        for j, mode in enumerate(("execute", "preview")):
            row = rows[3 + 2 * i + j]
            assert row["case"] == f"{op}-{name}-{mode}"
            assert row["request"] == dict(operation=op, execution="direct", arguments={**MODEL, **args},
                                          preview=mode == "preview")
            _assert_error(row, args, kind)
    row = rows[-1]
    assert row["error"] is False
    parameters = dict(MODEL, expected_counts={"nodes": 0, "elements": 0}, expected_part_ids=[])
    assert row["request"] == dict(operation=op, execution="direct", arguments=parameters, preview=True)
    reply = row["preview"]
    assert reply["operation"] == op and reply["status"] == "planned"
    assert reply["executed"] is False and reply["arguments_valid"] is True and reply["route"] == "direct"
