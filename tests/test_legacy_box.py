"""Offline checks for the archived width-only migration. Native execution is never permitted."""

import asyncio
import hashlib
import json
import re
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

from examples.workflows import legacy_box as box
from examples.workflows import legacy_recipe_check as strict
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setattr(Settings, "native_executable", lambda *_: pytest.fail("Unexpected native execution"))
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)

    @asynccontextmanager
    async def connect(work, profile):
        yield Service(Settings(work))

    async def call(service, profile, operation, **kwargs):
        assert operation in {"find_recipe", "create_native_macro", "prepare_native_program"}
        return getattr(service, operation)(**kwargs)

    monkeypatch.setattr(box, "connect", connect)
    monkeypatch.setattr(box, "call", call)
    monkeypatch.setattr(strict, "call", call)
    return Service(Settings(tmp_path / "input"))


@pytest.fixture
def legacy(local):
    created = local.create_native_macro(**box.archived_request())
    return Path(created["artifacts"][0]["path"])


def test_archived_defaults_and_saved_override_without_rewriting(local, tmp_path):
    first = tmp_path / "first"
    base = asyncio.run(box.migrate(first, archive_example=True))
    (legacy,) = first.rglob("macro.json")
    old, original = strict.read_source(legacy)
    spec, code, *_ = box.load_recipe(box.TARGET)
    with pytest.raises(ValueError, match="source text differs"):
        strict.project(old, spec, code, {})
    second = tmp_path / "second"
    changed = asyncio.run(box.migrate(second, legacy=legacy, width=7.25, profile="full"))
    for folder, record, width in ((first, base, 5), (second, changed, 7.25)):
        args = json.loads((folder / "run_recipe.json").read_bytes())
        assert (
            args
            == record["request"]
            == dict(recipe="box_mesh", parameters=dict(width=width, height=3, depth=4))
        )
        assert record["legacy_defaults"] == {"width": 5}
        assert record["legacy_sha256"] == original == strict.digest(legacy)
        assert record["output_mapping"] == {"box.k": "mesh.k"}
        assert json.loads((folder / "migration.json").read_bytes()) == record
        assert not record["native_executed"] and not (folder / "mesh.k").exists()
        old_program, target_program = record["prepared"]
        assert old_program["sha256"] != target_program["sha256"]
        for program, name in ((old_program, "mesh.k"), (target_program, "box.k")):
            job = folder / "work/jobs" / program["job_id"]
            commands = (job / "program.cfile").read_text(encoding="ascii").splitlines()
            assert commands == [
                f"meshing boxsolid create 0 0 0 {width} 3 4 1 1 1 0",
                "meshing boxsolid accept 1 1 1 boxsolid",
                f'save keyword "{name}"',
            ]
    assert base["prepared"][0]["sha256"] != changed["prepared"][0]["sha256"]
    assert not list(tmp_path.rglob("engine-result.json"))


def test_exported_arguments_prepare_the_real_recipe(local, legacy, tmp_path, monkeypatch):
    output = tmp_path / "output"
    record = asyncio.run(box.migrate(output, legacy=legacy, width=11))
    args = json.loads((output / "run_recipe.json").read_bytes())

    class StopHere(Exception):
        pass

    def audit(job_id, token, *args, **kwargs):
        job = local.jobs.get(job_id)
        path = Path(job["job_directory"])
        assert job["status"] == "prepared"
        assert token == record["prepared"][1]["sha256"] == strict.digest(path / "program.cfile")
        contract = json.loads((path / "contract.json").read_bytes())
        assert contract["outputs"] == [dict(name="box.k", kind="keyword")]
        assert contract["expected_counts"] == {"nodes": 8, "elements": 1}
        raise StopHere

    monkeypatch.setattr(local, "execute_native_program", audit)
    with pytest.raises(StopHere):
        local.run_recipe(**args)


@pytest.mark.parametrize(
    "field,value",
    [
        ("language", "scl"),
        ("code", box.LEGACY + "exit\n"),
        ("code", box.LEGACY.replace(" 3 4 ", " 4 3 ")),
        ("code", box.LEGACY.replace("mesh.k", "other.k")),
        ("code", box.LEGACY.replace("{{width}}", "{{size}}")),
        ("code", box.LEGACY.replace("accept 1", "accept 2")),
        ("outputs", [dict(name="box.k", kind="keyword")]),
        ("outputs", [dict(name="../mesh.k", kind="keyword")]),
        ("expected_counts", dict(nodes=8, elements=True)),
        ("name", " "),
        ("dependencies", [dict(name="external")]),
        ("defaults", {"width": 5, "height": 3}),
        ("defaults", {"width": 0}),
        ("schema_version", 2),
    ],
)
def test_other_shapes_rejected_even_with_valid_override(legacy, tmp_path, field, value):
    data = json.loads(legacy.read_bytes())
    data[field] = value
    content = json.dumps(data).encode()
    legacy.write_bytes(content)
    out = tmp_path / "forbidden"
    with pytest.raises(ValueError):
        asyncio.run(box.migrate(out, legacy=legacy, width=5))
    assert legacy.read_bytes() == content and not out.exists()


@pytest.mark.parametrize("value", [0, -1, 1.0e-5, 1_000_001, float("nan"), float("inf"), True, "5"])
def test_override_must_be_a_valid_recipe_number(legacy, tmp_path, value):
    out = tmp_path / "invalid"
    with pytest.raises(ValueError):
        asyncio.run(box.migrate(out, legacy=legacy, width=value))
    assert not out.exists()


def test_new_output_required_and_duplicate_keys_rejected(legacy, tmp_path):
    with pytest.raises(FileExistsError):
        asyncio.run(box.migrate(tmp_path, legacy=legacy))
    legacy.write_text('{"width":1,"width":5}', encoding="utf8")
    with pytest.raises(ValueError, match="Duplicate"):
        asyncio.run(box.migrate(tmp_path / "out", legacy=legacy))


@pytest.mark.parametrize("fault", ["none", "artifact", "legacy", "existing"])
def test_publish_only_the_verified_artifact(legacy, tmp_path, monkeypatch, fault):
    out = tmp_path / "run"
    executable = tmp_path / "unused.exe"
    payload = b"mock verified output\n"

    async def mesh(args, discovery):
        assert args.dimensions == (6, 3, 4) and args.native_executable == executable
        assert discovery["recipe"]["id"] == "box_mesh"
        source = args.output / "work/jobs/demo/box.k"
        source.parent.mkdir(parents=True)
        source.write_bytes(payload)
        identity = strict.digest(source)
        if fault == "legacy":
            legacy.write_bytes(b"{}")
        if fault == "artifact":
            source.write_bytes(b"changed")
        if fault == "existing":
            (out / "mesh.k").write_bytes(b"existing")
        return dict(job_id="a" * 32, path=str(source), sha256=identity, nodes=8, solids=1)

    monkeypatch.setattr(box.client, "mesh", mesh)
    run = box.migrate(out, legacy=legacy, width=6, executable=executable)
    alias = out / "mesh.k"
    if fault == "none":
        result = asyncio.run(run)
        assert result["native_executed"] and result["mesh"]["sha256"] == strict.digest(alias)
        assert alias.read_bytes() == payload
    else:
        with pytest.raises(FileExistsError if fault == "existing" else ValueError):
            asyncio.run(run)
        assert not (out / "migration.json").exists()
        if fault == "existing":
            assert alias.read_bytes() == b"existing"
        else:
            assert not alias.exists()


def test_portable_native_migration_receipts():
    """Bind the eight native results to the recorded input, client and prepared commands."""
    path = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/a08-legacy-box/observations.json"

    def sha(content):
        return hashlib.sha256(content.encode("utf8")).hexdigest()

    raw = path.read_text(encoding="utf8")
    assert sha(raw) == "09d0fc0a9a11056f4fb2e39eacd458d90b7f0e1a484df6468eda349f1042b0fd"
    evidence = json.loads(raw)
    assert evidence["commit"] == "2a14d590cf132060ef9278d535a6fa5f024a17b4"
    assert evidence["client_sha256"] == sha(Path(box.__file__).read_text(encoding="utf8"))
    assert evidence["legacy_executed"] is False and evidence["native_recipe"] == "box_mesh"
    assert evidence["launch_mode"] == "c" and evidence["graphics"] is False
    rows = evidence["rows"]
    assert len(rows) == 8
    assert {(r["file_version"], r["profile"]) for r in rows} == {
        (f"4.{version}.0.1", profile) for version in range(10, 14) for profile in ("compact", "full")
    }
    jobs = [r["job_id"] for r in rows] + [p["job_id"] for r in rows for p in r["prepared"]]
    assert len(jobs) == len(set(jobs)) == 24
    assert all(re.fullmatch("[a-f0-9]{32}", job) for job in jobs)
    assert len({r["legacy_sha256"] for r in rows}) == 1
    old = box.archived_request()
    for row in rows:
        archive = row["profile"] == "compact"
        width = 5 if archive else 7.25
        assert row["source"] == ("archived_request" if archive else "saved_json")
        assert row["width"] == width and row["volume_model_units_cubed"] == 12 * width
        assert row["corners"] == 8 and row["solids"] == 1
        for key in (
            "mesh_sha256",
            "legacy_sha256",
            "recipe_receipt_sha256",
            "engine_receipt_sha256",
            "native_echo_sha256",
        ):
            assert re.fullmatch("[a-f0-9]{64}", row[key])
        _, rendered, _, _ = box.convert(old, width=width)
        first, second = row["prepared"]
        assert first["sha256"] == sha(box.render(old["code"], {"width": width}))
        assert second["sha256"] == sha(rendered.replace("\r\n", "\n").replace("\n", "\r\n"))
