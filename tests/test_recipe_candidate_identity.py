"""A07/A08. A candidate ID must never discover another job by word similarity."""

import hashlib
import json
from pathlib import Path

import pytest
import yaml

from ls_prepost_mcp.automation.recipes import ROOT
from ls_prepost_mcp.compact_server import CompactTools
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.server import build_server
from ls_prepost_mcp.service import Service
from tools.migrate_legacy_recipe import migrate


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setenv("LSPP_ALLOWED_ROOTS", str(tmp_path))
    instance = Service(Settings(tmp_path))
    monkeypatch.setattr(instance, "run_script", lambda *a, **kw: pytest.fail("Discovery ran a script"))
    return instance


def query(service, recipe_id, task="A07", limit=1):
    return service.find_recipe(
        query=recipe_id, task_id=task, channel="cfile", include_candidates=True, limit=limit
    )


def test_identical_recording_names_resolve_to_the_requested_job_only(tmp_path, service):
    targets = {}
    path = tmp_path / "capture.cfile"
    for node in [23, 37, 41]:
        path.write_text(f"measure dist N11 N{node}\n", encoding="ascii")
        result = service.record_to_recipe(str(path))
        targets["recorded_" + result["job_id"]] = (node, result["data"]["recipe"])
    for recipe_id in sorted(targets, reverse=True):
        node, reference = targets[recipe_id]
        (found,) = query(service, " " + recipe_id.upper() + " ", limit=50)
        assert found["id"] == recipe_id and found["reference"] == reference
        assert found["tier"] == "candidate" and "installed_launch_modes" not in found
        assert found["parameters"]["properties"]["end_id"]["default"] == node
        assert not service.find_recipe(recipe_id, task_id="A07")
    assert not query(service, "recorded_" + "0" * 32)
    assert not query(service, max(targets), task="A08")
    assert len(query(service, "recorded", limit=50)) == 3


def test_legacy_and_migrated_ids_do_not_match_similar_records(service):
    records = {}
    for width in (1, 2):
        result = service.create_native_macro("legacy box", "cfile", "mesh {{width}}", {"width": width})
        path = Path(result["job_directory"]) / "macro.json"
        records["user-" + path.parent.name] = str(path)
        converted = service.jobs.root / f"case{width}"
        migrated = migrate(path, converted)
        records[migrated["recipe_id"]] = str(converted / "recipe.yaml")
    compact = CompactTools(service)
    for recipe_id, reference in records.items():
        args = dict(query=recipe_id, include_candidates=True, task_id="A08", channel="cfile", limit=50)
        (found,) = compact.lspp_run_operation("find_recipe", args, "direct")
        assert found["id"] == recipe_id and found["reference"] == reference
        assert found["tier"] == "candidate" and "installed_launch_modes" not in found
    assert not query(service, "legacy_" + "0" * 20, task="A08")
    assert not query(service, "user-" + "0" * 32, task="A08")
    assert len(query(service, "legacy box", task="A08", limit=50)) >= 4


def test_workspace_copy_cannot_displace_the_exact_bundled_recipe(service):
    source = ROOT / "node_distance"
    candidate = service.jobs.root / "custom"
    candidate.mkdir(parents=True)
    spec = yaml.safe_load((source / "recipe.yaml").read_bytes())
    spec["name"] = "Unverified node_distance clone"
    (candidate / "recipe.yaml").write_text(json.dumps(spec), encoding="ascii")
    (candidate / spec["template"]).write_bytes((source / spec["template"]).read_bytes())
    hits = service.find_recipe("node_distance", channel="scl", task_id="A08", include_candidates=True)
    assert hits[0]["tier"] == "T2" and hits[0]["reference"] == "node_distance"
    assert "installed_launch_modes" in hits[0]
    clone, = [row for row in hits if row["tier"] == "candidate"]
    assert "installed_launch_modes" not in clone and clone["reference"] == str(candidate / "recipe.yaml")


def recorded(tmp_path, service):
    raw = tmp_path / "distance.cfile"
    raw.write_bytes(b"top\r\nmeasure dist N11 N23\r\ngenselect clear\r\n")
    return service.record_to_recipe(str(raw), expected_counts={"nodes": 6})["data"]


def test_mcp_passes_the_reviewed_bytes_to_run_script(tmp_path, service, monkeypatch):
    recorded_data = recorded(tmp_path, service)
    observed = []

    def inspect(channel, program, **options):
        observed.append((channel, program, options))
        return JobResult(operation="run_script", status="unverified").model_dump(mode="json")

    monkeypatch.setattr(service, "run_script", inspect)
    args = dict(recipe=recorded_data["recipe"], model="trusted.k", parameters={"end_id": 53},
                review_sha256=recorded_data["review_sha256"])
    result = CompactTools(service).lspp_run_operation("run_recipe", args, "direct")
    ((channel, program, options),) = observed
    assert channel == "cfile" and program == "measure dist N11 N53\r\ngenselect clear\r\n"
    assert options["expected_counts"] == {"nodes": 6}
    assert result["status"] == "unverified"
    assert result["data"]["recipe"]["review_sha256"] == recorded_data["review_sha256"]
    assert result["data"]["recipe"]["origin"] == "user_definition_unverified"


@pytest.mark.parametrize("changed", ["template", "definition", "line_ending", "wrong_pin", "dependency"])
def test_reviewed_recording_rejects_changes_before_dispatch(tmp_path, service, changed):
    data = recorded(tmp_path, service)
    path = Path(data["recipe"])
    template = path.with_name("template.cfile")
    digest = data["review_sha256"]
    if changed == "template":
        template.write_bytes(template.read_bytes().replace(b"clear", b"other"))
    elif changed == "definition":
        path.write_bytes(path.read_bytes().replace(b"nodes: 6", b"nodes: 8"))
    elif changed == "line_ending":
        template.write_bytes(template.read_bytes().replace(b"\r\n", b"\n"))
    elif changed == "wrong_pin":
        digest = "1" * 64
    else:
        spec = yaml.safe_load(path.read_bytes())
        spec["dependencies"] = [dict(path="extra", name="extra")]
        path.write_bytes(yaml.safe_dump(spec).encode())
        digest = hashlib.sha256(path.read_bytes() + b"\0" + template.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match=r"review"):
        service.run_recipe(str(path), model="trusted.k", review_sha256=digest)
    assert list(service.jobs.root.iterdir()) == [path.parent]


@pytest.mark.parametrize("reference", ["installed:abc", "model:abc", "box_mesh", "macro.json"])
def test_no_route_silently_ignores_a_review_digest(service, reference):
    with pytest.raises(ValueError, match="review_sha256"):
        service.run_recipe(reference, review_sha256="1" * 64)
    assert not service.jobs.root.exists()


def test_both_profiles_reject_misspelled_or_malformed_digest_before_dispatch(tmp_path, service):
    args = dict(recipe="capture.yaml", model="input.k", parameters={"start_id": 37})
    full = build_server(Settings(tmp_path), "full")._tool_manager.get_tool("run_recipe")
    compact = CompactTools(service)
    schema = compact.lspp_describe_operation("run_recipe")["input_schema"]
    assert schema["additionalProperties"] is full.parameters["additionalProperties"] is False
    assert schema["properties"] == full.parameters["properties"]
    assert full.parameters["required"] == schema["required"] == ["recipe"]
    assert full.fn_metadata.arg_model.model_validate(args).parameters == args["parameters"]
    assert compact.lspp_run_operation("run_recipe", args, "direct", preview=True)["status"] == "planned"
    for invalid in [{"review_sha265": "1" * 64}, {"review_sha256": "null"}, {"review_sha256": "A" * 64}]:
        bad = {**args, **invalid}
        with pytest.raises(ValueError):
            full.fn_metadata.arg_model.model_validate(full.fn_metadata.pre_parse_json(bad))
        with pytest.raises(ValueError):
            compact.lspp_run_operation("run_recipe", bad, "direct", preview=True)
    assert not service.jobs.root.exists()
