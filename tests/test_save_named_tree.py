"""Host-only checks of the named tree workflow; no external executable is invoked."""

import json
from pathlib import Path

import pytest

from examples.workflows import save_named_tree as workflow
from ls_prepost_mcp.jobs import atomic_json


def tree(tmp_path, *, with_search=False):
    folder = tmp_path / "deck"
    folder.mkdir()
    source = folder / "main.k"
    text = "*KEYWORD\n"
    inc = folder / "parts"
    inc.mkdir()
    if with_search:
        (folder / "empty").mkdir()
        text += "*INCLUDE_PATH_RELATIVE\nempty\nparts\n*INCLUDE\nnodes.k\n"
    else:
        text += "*INCLUDE\nparts/nodes.k\n"
    (inc / "nodes.k").write_bytes(b"$ keep this\r\n*NODE\r\n7,1,2,3\r\n")
    source.write_bytes((text + "*END\n").encode())
    return source


@pytest.mark.parametrize("with_search", [False, True])
def test_preview_retains_bytes_search_and_order_and_never_runs_native(tmp_path, monkeypatch, with_search):
    source = tree(tmp_path, with_search=with_search)
    monkeypatch.setattr(workflow.Service, "save_model", lambda *_a, **_kw: pytest.fail("preview launched native"))
    out = tmp_path / "copy"
    plan = workflow.run(source, "筒体 总成.k", out)
    assert plan["status"] == "preview"
    assert (out / "named" / "筒体 总成.k").read_bytes() == source.read_bytes()
    assert (out / "named" / "parts" / "nodes.k").read_bytes() == (source.parent / "parts" / "nodes.k").read_bytes()
    assert not (out / "work").exists() and not (out / "verified.json").exists()
    assert (out / "named" / "empty").is_dir() == with_search
    refs = plan["graph"]["references"]
    assert [r[-1] for r in refs] == (["empty", "parts"] if with_search else []) + ["parts/nodes.k"]
    assert all(r[0] == "筒体 总成.k" for r in refs)
    with pytest.raises(FileExistsError):
        workflow.run(source, "试验.k", out)


@pytest.mark.parametrize("bad", ["../新.k", r"dir\x.k", "a;k.k", "a\n.k", "aux.k", "C:x.k", "f.txt", ".k",
                                  "主文件.k ", "main.K", "CON.k", "主:文件.k", 'bad".k', "气囊.k\u0000"])
def test_invalid_master_or_alias(tmp_path, bad):
    with pytest.raises(ValueError):
        workflow.stage(tree(tmp_path), bad, tmp_path / "copy")
    assert not (tmp_path / "copy").exists()


def test_no_preexisting_files_or_nested_outputs(tmp_path):
    source = tree(tmp_path)
    existing = source.parent / "另存.k"
    existing.write_bytes(b"bytes")
    with pytest.raises(ValueError, match="collision"):
        workflow.stage(source, existing.name, tmp_path / "copy")
    assert existing.read_bytes() == b"bytes"
    with pytest.raises(ValueError, match="outside"):
        workflow.stage(source, "新.k", source.parent / "dest")


@pytest.mark.parametrize("target", ["missing.k", "$" + "{MODEL}", "../external.k", "main.k"])
def test_unverified_references_do_not_get_staged(tmp_path, target):
    source = tree(tmp_path)
    (tmp_path / "external.k").write_bytes(b"*NODE\n7,1,2,3\n")
    source.write_bytes(f"*KEYWORD\n*INCLUDE\n{target}\n*END\n".encode())
    with pytest.raises(ValueError):
        workflow.stage(source, "新.k", tmp_path / "copy")
    assert not (tmp_path / "copy").exists()


def test_pinned_root_mismatch_stops_before_native(tmp_path, monkeypatch):
    monkeypatch.setattr(workflow.Service, "save_model", lambda *_a, **_kw: pytest.fail("launched native"))
    with pytest.raises(ValueError, match="reference tree"):
        workflow.run(tree(tmp_path), "新.k", tmp_path / "out", native_executable="dummy",
                     reference={"tree_sha256": "0" * 64})


def test_preview_cannot_relabel_changed_or_extra_tree_files(tmp_path):
    source, named, plan = workflow.stage(tree(tmp_path), "另存.k", tmp_path / "copy")
    (named.parent / "extra.k").write_bytes(b"*KEYWORD\n")
    with pytest.raises(ValueError, match="Unexpected files"):
        workflow.check_copy(named, plan["graph"])
    (named.parent / "parts" / "nodes.k").write_bytes(b"*NODE\n9,1,2,3\n")
    with pytest.raises(ValueError, match="changed"):
        workflow.check_copy(named, plan["graph"])
    assert b"7," in (source.parent / "parts" / "nodes.k").read_bytes()


@pytest.mark.parametrize("fault", ["normalized", "wrong_main", "different_counts", "graphics", "timeout", "valid"])
def test_verify_requires_two_headless_inspections_and_exact_saved_name(tmp_path, monkeypatch, fault):
    source = tree(tmp_path)
    calls = []

    def fake_inspect(self, action, parameters, *, model, raw_keyword_tree):
        calls.append((Path(model), raw_keyword_tree))
        directory, job = self.jobs.create(action, parameters)
        p = Path(model)
        value = {"counts": {"nodes": 1, "elements": 0, "states": 1}, "part_ids": []}
        if raw_keyword_tree:
            value["input_open"] = {"normalized": fault == "normalized", "cwd": str(p.parent),
                                   "resolved_main": str(p), "load_name": "alias.k" if fault == "wrong_main" else p.name}
            if fault == "different_counts":
                value["counts"]["nodes"] += 1
        job.update(status="succeeded", data=value, process={
            "returncode": 0, "timed_out": fault == "timeout", "graphics": fault == "graphics",
            "argv": ["dummy", "-nographics"]})
        atomic_json(directory / "job.json", job)
        return job

    monkeypatch.setattr(workflow.Service, "_native", fake_inspect)
    out = tmp_path / "copy"
    if fault == "valid":
        proof = workflow.run(source, "壳模型.k", out, native_executable="dummy")
        assert (out / "verified.json").exists()
        assert proof["status"] == "verified"
        assert Path(proof["saved"]) == calls[1][0]
        assert (Path(proof["saved"]).parent / "parts" / "nodes.k").exists()
    else:
        with pytest.raises(ValueError):
            workflow.run(source, "壳模型.k", out, native_executable="dummy")
        assert not (out / "verified.json").exists()
    assert [raw for _, raw in calls] == [False, True]
    assert calls[0][0] != calls[1][0] and all(p.name == "壳模型.k" for p, _ in calls)
    assert json.loads((out / "result.json").read_text(encoding="utf-8"))["operation"] == "save_model"
