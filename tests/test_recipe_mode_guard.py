"""Only the observed, exact bundled recipe + file version + launch mode can be blocked."""

import pytest

from ls_prepost_mcp.automation import recipes
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.test_recipes_native import run_probe


class ReachedScript(Exception):
    """Stop before the driver, including on intentionally allowed paths."""


@pytest.fixture
def service(tmp_path, monkeypatch):
    instance = Service(Settings(tmp_path, None, (recipes.ROOT,)))

    def stop(*args, **kwargs):
        raise ReachedScript(kwargs["launch_mode"])

    monkeypatch.setattr(instance, "run_script", stop)
    return instance


def installed(monkeypatch, version, source="file_version_resource"):
    # 4.11's fixed resource is stale. The file version is the observation key.
    monkeypatch.setattr(recipes, "profile", lambda _: dict(
        version_source=source, file_version=version, fixed_file_version="4.9.0.1",
        version="4.11", product_version="4.11.0.1",
    ))


@pytest.mark.parametrize("version", ["4.10.0.1", "4.11.0.1", "4.12.0.1", "4.13.0.1"])
def test_known_snapshot_failure_preflight_and_explicit_default(service, monkeypatch, version):
    installed(monkeypatch, version)
    row, = service.find_recipe("snapshot", task_id="A08", limit=1)
    assert row["id"] == row["reference"] == "snapshot"
    assert row["installed_launch_modes"] == dict(file_version=version, c="verified", runc="failed")
    for ref in ("snapshot", str(recipes.ROOT / "snapshot/recipe.yaml")):
        with pytest.raises(ValueError, match="recorded failure") as exc:
            service.run_recipe(ref, model="input.k", launch_mode="runc")
        message = str(exc.value)
        assert version in message and "snapshot" in message and "launch_mode='runc'" in message
        assert "explicitly selecting launch_mode='c'" in message
    assert not service.jobs.root.exists()
    with pytest.raises(ReachedScript, match="^c$"):
        service.run_recipe("snapshot", model="input.k")
    with pytest.raises(ReachedScript, match="^runc$"):
        service.run_recipe("node_coordinates", model="input.k", launch_mode="runc")


@pytest.mark.parametrize("version,source", [
    (None, "file_version_resource"), ("4.11.0.9", "file_version_resource"),
    ("4.11.0.1", "path_hint"), ("4.11.0.1", "configured_label"),
])
def test_unobserved_build_and_labels_do_not_inherit_mode_failure(service, monkeypatch, version, source):
    installed(monkeypatch, version, source)
    row = service.find_recipe("snapshot", limit=1)[0]
    assert row["installed_launch_modes"]["runc"] == "unverified"
    with pytest.raises(ReachedScript, match="^runc$"):
        service.run_recipe("snapshot", model="input.k", launch_mode="runc")


def test_no_fallback_when_alternative_not_verified(service, monkeypatch):
    installed(monkeypatch, "4.11.0.1")
    spec, *_ = recipes.load_recipe(recipes.ROOT / "box_mesh/recipe.yaml")
    spec.execution_modes["c_nographics"]["by_version"]["4.11.0.1"] = "failed"
    spec.execution_modes["runc"].pop("by_version")
    with pytest.raises(ValueError, match="launch_mode='c'") as exc:
        recipes._check_recipe_mode(spec, recipes.profile(None), "c")
    assert "runc" not in str(exc.value)


def test_offline_discovery_with_unreadable_resources(service, monkeypatch):
    def inaccessible(_):
        raise OSError("unavailable")

    monkeypatch.setattr(recipes, "profile", inaccessible)
    row = service.find_recipe("node_coordinates", limit=1)[0]
    assert row["reference"] == "node_coordinates"
    assert row["installed_launch_modes"] == dict(file_version=None, c="unverified", runc="unverified")


def test_native_fixture_preserves_the_failure_guard(service, monkeypatch, tmp_path):
    installed(monkeypatch, "4.11.0.1")
    with pytest.raises(pytest.skip.Exception, match="blocked before native launch"):
        run_probe(service, tmp_path, "snapshot", "runc")
    with pytest.raises(ValueError, match="recorded failure"):
        service.run_recipe("snapshot", model="input.k", launch_mode="runc")


@pytest.mark.parametrize("query", ["", "Block Mesher"])
def test_search_keeps_original_contract_and_does_not_probe_the_installation(service, monkeypatch, query):
    def unexpected(_):
        pytest.fail("Broad discovery must not read an executable")

    monkeypatch.setattr(recipes, "profile", unexpected)
    rows = service.find_recipe(query, task_id="A08", channel="cfile", limit=50)
    assert rows and all("installed_launch_modes" not in row for row in rows)
    spec, *_ = recipes.load_recipe(recipes.ROOT / "box_mesh/recipe.yaml")
    assert dict(spec.model_dump(mode="json"), reference="box_mesh", tier="T2") in rows
