"""Offline checks for registered INCLUDE impact. Native observations below are test doubles."""

import json
from pathlib import Path

import pytest

from examples.workflows import include_impact as workflow
from ls_prepost_mcp.jobs import atomic_json


def deck(base, name, body):
    path = base / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("*KEYWORD\n" + body + "\n*END\n", encoding="ascii")
    return path


@pytest.fixture()
def assembly(tmp_path):
    base = tmp_path / "inputs"
    deck(base, "first.k", "*INCLUDE\nsub/frame.k\n$ comment\nsub/frame.k")
    deck(base, "sub/frame.k", "*INCLUDE\nsection.k")
    deck(base, "sub/section.k", "$ shared")
    deck(base, "second.k", "*INCLUDE_PATH_RELATIVE\nsub\n*INCLUDE\nsection.k")
    deck(base, "other.k", "*INCLUDE\nunrelated.k")
    deck(base, "unrelated.k", "$ separate")
    deck(base, "unregistered.k", "*INCLUDE\nsub/section.k\nmissing.k")
    return base, [{"path": name} for name in ("first.k", "second.k", "other.k")]


def test_repeated_subtree_is_expanded_per_registered_path(assembly, tmp_path):
    base, roots = assembly
    out = tmp_path / "out"
    result = workflow.run(base, roots, "SECTION.K", out)
    assert result["status"] == "preview"
    assert "Other consumers are unknown" in result["scope"]
    assert result["registered"] == result["occurrences"] == 3
    assert [r["root"] for r in result["unaffected_within_registry"]] == ["other.k"]
    first, second = result["affected"]
    assert (first["file_count"], first["reference_count"]) == (3, 4)
    assert [chain[0]["name_line"] for chain in first["paths"]] == [3, 5]
    for chain in first["paths"]:
        assert [edge["owner"] for edge in chain] == ["first.k", "sub/frame.k"]
        assert chain[1]["destination"] == "sub/section.k"
    assert second["reference_count"] == 2
    assert second["paths"][0][0]["rule"] == "include_path"
    assert json.loads((out / "plan.json").read_bytes()) == workflow.impact(base, roots, "sub/section.k")
    assert not (out / "verified.json").exists()
    with pytest.raises(FileExistsError):
        workflow.run(base, roots, "section.k", out)


def test_basename_collision_including_byte_identical_files(assembly):
    base, roots = assembly
    deck(base, "separate/section.k", "$ shared")
    deck(base, "other.k", "*INCLUDE\nseparate/section.k")
    with pytest.raises(ValueError, match="ambiguous"):
        workflow.impact(base, roots, "section.k")
    plan = workflow.impact(base, roots, "separate/section.k")
    assert [r["root"] for r in plan["affected"]] == ["other.k"]
    assert len(plan["unaffected_within_registry"]) == 2


@pytest.mark.parametrize("name", ["", "../away.k", "sub//section.k", r"sub\section.k", "C:/section.k",
                                  "//share/section.k", "./section.k", "absent.k", "first.k"])
def test_unsafe_missing_or_root_only_targets(assembly, name):
    base, roots = assembly
    with pytest.raises(ValueError):
        workflow.impact(base, roots, name)


@pytest.mark.parametrize("extra", [{"path": "first.k"}, {"path": "../first.k"}, {"path": "other.k", "typo": 1},
                                   {"path": "other.k", "expected_counts": {"nodes": True}},
                                   {"path": "other.k", "expected_part_ids": [1, 1]}])
def test_invalid_registry(assembly, extra):
    base, roots = assembly
    with pytest.raises(ValueError):
        workflow.impact(base, [roots[0], extra], "section.k")


@pytest.mark.parametrize("bad", ["*INCLUDE\nmissing.k", "*INCLUDE\nother.k",
                                 "*INCLUDE_AUTO_OFFSET\nunrelated.k", "*INCLUDE\n../away.k"])
def test_even_an_unrelated_root_must_be_resolved(assembly, bad):
    base, roots = assembly
    deck(base, "other.k", bad)
    with pytest.raises(ValueError):
        workflow.impact(base, roots, "section.k")


def test_context_is_per_deck_and_has_no_native_verdict(tmp_path):
    base = tmp_path / "inputs"
    deck(base, "one.k", "*PARAMETER\nIMAT,1\n*INCLUDE\np.k")
    deck(base, "two.k", "*PARAMETER\nIMAT,2\n*INCLUDE\np.k")
    deck(base, "p.k", "*PART\nshared\n1,1,&mat")
    roots = [{"path": "one.k"}, {"path": "two.k"}]
    out = tmp_path / "context"
    assert workflow.run(base, roots, "p.k", out, context=True)["status"] == "preview"
    info = json.loads((out / "source-context.json").read_bytes())
    for i, row in enumerate(roots, 1):
        context = info[row["path"]]
        assert context["part_cards"][0]["mid"] == context["parameters"][0]["value"] == i
        assert context["part_cards"][0]["file"] == "p.k"


@pytest.mark.parametrize("change", ["unrelated_bytes", "declaration", "registry", "chain", "missing_review"])
def test_require_bound_preview_before_native(assembly, tmp_path, monkeypatch, change):
    base, roots = assembly
    plan = workflow.impact(base, roots, "section.k")
    if change == "unrelated_bytes":
        deck(base, "unrelated.k", "$ different")
    elif change == "declaration":
        roots = [{**r, "expected_counts": {"nodes": 1}} for r in roots]
    elif change == "registry":
        roots = roots[:-1]
    elif change == "chain":
        plan["affected"][0]["paths"][0][0]["name_line"] = 4
    else:
        plan = None
    monkeypatch.setattr(workflow.Service, "save_model", lambda *a, **kw: pytest.fail("native call"))
    with pytest.raises(ValueError, match="changed|Review a preview"):
        workflow.run(base, roots, "section.k", tmp_path / "out", reviewed=plan,
                     native_executable=tmp_path / "unused")
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("status", ["succeeded", "partial", "changed", "normalized", "wrong_process", "wrong_part"])
def test_real_save_contract_with_fake_observations(tmp_path, monkeypatch, status):
    base = tmp_path / "inputs"
    deck(base, "one.k", "*INCLUDE\np.k")
    deck(base, "p.k", "*NODE\n1,1,0,0")
    roots = [{"path": "one.k", "expected_counts": {"nodes": 1, "elements": 0}, "expected_part_ids": []}]
    plan = workflow.impact(base, roots, "p.k")
    out = tmp_path / "run"

    def observe(service, action, params, model, *, raw_keyword_tree=False):
        main = Path(model)
        directory, job = service.jobs.create(action, params)
        data = {"counts": {"nodes": 1, "elements": 0}, "part_ids": [1] if status == "wrong_part" else []}
        if raw_keyword_tree:
            data["input_open"] = {"normalized": status == "normalized", "cwd": str(main.parent),
                                  "load_name": main.name, "resolved_main": str(main)}
        job.update(status="succeeded", data=data, input={"path": model, "sha256": workflow._sha(main)},
                   input_tree={"tree_sha256": service.settings.native_keyword_report(main)["tree_sha256"]},
                   process={"returncode": int(status == "wrong_process"), "graphics": False,
                            "timed_out": False, "argv": ["-nographics"], "configuration": {"source_modified": False}})
        atomic_json(directory / "job.json", job)
        return job

    original = workflow.Service.save_model

    def save(*args, **kwargs):
        result = original(*args, **kwargs)
        if status == "partial":
            result["status"] = "partial"
            result["warnings"] = ["Unresolved ALE reference"]
            for artifact in result["artifacts"]:
                artifact["verification"] = "unverified"
            result["checks"].append({"name": "ale_mesh_references_resolved", "status": "missing"})
        if status == "changed":
            deck(base, "p.k", "$ changed after save")
        return result

    monkeypatch.setattr(workflow.Service, "_native", observe)
    monkeypatch.setattr(workflow.Service, "save_model", save)
    kwargs = {"native_executable": tmp_path / "unused", "reviewed": plan}
    if status == "succeeded":
        result = workflow.run(base, roots, "p.k", out, **kwargs)
        assert result["status"] == "verified"
        assert len(set(result["checks"][0]["native_jobs"])) == 2
        assert json.loads((out / "verified.json").read_bytes()) == result
    else:
        with pytest.raises(ValueError, match="certify|changed|raw saved-tree|binding mismatch"):
            workflow.run(base, roots, "p.k", out, **kwargs)
        assert (out / "result-0.json").is_file()
        assert not (out / "verified.json").exists()
