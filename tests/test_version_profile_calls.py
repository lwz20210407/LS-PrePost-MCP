"""I03: discovery reports conflicts; execution refuses them before dispatch."""

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.native import versions
from ls_prepost_mcp.service import Service


def resource(file="4.10.0.1", product="4.10.0.1", fixed="4.10.0.1"):
    return dict(file_version=file, product_version=product, fixed_file_version=fixed, product_name="LS-PrePost")


def test_configured_label_conflict_is_reported_and_rejected_at_dispatch(tmp_path, monkeypatch):
    executable = tmp_path / "actual410.exe"
    executable.touch()
    monkeypatch.setattr(versions, "read_version_resource", lambda _: resource())
    service = Service(Settings(tmp_path / "work", executable, profiles={"4.13": executable}))
    listing = service.list_installations()["profiles"][0]
    assert listing["capabilities"]["configured_label_conflict"] is True
    monkeypatch.setattr(Service, "probe_environment", lambda *a, **k: pytest.fail("Must reject before dispatch"))
    with pytest.raises(ValueError, match="label conflicts"):
        service.run_on_version("4.13", "probe_environment", {})
    assert not (tmp_path / "work/jobs").exists()


def test_disagreeing_resource_does_not_break_discovery_but_blocks_execution(tmp_path, monkeypatch):
    executable = tmp_path / "disagree.exe"
    executable.touch()
    monkeypatch.setattr(versions, "read_version_resource", lambda _: resource(product="4.13.0.1"))
    service = Service(Settings(tmp_path / "work", executable, profiles={"4.10": executable}))
    rows = service.list_installations()["profiles"]
    assert len(rows) == 1 and rows[0]["capabilities"]["resource_conflict"] is True
    assert versions.profile(executable)["resource_conflict"] is True
    with pytest.raises(ValueError, match="strings disagree"):
        versions.require_installation(executable)


@pytest.mark.parametrize("label", ["lspp413", "production"])
def test_named_profile_is_not_a_version_claim_and_can_dispatch(tmp_path, monkeypatch, label):
    executable = tmp_path / "actual413.exe"
    executable.touch()
    monkeypatch.setattr(versions, "read_version_resource", lambda _: resource("4.13.4", "4.13.4", "4.13.4"))
    service = Service(Settings(tmp_path / "work", executable, profiles={label: executable}))
    capabilities = service.list_installations()["profiles"][0]["capabilities"]
    assert capabilities["version"] == "4.13" and capabilities["requested_version"] is None
    assert capabilities["configured_label_conflict"] is False
    calls = []

    def probe(selected):
        calls.append(selected.settings.native_executable())
        return {"dispatched": True}

    monkeypatch.setattr(Service, "probe_environment", probe)
    assert service.run_on_version(label, "probe_environment", {}) == {
        "dispatched": True, "installation_profile": label}
    assert calls == [executable]


@pytest.mark.parametrize("label", ["production", "4.11", "4.11.0.1"])
def test_411_batch_probe_dispatched_with_named_or_numeric_label(tmp_path, monkeypatch, label):
    executable = tmp_path / "actual411.exe"
    executable.touch()
    monkeypatch.setattr(versions, "read_version_resource", lambda _: resource("4.11.0.1", "4.11.0.1", "4.9.0.1"))
    service = Service(Settings(tmp_path / "work", profiles={label: executable}))
    policy = service.list_installations()["profiles"][0]["capabilities"]
    assert policy["batch"] is True and policy["headless_only"] is True
    assert policy["resource_conflict"] is True and policy["runtime_verified"] is False
    monkeypatch.setattr(Service, "probe_environment", lambda s: {"selected": str(s.settings.native_executable())})
    assert service.run_on_version(label, "probe_environment", {}) == {
        "selected": str(executable), "installation_profile": label}


def test_named_profile_does_not_bypass_inconsistent_411_resource(tmp_path, monkeypatch):
    executable = tmp_path / "actual411.exe"
    executable.touch()
    monkeypatch.setattr(versions, "read_version_resource", lambda _: resource("4.11.0.1", "4.11.0.1", "4.13.0.1"))
    service = Service(Settings(tmp_path / "work", executable, profiles={"production": executable}))
    monkeypatch.setattr(Service, "probe_environment", lambda *_: pytest.fail("Must reject before dispatch"))
    with pytest.raises(ValueError, match="disagree"):
        service.run_on_version("production", "probe_environment", {})


def test_411_accepted_fixed_resource_cannot_bypass_version_label(tmp_path, monkeypatch):
    executable = tmp_path / "lsprepost4.13.exe"
    executable.touch()
    monkeypatch.setattr(versions, "read_version_resource", lambda _: resource("4.11.0.1", "4.11.0.1", "4.9.0.1"))
    service = Service(Settings(tmp_path / "work", profiles={"4.13": executable}))
    policy = service.list_installations()["profiles"][0]["capabilities"]
    assert policy["version"] == "4.11" and policy["configured_label_conflict"] is True
    monkeypatch.setattr(Service, "probe_environment", lambda *_: pytest.fail("Must reject before dispatch"))
    with pytest.raises(ValueError, match="label conflicts"):
        service.run_on_version("4.13", "probe_environment", {})
