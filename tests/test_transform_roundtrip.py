"""I01/P11. The saved raw tree must contain the same instantiated geometry."""
import hashlib
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

DIGEST_KEYS = ("node_ids", "coordinates", "connectivity", "part_membership")


def plate_model(root, *, repeat=True, fixed=False):
    root.mkdir()
    (root / "plate.k").write_bytes(
        b"$ the same physical plate can occur twice\r\n"
        b"*NODE\r\n1,0,0,0\r\n2,1,0,0\r\n3,1,1,0\r\n4,0,1,0\r\n"
        b"*ELEMENT_SHELL\r\n1,1,1,2,3,4\r\n*PART\r\nplate\r\n1,1,1\r\n"
        b"*SECTION_SHELL\r\n1,2\r\n1,1,1,1\r\n*MAT_ELASTIC\r\n1,1,100,0.3\r\n"
    )

    def row(*fields):
        return ("".join(str(v).rjust(10) for v in fields) if fixed else ",".join(map(str, fields))) + "\n"

    header = "*KEYWORD\n*DEFINE_TRANSFORMATION\n42\n" + row("TRANSL", 10., -2., 3.)
    if repeat:
        header += "*DEFINE_TRANSFORMATION\n43\n" + row("ROTATE", 0., 0., 1., 0., 0., 0., 90.)
    for i in range(1, 3 if repeat else 2):
        header += ("*INCLUDE_TRANSFORM\n$ name\nplate.k\n"
                   + row(100*i, 200*i, 300*i, 400*i, 500*i, 0, 0) + row(600*i)
                   + row(1., 1., 1., 1., 1) + row(41+i))
    main = root / "main.k"
    main.write_bytes((header + "*END\n").encode("ascii"))
    return main


def simulated_save(tmp_path, monkeypatch, main, fault=None, diagnostics=((), ())):
    svc = Service(Settings(tmp_path / "work", allowed_roots=(main.parent,)))
    calls = []

    def inspect(action, parameters, model, raw_keyword_tree):
        assert action == "inspect_model" and parameters["verify_transformed_mesh"] is True
        assert raw_keyword_tree == (len(calls) == 1)
        calls.append(Path(model))
        geometry = {name: hashlib.sha256(name.encode()).hexdigest() for name in DIGEST_KEYS}
        data = dict(counts=dict(nodes=8, elements=2), part_ids=[301, 601], mesh_digest=geometry)
        if raw_keyword_tree and fault:
            if fault == "missing":
                del data["mesh_digest"]
            else:
                geometry[fault] = "f" * 64
        return dict(status="succeeded", job_id="native-"+str(len(calls)), data=data,
                    unresolved_ale_references=list(diagnostics[int(raw_keyword_tree)]))

    monkeypatch.setattr(svc, "_native", inspect)
    result = svc.save_model(str(main))
    return result, calls


@pytest.mark.parametrize("fixed", [False, True])
def test_transform_preserves_two_instances_and_their_shared_source(tmp_path, monkeypatch, fixed):
    main = plate_model(tmp_path / "model", fixed=fixed)
    before = {p.name: p.read_bytes() for p in main.parent.iterdir()}
    result, calls = simulated_save(tmp_path, monkeypatch, main)
    assert result["status"] == "succeeded", result.get("error")
    saved = Path(result["data"]["main"])
    assert calls == [main, saved]
    assert len(result["artifacts"]) == 2
    assert {p.name: p.read_bytes() for p in saved.parent.iterdir()} == before
    assert {p.name: p.read_bytes() for p in main.parent.iterdir()} == before
    assert any(c["name"] == "native_transform_geometry" for c in result["checks"])
    assert any("repeated" in w.lower() or "more than once" in w for w in result["warnings"])


@pytest.mark.parametrize("fault", [*DIGEST_KEYS, "missing"])
def test_transform_refuses_equal_counts_with_different_geometry(tmp_path, monkeypatch, fault):
    main = plate_model(tmp_path / "model")
    result, calls = simulated_save(tmp_path, monkeypatch, main, fault)
    assert len(calls) == 2 and result["status"] == "failed" and not result["artifacts"]
    assert result["data"]["differences"][0]["field"] == ("mesh_digest" if fault == "missing" else fault)


@pytest.mark.parametrize("old,new", [
    (b"plate.k", b"missing.k"), (b"plate.k", b"&plate.k"),
    (b"1.0,1.0,1.0,1.0,1\n42", b"1.0,1.0,1.0,1.0,1\n91"),
    (b"1.0,1.0,1.0,1.0,1\n42\n", b""),
    (b"*INCLUDE_TRANSFORM", b"*INCLUDE_AUTO_OFFSET"),
    (b"TRANSL", b"UNKNOWN"),
])
def test_bad_transform_refused_before_launch(tmp_path, monkeypatch, old, new):
    main = plate_model(tmp_path / "model", repeat=False)
    assert old in main.read_bytes()
    main.write_bytes(main.read_bytes().replace(old, new))
    result, calls = simulated_save(tmp_path, monkeypatch, main)
    assert result["status"] == "failed" and not calls and not result["artifacts"]


def test_transform_cannot_be_forwarded_to_an_unstaged_native_caller(tmp_path):
    main = plate_model(tmp_path / "model")
    with pytest.raises(ValueError, match="Only plain"):
        Settings(tmp_path).check_keyword_includes(main)


def test_modified_saved_child_is_refused_even_if_writer_updates_its_own_hash(tmp_path, monkeypatch):
    from ls_prepost_mcp.domain.model.deck import KeywordDeck

    main = plate_model(tmp_path / "model")
    save = KeywordDeck.save_as

    def changed(self, *args, **kwargs):
        result = save(self, *args, **kwargs)
        row = next(row for row in result["files"] if Path(row["dest"]).name == "plate.k")
        child = Path(row["dest"])
        child.write_bytes(child.read_bytes().replace(b"1,1,100", b"1,1,200"))
        row["sha256"] = hashlib.sha256(child.read_bytes()).hexdigest()
        return result

    monkeypatch.setattr(KeywordDeck, "save_as", changed)
    result, calls = simulated_save(tmp_path, monkeypatch, main)
    assert calls == [main] and result["status"] == "failed" and not result["artifacts"]
    assert "source" in result["error"]["message"].lower()


@pytest.mark.parametrize("diagnostic", ["", "Warning -Duplicate keyword: SECTION input with ID=1",
                                        " Last one will be used", "ERROR - missing transformation"])
def test_diagnostics_block_transformed_geometry(diagnostic):
    from ls_prepost_mcp.native_transform import verify_transform_log

    with pytest.raises(ValueError):
        verify_transform_log(diagnostic)
    verify_transform_log("open keyword warning.k\nFinished reading model")


@pytest.mark.parametrize("offsets", [b"100,400,600", b"200,200,600", b"200,400,300"])
def test_duplicate_offsets_before_launch(tmp_path, monkeypatch, offsets):
    main = plate_model(tmp_path / "model")
    main.write_bytes(main.read_bytes().replace(b"200,400,600", offsets))
    result, calls = simulated_save(tmp_path, monkeypatch, main)
    assert result["status"] == "failed" and not calls and not result["artifacts"]
    assert "distinct" in result["error"]["message"]


@pytest.mark.parametrize("kind,card", [("MESH", "SET_NODE_GENERAL"),
                                       ("MULMAT_GROUP", "INITIAL_VOLUME_FRACTION_GEOMETRY")])
def test_existing_ale_warning_allows_diagnostic_reopen_only(tmp_path, monkeypatch, kind, card):
    from ls_prepost_mcp.native_transform import verify_transform_log

    warning = f"Warning - ALE_STRUCTURED_{kind} 2 not found:"
    reference = f"Referenced in *{card} ID = 1001"
    findings = verify_transform_log(f"{warning}\n  {reference}\nFinished reading model")
    assert findings == [warning + " " + reference]
    with pytest.raises(ValueError):
        verify_transform_log(warning)
    result, calls = simulated_save(tmp_path, monkeypatch, plate_model(tmp_path / "model"),
                                   diagnostics=(findings, findings))
    assert len(calls) == 2 and result["status"] == "partial"
    assert all(a["verification"] == "unverified" for a in result["artifacts"])
    assert findings[0] in result["warnings"]
    checks = {c["name"]: c["status"] for c in result["checks"]}
    assert checks["native_transform_geometry"] == "passed" and checks["ale_mesh_references_resolved"] == "missing"


@pytest.mark.parametrize("before,after", [([], ["new"]), (["lost"], []), (["first"], ["second"])])
def test_changed_ale_reference_fails_even_if_geometry_matches(tmp_path, monkeypatch, before, after):
    result, _ = simulated_save(tmp_path, monkeypatch, plate_model(tmp_path / "model"), diagnostics=(before, after))
    assert result["status"] == "failed" and not result["artifacts"]
    assert result["data"]["differences"][0]["field"] == "unresolved_ale_references"


def test_shell_and_solid_ids_overlap_but_typed_part_membership_is_unique():
    from types import SimpleNamespace

    from ls_prepost_mcp.embedded import scoped_mesh_state

    types = SimpleNamespace(NODE=1, PART=9, SHELL=2, SOLID=3, BEAM=4)
    domains = {100: 2, 200: 3}

    def get(key, type=None, id=None):
        if key == "inquiry_part_type_u":
            assert type == types.PART
            return domains[id]
        if key == "element_ids":
            return [] if type == types.BEAM else [1]
        if key == "element_connectivity":
            return list(range(1, 5 if type == types.SHELL else 9))
        return dict(num_shell_elements=1, num_solid_elements=1, num_elements=2, num_beam_elements=0,
                    validpart_ids=[100, 200], elemofpart_ids=[1], num_nodes=8, node_ids=list(range(1, 9)),
                    node_x=[0]*8, node_y=[1]*8, node_z=[2]*8)[key]

    def observe():
        dc = SimpleNamespace(Type=types, get_data=get)
        return scoped_mesh_state(dc, None, {"verify_transformed_mesh": True})["mesh_digest"]

    original = observe()
    domains.update({100: 3, 200: 2})
    swapped = observe()
    assert {key for key in original if original[key] != swapped[key]} == {"part_membership"}
    domains[100] = 2
    with pytest.raises(ValueError, match="repeated"):
        observe()
