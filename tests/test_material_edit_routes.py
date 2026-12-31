"""Keep the previous cards and bind the revised MAT_098 output to the current material editor."""
import hashlib
import io
import json
import re
import subprocess
from pathlib import Path

import pytest

from examples.workflows import material_bindings
from ls_prepost_mcp import model_recipes
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service
from tests.assembly_source_evidence import check_assembly_source
from tests.material_contract_history import (
    HERE,
    ROOT,
    SOURCE,
    boundary_route,
    contact_contracts,
    control_route,
    digest,
    intermediate_route,
    property_route,
    read_route,
    reference_route,
    save_output_route,
)
from tests.material_enum_evidence import BEFORE, CARDS_PATH, before_enum_setter


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def stable(data):
    return sha(json.dumps(data, sort_keys=True).encode())


@pytest.mark.parametrize(("load", "count", "changed_count"), [
    (read_route, 1333, 11), (boundary_route, 1344, 14), (reference_route, 1349, 14), (property_route, 1353, 15),
    (control_route, 1367, 15), (save_output_route, 1381, 16),
])
def test_source_and_profile_receipts_cover_the_same_host_transaction(load, count, changed_count):
    data = load()
    assert data["count"] == count and data["raw_files"] == 112 and not data["native"] and not data["solver"]
    assert data["comparison_baseline"] == digest(HERE / "d62.json")
    prior = json.loads((HERE / "d62.json").read_bytes())
    assert prior["current"] == data["previous"] != data["current"] == data["sources_lf"][data["source"]]
    sources, old_sources = data["sources_lf"], data["prior_sources_lf"]
    assert len(sources) == 38 and len(old_sources) == 26
    active = save_output_route()["sources_lf"]
    assert active.keys() == sources.keys()
    for path, measured in active.items():
        check_assembly_source(path, measured)
    assert len(data["changed"]) == changed_count
    assert data["changed"] == sorted(k for k, v in old_sources.items() if v != sources[k])
    recipes, types, provider, identity = model_recipes.load_registry()
    _, _, _, old = contact_contracts()
    assert len(identity) == 25 and identity.keys() == data["recipe_sources"].keys()
    for name, info in identity.items():
        path = info["locator"].removeprefix("repo://")
        check_assembly_source(path, active[path])
        assert digest(ROOT / path) == info["sha256_lf"]
        assert sources[path] == data["recipe_sources"][name]["sha256_lf"]
    pins = {}
    params = dict(material_bindings.parameters("mm-t-s"))
    seen = {j["job"] for g in prior["comparison"] for j in g["jobs"]}
    assert len(seen) == 26
    outputs = calls = failures = changes = 0
    for a, b in zip(prior["comparison"], data["comparison"], strict=True):
        assert b["original_report"] == a["active_report"] != b["active_report"]
        assert b["archive"] == data["comparison_baseline"]
        assert all(b[k] == a[k] for k in ("profile", "task", "units"))
        if b["task"] == "p02":
            assert a["contact_fields"] == b["contact_fields"]
            assert a["normalized_report"] == b["normalized_report"]
        else:
            assert b["task"] == "p03" and len(b["jobs"]) == 9
        for i, (before, now) in enumerate(zip(a["jobs"], b["jobs"], strict=True)):
            assert re.fullmatch("[0-9a-f]{32}", now["job"]) and now["job"] not in seen
            seen.add(now["job"])
            assert now["compared"] == before["job"]
            assert all(now[key] == before[key] for key in ("calls", "edits", "status"))
            outputs += len(now["output"])
            calls += len(now["calls"])
            failures += now["status"] == "failed"
            changed = b["task"] == "p03" and i >= 5
            assert (now["output"] != before["output"]) == changed
            changes += changed
            if b["task"] == "p02" or i == 0:
                assert now["input"] == before["input"]
            else:
                assert now["input"] == b["jobs"][i - 1]["output"]["impact.k"]
            if b["task"] == "p03":
                key = now["reference"].split("@")[0]
                template = recipes[key]
                pin = model_recipes.pinned_reference(template, model_recipes.parameter_schema(template, types),
                                                     provider, data["recipe_sources"])
                assert now["edits"] == model_recipes._operations(template, params[key])
                assert now["reference"] == pin != before["reference"]
                assert now["transition"] == dict(previous=before["reference"], current=pin, old_sources=stable(old),
                                                 current_sources=stable(data["recipe_sources"]))
                pins[key] = pin
    assert (len(seen), outputs, calls, failures, changes) == (52, 42, 32, 2, 8)
    assert len(pins) == 9
    fingerprint = sha(json.dumps(pins, sort_keys=True, separators=(",", ":")).encode())
    rejected = data["stale_rejections"] if load is read_route else data["rejection_check"]["62"]["summary"]
    assert [r["profile"] for r in rejected] == ["full", "compact"]
    for row in rejected:
        assert row["discovery_sha"] == fingerprint and row["created_jobs"] == 0
        assert row["input"] == sha(material_bindings.fixture.fixture())
        assert row["discovered"] == row["rejected"] == 9


def mesh_guard_replay():
    path = HERE / "assembly-guard.json"
    assert digest(path) == "b491cc3d955557ef5f9ca00e877be4e2cfe2df4f0c8b5ee2776b2c0f4934b0f2"
    current = json.loads(path.read_bytes())
    assert current["previous"] == save_output_route()["head"]
    assert current["pin"] == dict(
        head="3b497c6068c2c70b976ac9592892546dedab384b", tree="b24aa2a8a5b1b4373bc6ec1ecfc644e084ff6417",
        snapshot="3e04c8da4e7e6fe5f10268387ee2007a600004e847fa8d65664a8868dc4dacf1",
        count=1407, name="cont27-captureD80",
    )
    return verified_runs(current)


def shell_segment_replay(guard):
    path = HERE / "shell-segments.json"
    assert digest(path) == "bf5dfd457e8484d63cd8823a0c42858b3227423301e9706d4d651488dc298d56"
    current = json.loads(path.read_bytes())
    assert current["previous"] == guard["pin"]["head"]
    assert current["pin"] == dict(
        head="95f7e356d56f1896468b786e1fdaf83bcbaf603b", tree="01c3a0b9f3ac588b8a129909456e875c06b63cfc",
        snapshot="b61f3dfbb2c0321bacc78f42577568bffd13661bd5d1119ccbca2e2c19f3bb2d",
        count=1444, name="cont27-captureD86",
    )
    return verified_runs(current)


def enum_field_replay(previous):
    path = HERE / "enum-fields.json"
    assert digest(path) == "8b62787facf32fe043ae421b1a35f26aa1d043866335c952ad7176164683177d"
    current = json.loads(path.read_bytes())
    assert current["previous"] == previous["pin"]["head"]
    assert current["pin"] == dict(
        head="081ffd6a2a36467ff82427853b5eeefcf9b36db4", tree="f1c4db05226f5e9c797067fe95b97f3868fd13c0",
        snapshot="f9f61a82334c974916da6aba0c3342b48f31255bdaac6b4e08daaba1016d1254",
        count=1484, name="cont27-captureD97",
    )
    return verified_runs(current)


def test_enum_history_rejects_any_other_source_change(tmp_path):
    raw = (ROOT / CARDS_PATH).read_bytes()
    path = tmp_path / "cards.py"
    path.write_bytes(raw)
    assert sha(before_enum_setter(path)) == BEFORE
    path.write_bytes(raw + b"\n")
    with pytest.raises(AssertionError):
        before_enum_setter(path)


def verified_runs(current):
    assert set(current["runs"]) == {"full", "compact"}
    assert current["unchanged"] and not current["native"] and not current["solver"]
    assert current["runs"]["full"]["bindings"] == current["runs"]["compact"]["bindings"]
    ids = set()
    for run in current["runs"].values():
        assert len(run["rows"]) == 9
        for item in run["rows"]:
            assert all(re.fullmatch("[a-f0-9]{64}", item[field])
                       for field in ("request", "response", "old_request", "old_response", "input", "output"))
            assert all(re.fullmatch(re.escape(item["key"]) + "@[a-f0-9]{64}", item[k]) for k in ("stale", "reference"))
            ids.update((item["job"], item["prior_job"]))
    assert len(ids) == 36
    return current


def test_shell_segment_pins_keep_all_material_outputs_and_bindings():
    guard = mesh_guard_replay()
    assert_same_material_outputs(guard, shell_segment_replay(guard))


def test_enum_pins_keep_all_material_outputs_and_bindings():
    guard = shell_segment_replay(mesh_guard_replay())
    assert_same_material_outputs(guard, enum_field_replay(guard))


def assert_same_material_outputs(guard, current):
    for profile, run in current["runs"].items():
        prior = guard["runs"][profile]
        assert run["bindings"] == prior["bindings"]
        for fresh, old in zip(run["rows"], prior["rows"], strict=True):
            assert fresh["key"] == old["key"]
            assert fresh["prior_job"] == old["job"] != fresh["job"]
            assert fresh["input"] == old["input"] and fresh["output"] == old["output"]
            assert fresh["stale"] == old["reference"] != fresh["reference"]


def test_material_output_diff_only_removes_unrequested_dimensional_values(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    data = save_output_route()
    prior = json.loads((HERE / "d62.json").read_bytes())
    service = Service(Settings(tmp_path / "work", allowed_roots=(tmp_path,)))
    source = tmp_path / "impact.k"
    source.write_bytes(material_bindings.fixture.fixture())
    pairs = [g for g in data["comparison"] if g["task"] == "p03"]
    previous = [g for g in prior["comparison"] if g["task"] == "p03"]
    assert [g["profile"] for g in pairs] == ["full", "compact"]
    current = mesh_guard_replay()
    for profile, group in zip(("full", "compact"), pairs, strict=True):
        jobs = group["jobs"]
        replayed = current["runs"][profile]["rows"]
        assert len(replayed) == len(jobs) == 9
        for fresh, archived in zip(replayed, jobs, strict=True):
            assert fresh["prior_job"] == archived["job"] and fresh["job"] != archived["job"]
            assert fresh["input"] == archived["input"] and fresh["output"] == archived["output"]["impact.k"]
            assert fresh["stale"] == archived["reference"] != fresh["reference"]
    latest = shell_segment_replay(current)
    fixed = enum_field_replay(latest)
    line = b"     350.0     275.0      0.36     0.022     1e+17"
    for i, (key, values) in enumerate(material_bindings.parameters("mm-t-s")):
        record = pairs[0]["jobs"][i]
        assert record["reference"].split("@")[0] == key and record["input"] == sha(source.read_bytes())
        full = current["runs"]["full"]["rows"][i]
        compact = current["runs"]["compact"]["rows"][i]
        assert full["reference"] == compact["reference"] and full["key"] == compact["key"] == key
        with pytest.raises(ValueError, match="Host model recipe reference is stale"):
            service.run_recipe(record["reference"], values, str(source))
        with pytest.raises(ValueError, match="Host model recipe reference is stale"):
            service.run_recipe(full["reference"], values, str(source))
        fresh = latest["runs"]["full"]["rows"][i]
        assert fresh["reference"] == latest["runs"]["compact"]["rows"][i]["reference"]
        assert fresh["stale"] == full["reference"] and fresh["input"] == record["input"]
        with pytest.raises(ValueError, match="Host model recipe reference is stale"):
            service.run_recipe(fresh["reference"], values, str(source))
        active = fixed["runs"]["full"]["rows"][i]
        assert active["reference"] == fixed["runs"]["compact"]["rows"][i]["reference"]
        assert active["stale"] == fresh["reference"] and active["input"] == record["input"]
        result = service.run_recipe(active["reference"], values, str(source))
        assert result["status"] == "succeeded" and sha(source.read_bytes()) == record["input"]
        source = Path(result["data"]["main"])
        raw = source.read_bytes()
        assert all(g["jobs"][i]["output"] == {"impact.k": sha(raw)} for g in pairs)
        expected_prior = raw
        if i >= 5:
            assert raw.count(b"*MAT_SIMPLIFIED_JOHNSON_COOK\n") == raw.count(line + b"\n") == 1
            expected_prior = raw.replace(line + b"\n", line + b"     1e+28     1e+28       1.0\n")
        assert all(g["jobs"][i]["output"] == {"impact.k": sha(expected_prior)} for g in previous)
    assert material_bindings.check_bindings(source)["parts"] == [[1, 1, 1, 0], [2, 41, 31, 51]]


def test_all_revisions_match_the_archived_git_content():
    def git(*args, **kwargs):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=45, **kwargs)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Historical routing captures require their Git objects")
    data = read_route()
    latest = boundary_route()
    reference = reference_route()
    assert git("rev-parse", reference["head"] + "^{tree}").decode().strip() == reference["tree"]
    properties = property_route()
    assert git("rev-parse", properties["head"] + "^{tree}").decode().strip() == properties["tree"]
    controls = control_route()
    assert git("rev-parse", controls["head"] + "^{tree}").decode().strip() == controls["tree"]
    active = save_output_route()
    assert git("rev-parse", active["head"] + "^{tree}").decode().strip() == active["tree"]
    assert git("rev-parse", latest["head"] + "^{tree}").decode().strip() == latest["tree"]
    intermediate = intermediate_route()
    assert git("rev-parse", intermediate["head"] + "^{tree}").decode().strip() == intermediate["tree"]
    assert git("rev-parse", data["head"] + "^{tree}").decode().strip() == data["tree"]
    for head, files in [(SOURCE, data["prior_sources_lf"]), (data["head"], data["sources_lf"]),
                        (intermediate["head"], intermediate["sources_lf"]), (latest["head"], latest["sources_lf"]),
                        (reference["head"], reference["sources_lf"]), (properties["head"], properties["sources_lf"]),
                        (controls["head"], controls["sources_lf"]), (active["head"], active["sources_lf"])]:
        request = "".join(f"{head}:{path}\n" for path in files).encode()
        stream = io.BytesIO(git("cat-file", "--batch", input=request))
        for path, expected in files.items():
            _, kind, size = stream.readline().split()
            assert kind == b"blob" and sha(stream.read(int(size)).replace(b"\r\n", b"\n")) == expected, path
            assert stream.read(1) == b"\n"
        assert stream.read() == b""


def test_d65_to_d68_rebinds_nine_pins_without_changing_the_saved_cards():
    old = intermediate_route()
    active = read_route()
    assert old["count"] == 1322 and old["raw_files"] == 112 and not old["native"] and not old["solver"]
    assert old["comparison_baseline"] == active["comparison_baseline"]
    assert old["prior_sources_lf"] == active["prior_sources_lf"]
    assert old["sources_lf"].keys() == active["sources_lf"].keys()
    assert {k for k, v in active["sources_lf"].items() if v != old["sources_lf"][k]} == {
        "src/ls_prepost_mcp/domain/model/deck.py",
        "src/ls_prepost_mcp/domain/model/operations.py",
        "src/ls_prepost_mcp/domain/model/keyword_docs.py",
    }
    assert old["current"] == old["sources_lf"][old["source"]] != active["current"]
    assert len(old["recipe_sources"]) == 25 and old["recipe_sources"].keys() == active["recipe_sources"].keys()
    assert old["stale_rejections"] != active["intermediate_pin_rejections"] == active["stale_rejections"]
    assert old["stale_driver_lf"] != active["intermediate_pin_driver"] != active["stale_driver_lf"]
    assert len(old["comparison"]) == 4
    ids = set()
    for earlier, now in zip(old["comparison"], active["comparison"], strict=True):
        assert all(earlier[k] == now[k] for k in ("task", "profile", "archive", "original_report", "units"))
        assert earlier["active_report"] != now["active_report"]
        for a, b in zip(earlier["jobs"], now["jobs"], strict=True):
            assert all(a[k] == b[k] for k in ("compared", "input", "output", "edits", "calls", "status"))
            ids.update((a["job"], b["job"]))
            if "reference" in a:
                assert a["reference"].split("@")[0] == b["reference"].split("@")[0]
                assert a["reference"] == a["transition"]["current"] != b["reference"]
                assert a["transition"]["current_sources"] == stable(old["recipe_sources"])
                assert a["transition"]["previous"] == b["transition"]["previous"]
    assert len(ids) == 52


def test_boundary_revision_rejects_all_three_prior_recipe_references_before_writing():
    active = boundary_route()
    previous = read_route()
    assert active["prior_sources_lf"] == previous["prior_sources_lf"]
    assert {n for n, v in active["sources_lf"].items() if previous["sources_lf"][n] != v} == {
        "src/ls_prepost_mcp/compact_server.py", "src/ls_prepost_mcp/data/operations.json",
        "src/ls_prepost_mcp/domain/model/operations.py", "src/ls_prepost_mcp/domain/model/references.py",
        "src/ls_prepost_mcp/domain/model/tree.py", "src/ls_prepost_mcp/operation_registry.py",
    }
    _check_rebinding(active, previous, {"62", "65", "68"})


def test_reference_validation_rotates_all_pins_and_rejects_four_revisions():
    active = reference_route()
    previous = boundary_route()
    assert active["prior_sources_lf"] == previous["prior_sources_lf"]
    assert {n for n, v in active["sources_lf"].items() if previous["sources_lf"][n] != v} == {
        "src/ls_prepost_mcp/domain/model/references.py",
    }
    _check_rebinding(active, previous, {"62", "65", "68", "69"})


def test_property_validation_rotates_all_pins_and_rejects_five_revisions():
    active = property_route()
    previous = reference_route()
    assert active["prior_sources_lf"] == previous["prior_sources_lf"]
    assert {n for n, v in active["sources_lf"].items() if previous["sources_lf"][n] != v} == {
        "src/ls_prepost_mcp/model_recipes.py", "src/ls_prepost_mcp/model_target_tools.py",
    }
    _check_rebinding(active, previous, {"62", "65", "68", "69", "69r"})


def test_control_and_save_checks_rotate_all_pins_and_reject_six_revisions():
    active = control_route()
    previous = property_route()
    assert active["prior_sources_lf"] == previous["prior_sources_lf"]
    assert {n for n, v in active["sources_lf"].items() if previous["sources_lf"][n] != v} == {
        "src/ls_prepost_mcp/model_recipes.py", "src/ls_prepost_mcp/model_target_tools.py",
    }
    _check_rebinding(active, previous, {"62", "65", "68", "69", "69r", "72"})


def test_save_publication_and_recipe_guards_reject_seven_revisions():
    active = save_output_route()
    previous = control_route()
    assert active["prior_sources_lf"] == previous["prior_sources_lf"]
    assert {n for n, v in active["sources_lf"].items() if previous["sources_lf"][n] != v} == {
        "src/ls_prepost_mcp/automation/recipes.py", "src/ls_prepost_mcp/domain/model/persist.py",
    }
    assert {k for k, v in active["recipe_sources"].items() if previous["recipe_sources"][k] != v} == {
        "parameter_validation", "persist",
    }
    _check_rebinding(active, previous, {"62", "65", "68", "69", "69r", "72", "74"})


def _check_rebinding(active, previous, revisions):
    for a, b in zip(previous["comparison"], active["comparison"], strict=True):
        assert a["task"] == b["task"] and a["profile"] == b["profile"]
        assert a["active_report"] != b["active_report"]
        for first, second in zip(a["jobs"], b["jobs"], strict=True):
            assert first.keys() == second.keys()
            changed = {"job"}
            if "reference" in first:
                changed.update({"normalized_packet", "reference", "transition"})
            assert {k for k in first if first[k] != second[k]} == changed
    rejected = active["rejection_check"]
    assert set(rejected) == revisions
    identifiers, requests, all_refs = set(), set(), set()
    for item in [active, *(json.loads((HERE / f"d{v}.json").read_bytes()) for v in revisions)]:
        for case in item["comparison"]:
            for record in case["jobs"]:
                identifiers.add(record["job"])
    assert len(identifiers) == 26 * (1 + len(revisions))
    for revision, check in rejected.items():
        baseline = json.loads((HERE / f"d{revision}.json").read_bytes())
        assert check["summary"] == rejected["62"]["summary"]
        assert len(check["attempts"]) == 18
        assert re.fullmatch("[a-f0-9]{64}", check["source"])
        assert re.fullmatch("[a-f0-9]{64}", check["proof"])
        pins = {(c["profile"], v["reference"]) for c in baseline["comparison"] if c["task"] == "p03"
                for v in c["jobs"]}
        assert len(pins) == 18 and pins.isdisjoint(all_refs)
        all_refs.update(pins)
        for attempt in check["attempts"]:
            pins.remove((attempt["profile"], attempt["ref"]))
            assert all(re.fullmatch("[a-f0-9]{64}", attempt[k]) for k in ("request", "reply"))
            requests.add(attempt["request"])
        assert not pins
    assert len(requests) == len(all_refs) == 18 * len(revisions)
