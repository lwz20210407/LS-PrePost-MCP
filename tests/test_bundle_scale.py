"""No LS-PrePost process. Rebuild the candidate and prepare the two exact Python bundles."""

import asyncio
import json
import os

import pytest

from examples.workflows import bundle_scale as example
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service


@pytest.fixture
def frozen_case(tmp_path):
    work = tmp_path / "work"
    target = work / "box.k"
    work.mkdir()
    target.write_bytes(example.MODEL)
    for name, raw in example.ASSETS.items():
        file = work / "sources" / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(raw)
    service = Service(Settings(work))
    result = service.create_native_macro(**example.DEF, dependencies=example.dependencies(work / "sources"))
    legacy = example.folder(work, result["job_id"]) / "macro.json"
    (work / "sources/data/config.json").write_bytes(b'{"base":99}')
    return service, work, legacy


def test_default_mcp_preview_never_executes_the_program(tmp_path):
    root = tmp_path / "preview"
    result = asyncio.run(example.run(root))
    assert result["mode"] == "prepared" and result["version"] is None
    assert example.read(root / "prepared.json") == result
    assert not (root / "verified.json").exists()
    assert not list(root.rglob("commands.cfile")) and not list(root.rglob("value.json"))
    assert [r["profile"] for r in result["profiles"]] == ["full", "compact"]
    tokens = []
    for row in result["profiles"]:
        assert row["runs"] == [] and [x["factor"] for x in row["review"]] == [2, 4]
        tokens.append([x["token"] for x in row["review"]])
        work = root / row["profile"]
        assert len(list((work / "jobs").iterdir())) == 3
        legacy = example.folder(work, row["created"]) / "macro.json"
        assert example.frozen(work, legacy)["sha256"] == row["definition_sha256"]
    assert tokens[0] == tokens[1] and tokens[0][0] != tokens[0][1]
    if os.name == "nt":
        assert tokens[0] == list(example.TOKENS.values())


def test_known_generator_and_contract(frozen_case):
    service, work, legacy = frozen_case
    original = example.frozen(work, legacy)
    assert example.sha(example.MODEL) == "4956afdd607cfdbaa62ce4252416ed59675dd285d9bd909eb3b06360cba1a4db"
    assert (legacy.parent / "assets/data/config.json").read_bytes() == b'{"base":5}'
    assert (work / "sources/data/config.json").read_bytes() == b'{"base":99}'
    assert not (legacy.parent / "value.json").exists()
    for factor in (2, 4):
        root = legacy.parent / "assets"
        prepared = service.prepare_native_program(
            "python",
            code=example.PROGRAM,
            parameters={"factor": factor},
            outputs=example.DEF["outputs"],
            expected_counts=example.DEF["expected_counts"],
            dependencies=example.dependencies(root),
        )
        assert example.verify_prepared(work, prepared["job_id"], root, factor) == prepared["data"]["sha256"]
        assert example.frozen(work, legacy) == original
        staged = example.folder(work, prepared["job_id"])
        bad = staged / "program.py"
        bad.write_bytes(b"not reviewed")
        with pytest.raises(ValueError, match="Unreviewed"):
            example.verify_prepared(work, prepared["job_id"], root, factor)


@pytest.mark.parametrize(
    "where",
    [
        "assets/pkg/helper.py",
        "assets/pkg/__init__.py",
        "assets/data/config.json",
        "assets/pkg/helper.pyc",
        "assets/pkg/undeclared.py",
        "assets/additional.txt",
        "sources/data/config.json",
        "sources/pkg/helper.py",
        "box.k",
    ],
)
def test_detect_asset_replacement_and_undeclared_files(frozen_case, where):
    _, work, legacy = frozen_case
    example.frozen(work, legacy)
    file = (legacy.parent if where.startswith("assets/") else work) / where
    file.write_bytes(b"substituted")
    with pytest.raises(ValueError):
        example.frozen(work, legacy)


@pytest.mark.parametrize(
    "name,value",
    [
        ("code", "pass"),
        ("name", "bundle"),
        ("defaults", {"factor": 2.0}),
        ("outputs", [{"name": "replacement.json", "kind": "json"}]),
        ("expected_counts", {"nodes": True}),
        ("dependencies", []),
        ("unexpected", {}),
        ("language", "scl"),
        ("kind", "macro"),
    ],
)
def test_reject_altered_json_even_if_still_well_formed(frozen_case, name, value):
    _, work, legacy = frozen_case
    item = example.read(legacy)
    item[name] = value
    legacy.write_text(json.dumps(item), encoding="utf8")
    with pytest.raises(ValueError, match="frozen JSON"):
        example.frozen(work, legacy)


def test_duplicate_keys_and_caller_supplied_program_are_rejected(frozen_case):
    _, work, legacy = frozen_case
    legacy.write_bytes(b'{"kind":"x",' + legacy.read_bytes()[1:])
    with pytest.raises(ValueError):
        example.frozen(work, legacy)
    with pytest.raises(ValueError):
        example.check_build(legacy)


def test_refuse_overwriting_existing_output(tmp_path):
    existing = tmp_path / "unauthorized"
    existing.write_bytes(b"unchanged")
    with pytest.raises(FileExistsError):
        asyncio.run(example.run(tmp_path))
    assert existing.read_bytes() == b"unchanged"


@pytest.mark.parametrize(
    "factor,bad",
    [
        (2, b"198"),
        (4, b"396"),
        (4, b"10"),
        (2, b"true"),
        (2, b"10.0"),
        (2, b'"10"'),
        (2, b"10\n"),
    ],
)
def test_validate_exact_arithmetic_and_output_type(tmp_path, factor, bad):
    result = tmp_path / "value.json"
    result.write_bytes(bad)
    with pytest.raises(ValueError):
        example.result_value(tmp_path, factor)
    result.write_bytes(str(5 * factor).encode())
    assert example.result_value(tmp_path, factor) == 5 * factor


@pytest.mark.parametrize("factor", [True, 2.0, "2", None, 0, -1, 3, 8])
def test_only_reviewed_integer_factors_are_available(tmp_path, factor):
    with pytest.raises(ValueError):
        example.expected_contract(tmp_path, factor)


def test_archived_execution_matrix_matches_the_reviewed_contracts():
    import re
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/a08-bundle-live/native.json"
    raw = path.read_text(encoding="utf8")
    assert not re.search(r"(?<![A-Za-z])[A-Za-z]:[\\/]|\\\\|/Users/|/home/", raw)
    proof = json.loads(raw)
    assert proof["archive"] == "699453fae22e7e731af8271c9cc06b83e1bdd216"
    assert proof["blob"] == "d3eba442727e4c9a6e43c2bbfe996371be21a235"
    assert proof["working_tree_dirty"] is False and proof["mode"] == "c -nographics"
    assert proof["frozen_base"] == 5 and proof["changed_source_base"] == 99
    assert proof["model_sha256"] == example.sha(example.MODEL)
    assert proof["counts"] == dict(nodes=8, elements=1, states=1)
    assert proof["assets"] == {
        k: example.sha(data)
        for k, data in {
            "pkg/__init__.py": b"",
            "pkg/helper.py": example.HELPER.replace("\n", "\r\n").encode("ascii"),
            "data/config.json": b'{"base":5}',
        }.items()
    }
    assert proof["audit"] == dict(
        total_jobs=88, templates=8, review_jobs=16, prepared_for_execution=32, native_executions=32
    )
    assert {row["parameters"]["factor"]: row["token"] for row in proof["contracts"]} == example.TOKENS
    for row in proof["contracts"]:
        code = example.PROGRAM.replace("{{factor}}", str(row["parameters"]["factor"])).replace("\n", "\r\n")
        assert row["source_sha256"] == example.sha(code.encode("ascii"))
        assert (
            row["outputs"] == example.DEF["outputs"]
            and row["expected_counts"] == example.DEF["expected_counts"]
        )
    assert [r["version"] for r in proof["runs"]] == list(example.BUILDS)
    expected = {(op, factor) for op in example.ROUTES for factor in example.TOKENS}
    ids = []
    for run in proof["runs"]:
        assert run["exe_sha256"] == example.BUILDS[run["version"]]
        assert [r["profile"] for r in run["profiles"]] == ["full", "compact"]
        for profile in run["profiles"]:
            ids.extend([profile["created"], *profile["review"]])
            assert len(profile["review"]) == 2
            assert len(profile["runs"]) == 4
            assert {(r["route"], r["factor"]) for r in profile["runs"]} == expected
            for r in profile["runs"]:
                ids.extend((r["prepared"], r["job"]))
                assert r["value"] == r["factor"] * 5
                assert r["output_sha256"] == example.sha(str(r["value"]).encode("ascii"))
                for key in ("prepared_sha256", "engine_sha256", "reply_sha256", "manifest_sha256"):
                    assert re.fullmatch("[0-9a-f]{64}", r[key])
    assert len(ids) == len(set(ids)) == 88 and all(re.fullmatch("[0-9a-f]{32}", i) for i in ids)
