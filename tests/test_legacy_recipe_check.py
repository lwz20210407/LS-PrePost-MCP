"""Verify the real compatibility dispatch up to the execution boundary, without a native executable."""

import asyncio
import json
from pathlib import Path

import pytest

from examples.workflows import legacy_recipe_check as client
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setattr(Settings, "native_executable", lambda *_: pytest.fail("Native execution forbidden"))
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    return Service(Settings(tmp_path))


def old_file(service, target, defaults):
    spec, code, _, _ = client.load_recipe(client.ROOT / target / "recipe.yaml")
    created = service.create_native_macro(
        "legacy example",
        spec.channel,
        code,
        defaults,
        [o.model_dump() for o in spec.outputs],
        spec.expected_counts,
    )
    return spec, code, Path(created["artifacts"][0]["path"])


@pytest.mark.parametrize(
    "target,defaults,overrides",
    [
        ("box_mesh", dict(width=5, height=3, depth=4), {}),
        ("box_mesh", dict(width=5, height=3, depth=4), dict(width=1.25, height=6)),
        ("node_distance", dict(start_id=13, end_id=29), dict(end_id=42)),
    ],
)
def test_old_alias_json_route_and_bundled_id_prepare_identical_bytes(
    service, tmp_path, monkeypatch, target, defaults, overrides
):
    spec, code, legacy = old_file(service, target, defaults)
    source = legacy.read_bytes()
    old, _ = client.read_source(legacy)
    effective, rendered = client.project(old, spec, code, overrides)
    assert effective == {**defaults, **overrides}
    records = []

    class StopBeforeExecution(Exception):
        pass

    def stop(job, token, *args, **kwargs):
        result = service.jobs.get(job)
        assert result["status"] == "prepared" and result["data"]["sha256"] == token
        assert result["data"]["rendered_source"] == rendered
        folder = Path(result["job_directory"])
        records.append(
            (
                json.loads((folder / "contract.json").read_bytes()),
                (folder / result["data"]["program"]).read_bytes(),
            )
        )
        raise StopBeforeExecution

    monkeypatch.setattr(service, "execute_native_program", stop)
    model = str(tmp_path / "unused.k") if spec.requires_model else None
    for operation, reference, parameters in (
        (service.run_native_macro, str(legacy), overrides),
        (service.run_recipe, str(legacy), overrides),
        (service.run_recipe, target, effective),
    ):
        with pytest.raises(StopBeforeExecution):
            operation(reference, parameters, model=model)
    assert len(records) == 3 and records[0] == records[1] == records[2]
    assert legacy.read_bytes() == source and not list(tmp_path.rglob("engine-result.json"))


@pytest.mark.parametrize(
    "field,value",
    [
        ("language", "python"),
        ("code", "new"),
        ("outputs", []),
        ("expected_counts", dict(nodes=9)),
        ("dependencies", [dict(name="asset")]),
        ("schema_version", True),
        ("kind", "macro"),
        ("external", True),
        ("defaults", dict(width=True, height=1, depth=1)),
        ("defaults", dict(width=2)),
        ("defaults", dict(width=-1, height=2, depth=3)),
    ],
)
def test_inexact_contract_rejected_before_staging(service, tmp_path, field, value):
    _, _, source = old_file(service, "box_mesh", dict(width=5, height=3, depth=4))
    payload = json.loads(source.read_bytes())
    payload[field] = value
    data = json.dumps(payload).encode()
    source.write_bytes(data)
    out = tmp_path / "invalid"
    with pytest.raises(ValueError):
        asyncio.run(client.run(out, source))
    assert source.read_bytes() == data and not out.exists()


@pytest.mark.parametrize(
    "override", [dict(random=3), dict(width=0), dict(depth=float("inf")), dict(height=True)]
)
def test_override_preserves_stricter_target_schema(service, tmp_path, override):
    _, _, source = old_file(service, "box_mesh", dict(width=5, height=3, depth=4))
    out = tmp_path / "invalid"
    with pytest.raises(ValueError):
        asyncio.run(client.run(out, source, override))
    assert not out.exists()


def test_duplicate_keys_are_never_silently_collapsed(tmp_path):
    source = tmp_path / "macro.json"
    source.write_bytes(b'{"width":1,"width":2}')
    with pytest.raises(ValueError, match="Duplicate"):
        client.read_source(source)
