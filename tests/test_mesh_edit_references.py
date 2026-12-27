"""The edit guard must compare mesh identifiers, including repeated and truncated errors."""
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import KeywordDeck, references
from ls_prepost_mcp.domain.model.operations import edit_deck
from ls_prepost_mcp.service import Service
from tests.test_load_identity_inputs import source_model

pytest.importorskip("ansys.dyna.core")


def _plate(tmp_path, extras=""):
    path = source_model(tmp_path / "source")
    text = path.read_text(encoding="ascii")
    path.write_text(text.replace("*END\n", "*SET_SOLID\n21\n1\n" + extras + "*END\n"),
                    encoding="ascii", newline="\n")
    return path


@pytest.mark.parametrize(("edit", "expected"), [
    (dict(op="create_set", kind="solid", ids=[998]), "solid"),
    (dict(op="create_set", kind="shell", ids=[998]), "shell"),
    (dict(op="create_set", kind="segment", ids=[[1, 2, 3, 998]]), "node"),
    (dict(op="set_members", keyword="*SET_SOLID", match={"sid": 21}, members=[998]), "solid"),
    (dict(op="set", keyword="*ELEMENT_SOLID", match={"eid": 1}, field="n4", value=998), "node"),
    (dict(op="add_boundary", kind="pressure", units="mm", target={"segments": [[1, 2, 3, 998]]},
          curve={"lcid": 1}), "node"),
    (dict(op="add_boundary", kind="non_reflecting", units="mm", target={"segments": [[1, 2, 3, 998]]}), "node"),
    (dict(op="insert", text="*SET_SHELL_LIST\n22\n998\n"), "shell"),
])
def test_new_mesh_reference_stops_a_saved_edit(tmp_path, edit, expected):
    path = _plate(tmp_path)
    raw = path.read_bytes()
    service = Service(Settings(tmp_path / "work", allowed_roots=(path.parent,)))
    tool = service.create_entities if edit["op"] in {"create_set", "add_boundary"} else service.edit_keywords
    result = tool(str(path), [edit])
    assert result["status"] == "failed", result.get("data", {}).get("new_dangling")
    assert [(d["kind"], d["id"]) for d in result["data"]["new_dangling"]] == [(expected, 998)]
    assert "dangling" in result["error"]["message"] and not result["artifacts"]
    assert not (service.settings.workspace / "jobs" / result["job_id"] / "deck").exists()
    assert path.read_bytes() == raw


def test_new_site_of_a_known_missing_id_is_not_hidden(tmp_path):
    path = _plate(tmp_path, "*SET_SOLID\n22\n998\n")
    out = edit_deck(str(path), [dict(op="create_set", kind="solid", ids=[998])],
                    output_dir=str(tmp_path / "bad"), check_mesh=True)
    assert out["status"] == "failed" and not out["written"]
    assert [d["id"] for d in out["new_dangling"]] == [998]
    assert not (tmp_path / "bad").exists()
    accepted = edit_deck(str(path), [dict(op="create_set", kind="solid", ids=[1])],
                         output_dir=str(tmp_path / "good"), check_mesh=True)
    assert accepted["status"] == "succeeded" and not accepted["new_dangling"]


@pytest.mark.parametrize("new_id", [998, 999])
def test_capped_locations_never_disable_validation(tmp_path, monkeypatch, new_id):
    path = _plate(tmp_path, "*SET_SOLID\n22\n998\n")
    monkeypatch.setattr(references, "MAX_SITES", 1)
    out = edit_deck(str(path), [dict(op="create_set", kind="solid", ids=[new_id])],
                    output_dir=str(tmp_path / "bad"), check_mesh=True)
    assert out["status"] == "failed" and not out["written"]
    assert [d["id"] for d in out["new_dangling"]] == [new_id]
    assert not (tmp_path / "bad").exists()


def test_deliberate_override_reports_dangling_mesh_ids_after_save(tmp_path):
    path = _plate(tmp_path)
    raw = path.read_bytes()
    result = edit_deck(str(path), [dict(op="create_set", kind="solid", ids=[998])],
                       output_dir=str(tmp_path / "override"), allow_new_dangling=True)
    assert result["status"] == "succeeded" and result["written"]
    row, = result["new_dangling"]
    assert row["kind"] == "solid" and row["id"] == 998
    reopened = KeywordDeck.load(Path(result["save"]["main"]))
    assert reopened.references(True).dangling_count == 1 and path.read_bytes() == raw
