"""Recheck four serial pairs of full and compact Bolt A and material workflows."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

from examples.workflows import material_bindings
from ls_prepost_mcp import model_recipes
from ls_prepost_mcp.domain.model import operations

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
HERE = EV / "p02-p03-material-routing"
VALIDATOR = "src/ls_prepost_mcp/automation/recipes.py"
OPERATIONS = "src/ls_prepost_mcp/domain/model/operations.py"
CASES = {
    "d57": ("2b639fafde8049342b796d389fd52a68b3f0bb22", 1277,
            "a817b768c13ddabd79b34c534ccb9f65c0b3fa724c89ce686dd0a1fd1012e627"),
    "d58": ("a443cb2110d84ec6e51b8ea3cbd551f17d9368cd", 1282,
            "c19bee3bd809ae5f10c792085fd649781e5e19a7f2273a0cb8c1b503c6cfe7d4"),
    "d59": ("648be4db083f78f8b7304190093100e4593787ae", 1286,
            "5705d65e549438fb166a8d000e326c80a3d96161da6bfa6b50cce919d18c84fa"),
    "d62": ("426616d8770b2c9db0ccd2f9e13104891230b436", 1295,
            "716890fe3f57a3104050f535f7eae09f81e3269221732a8a6626c92f56ea139a"),
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def capture(key):
    head, count, digest = CASES[key]
    raw = (HERE / f"{key}.json").read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == digest and not re.search(rb"(?i)[a-z]:[\\/]|\\\\|pythonwoking|appdata", raw)
    data = json.loads(raw)
    assert data["head"] == head and data["count"] == count and not data["native"] and not data["solver"]
    assert data["source"] == OPERATIONS
    if key == "d62":
        assert data["current"] == sha((ROOT / OPERATIONS).read_bytes().replace(b"\r\n", b"\n"))
    else:
        assert data["current"] == "2fe097f42054cf440dc187b99d4f16f38416a6fd0f52bed7ea655f627bb9ea41"
    assert data["raw_files"] == (113 if key == "d57" else 112)
    if key == "d57":
        assert data["initial_assertion"] == "fc0a4aa6a2a80eb803ae8241fc21ed76ebf062fe05520aaf90a487cf9df578dc"
        assert data["continuation"] == "2c9c19ad506f6cf63fd245f91d8a7c4702d266eca8d17d522bd834bb6bbadf8f"
    else:
        assert data["continuation"] is None and re.fullmatch("[a-f0-9]{64}", data["capture_log"])
    return data


def test_all_three_material_routes_preserve_the_same_edits_and_outputs():
    original = EV / "p02-p03-merge-guard/observations.json"
    assert sha(original.read_bytes().replace(b"\r\n", b"\n")) == "c59be88f3afa9fd3015fc0f0bb8046a2012ae367cf2c10952a736143436e7913"
    previous = json.loads(original.read_bytes())
    seen = {j["job"] for g in previous["comparison"] for j in g["jobs"]}
    assert len(seen) == 26
    material, types, provider, identity = model_recipes.load_registry()
    earlier = json.loads((EV / "p03-recipe-discovery-replay/evidence.json").read_bytes())
    final = capture("d59")
    reports = set()
    persisted = json.loads((EV / "p03-binding-persistence/evidence.json").read_bytes())
    identity["parameter_validation"]["sha256_lf"] = persisted["source"]["sources_lf"][VALIDATOR]
    assert identity["parameter_validation"]["sha256_lf"] == (
        "6d696eb0db161d1bf6a0f999cedb427945045929d2ae1439f2ac21f7adae1759"
    )
    for key in ("d57", "d58", "d59"):
        data = capture(key)
        total = calls = outputs = failed = 0
        for group, reference, current in zip(data["comparison"], previous["comparison"], final["comparison"], strict=True):
            assert group["active_report"] not in reports
            reports.add(group["active_report"])
            assert group == dict(current, active_report=group["active_report"], jobs=group["jobs"])
            assert group == dict(reference, active_report=group["active_report"], jobs=group["jobs"],
                                 normalized_report=group["normalized_report"])
            for item, prior, saved in zip(group["jobs"], reference["jobs"], current["jobs"], strict=True):
                uid = item["job"]
                assert uid not in seen and re.fullmatch("[a-f0-9]{32}", uid)
                seen.add(uid)
                assert item == dict(saved, job=uid)
                edits = [op["op"] for op in item["edits"]]
                branch = "_apply" if group["task"] == "p02" else "_setup_op"
                assert item["calls"] == [[branch, edit] for edit in edits]
                assert operations.MESH_OPS.isdisjoint(edits)
                total += 1
                calls += len(item["calls"])
                outputs += len(item["output"])
                failed += item["status"] == "failed"
                if group["task"] == "p02":
                    assert item == dict(prior, job=uid)
                    assert group["normalized_report"] == reference["normalized_report"]
                    if item["status"] == "failed":
                        assert item["edits"][0]["match"] == {"mid": 10} and not item["output"]
                    continue
                change = item["transition"]
                assert change["previous"] == prior["reference"] != item["reference"] == change["current"]
                assert change["repo_path"] == VALIDATOR
                assert change["earlier_validation"]["sha256_lf"] == earlier["source"]["sources_lf"][VALIDATOR]
                assert change["validation"]["sha256_lf"] == identity["parameter_validation"]["sha256_lf"]
                name = prior["reference"].split("@")[0]
                recipe = material[name]
                params = dict(material_bindings.parameters("mm-t-s"))[name]
                assert item["edits"] == model_recipes._operations(recipe, params)
                assert item["reference"] == model_recipes.pinned_reference(
                    recipe, model_recipes.parameter_schema(recipe, types), provider, identity
                )
                assert item == dict(prior, job=uid, reference=change["current"], transition=change,
                                    normalized_packet=item["normalized_packet"])
        assert (total, calls, outputs, failed) == (26, 32, 42, 2)
    assert len(seen) == 104 and len(reports) == 12


def test_measured_validation_versions_match_their_git_blobs_and_windows_byte_counts():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, timeout=40)

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("Historical routing captures require their Git objects")
    for key in CASES:
        data = capture(key)
        assert git("rev-parse", data["head"] + "^{tree}").decode().strip() == data["tree"]
        assert sha(git("show", data["head"] + ":" + OPERATIONS)) == data["current"]
        prior = CASES["d59"][0] if key == "d62" else "565bf203fb9d52a31c2a74469a995b75749d2b52"
        for field, head in [("validation", data["head"]), ("earlier_validation", prior)]:
            raw = git("show", head + ":" + VALIDATOR)
            disk = raw.replace(b"\n", b"\r\n")
            expected = dict(bytes=len(disk), sha256=sha(disk), sha256_lf=sha(raw))
            rows = [j for g in data["comparison"] if g["task"] == "p03" for j in g["jobs"]]
            assert len(rows) == 18 and all(j["transition"][field] == expected for j in rows)


def test_contact_fields_and_material_reference_changes_preserve_42_keyword_files():
    prior, active = capture("d59"), capture("d62")
    assert active["previous"] == prior["current"]
    assert active["first_comparison"] == "0bda18ef358575eaf664144270ffa90a77ec5f1c7138d1c3de4462064fdb1248"
    templates, types, provider, identity = model_recipes.load_registry()
    parameters = dict(material_bindings.parameters("mm-t-s"))
    case = json.loads((EV / "p02-five-builds/evidence.json").read_bytes())
    seen = {item["job"] for group in prior["comparison"] for item in group["jobs"]}
    count = outputs = calls = rejections = 0
    for before, now in zip(prior["comparison"], active["comparison"], strict=True):
        assert now["archive"] == CASES["d59"][2]
        assert now["original_report"] == before["active_report"] != now["active_report"]
        assert all(now[key] == before[key] for key in ("task", "profile", "units"))
        if now["task"] == "p02":
            change = now["contact_fields"]
            assert change["file_sha256"] == case["source"]["control_explicit.k"]
            assert change["source"] == "control_explicit.k" and change["line"] == 97
            assert change["original"] == now["parameter_reads_normalized"]
            assert change["final"] == before["parameter_reads_normalized"] != change["original"]
            assert now["normalized_report"] == before["normalized_report"]
            assert change["validated"] == {"ssid": 10001, "msid": None, "sstyp": 2, "mstyp": None}
        for previous, current in zip(before["jobs"], now["jobs"], strict=True):
            assert current["compared"] == previous["job"]
            assert current["job"] not in seen and re.fullmatch("[a-f0-9]{32}", current["job"])
            seen.add(current["job"])
            expected = dict(previous, compared=previous["job"], job=current["job"])
            if now["task"] == "p03":
                transition = current["transition"]
                assert transition["previous"] == previous["reference"] != current["reference"]
                assert transition["earlier_validation"] == previous["transition"]["validation"]
                name = current["reference"].split("@")[0]
                template = templates[name]
                assert current["reference"] == transition["current"] == model_recipes.pinned_reference(
                    template, model_recipes.parameter_schema(template, types), provider, identity
                )
                assert current["edits"] == model_recipes._operations(template, parameters[name])
                expected.update(reference=current["reference"], transition=transition,
                                normalized_packet=current["normalized_packet"])
            assert current == expected
            count += 1
            outputs += len(current["output"])
            calls += len(current["calls"])
            rejections += current["status"] == "failed"
    assert (count, outputs, calls, rejections, len(seen)) == (26, 42, 32, 2, 52)
