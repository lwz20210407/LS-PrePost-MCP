"""SPCFORC admission belongs to the central capability table, without wider policy changes."""

import pytest

from ls_prepost_mcp.native import versions


def resource(version="4.13.0.1", **changes):
    return dict(dict(file_version=version, product_version=version, fixed_file_version=version,
                     product_name="LS-PrePost"), **changes)


def test_spcforc_capability_is_explicit_and_not_inferred_from_batch_or_policy():
    supported = {family for family, policy in versions.CAPABILITIES.items()
                 if policy.get("spcforc_ascii_curves", False)}
    assert supported == {"4.13", "4.10"}
    assert versions.CAPABILITIES["4.8"]["batch"] is True
    assert versions.CAPABILITIES["4.8"].get("spcforc_ascii_curves", False) is False


@pytest.mark.parametrize("version", ["4.13.0.1", "4.10.0.1"])
def test_known_spcforc_resource_uses_dedicated_capability(monkeypatch, version):
    monkeypatch.setattr(versions, "read_version_resource", lambda _: resource(version))
    result = versions.require_spcforc_ascii_curves("owned-native.exe")
    assert result["file_version"] == version and result["version_source"] == "file_version_resource"
    assert result["spcforc_ascii_curves"] is True and result["batch"] is True
    assert result["runtime_verified"] is False  # Policy admission is not a Native run.


@pytest.mark.parametrize("version", ["4.8.0.1", "9.0.0.1"])
def test_unknown_or_unverified_batch_family_does_not_gain_spcforc(monkeypatch, version):
    monkeypatch.setattr(versions, "read_version_resource", lambda _: resource(version))
    assert versions.require_capability("owned-native.exe", "batch")["batch"] is True
    with pytest.raises(ValueError, match="SPCFORC.*file version resource"):
        versions.require_spcforc_ascii_curves("owned-native.exe")


@pytest.mark.parametrize("executable", ["lsprepost4.13.exe", "lsprepost4.10.exe", "owned-native.exe"])
def test_spcforc_rejects_path_hints_without_file_resources(monkeypatch, executable):
    monkeypatch.setattr(versions, "read_version_resource", lambda _: None)
    with pytest.raises(ValueError, match="SPCFORC.*file version resource"):
        versions.require_spcforc_ascii_curves(executable)


def test_410_fixed_resource_subset_does_not_enable_beam_or_queue(monkeypatch):
    monkeypatch.setattr(versions, "read_version_resource",
                        lambda _: resource("4.10.0.1", fixed_file_version="4.9.0.1"))
    result = versions.require_spcforc_ascii_curves("owned-native.exe")
    assert result["policy"] == "regression_subset" and result["resource_conflict"] is True
    assert result["resource_string_conflict"] is False and result["spcforc_ascii_curves"] is True
    with pytest.raises(ValueError, match="4.13"):
        versions.require_beam_axial_history("owned-native.exe")
    with pytest.raises(ValueError, match="unavailable"):
        versions.require_capability("owned-native.exe", "queue_model_identity")


@pytest.mark.parametrize("change", [
    dict(file_version=None), dict(file_version="4.13.fake"), dict(file_version="4.10.0.1"),
    dict(version_source="configured_label"), dict(resource_string_conflict=True),
    dict(configured_label_conflict=True), dict(batch=False),
])
def test_spcforc_still_requires_matching_resource_and_batch_receipt(monkeypatch, change):
    profile = dict(version="4.13", version_source="file_version_resource", file_version="4.13.0.1",
                   batch=True, resource_string_conflict=False, configured_label_conflict=False)
    profile.update(change)
    calls = []

    def capability(executable, name):
        calls.append((executable, name))
        return profile

    monkeypatch.setattr(versions, "require_capability", capability)
    with pytest.raises(ValueError, match="SPCFORC.*file version resource"):
        versions.require_spcforc_ascii_curves("owned-native.exe")
    assert calls == [("owned-native.exe", "batch")]


def test_spcforc_flag_is_a_central_deny_without_changing_other_batch_consumers(monkeypatch):
    monkeypatch.setattr(versions, "read_version_resource", lambda _: resource())
    monkeypatch.setitem(versions.CAPABILITIES["4.13"], "spcforc_ascii_curves", False)
    with pytest.raises(ValueError, match="SPCFORC.*file version resource"):
        versions.require_spcforc_ascii_curves("owned-native.exe")
    assert versions.require_capability("owned-native.exe", "batch")["batch"] is True
    assert versions.require_beam_axial_history("owned-native.exe")["beam_axial_history"] is True
