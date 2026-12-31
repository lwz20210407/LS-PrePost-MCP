"""P09. Preserve scope, file, field and line when assembly or parameter resolution is unsafe."""

import asyncio

import pytest

from examples.workflows.engineering_request import call, connect
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service
from tests.test_transform_roundtrip import plate_model


def _result(path, **kwargs):
    return JobResult.model_validate(Service(Settings(path.parent)).check_model(str(path), **kwargs))


def _parameter_case(root, field=b"&UNDEF", prefix=b"", *, include=True):
    path = root / "assembly.k"
    part = b"*PART\nliteral &not_a_reference\n$ &also_not_a_reference\n10,," + field + b"\n"
    if include:
        (root / "part.k").write_bytes(part)
        part = b"*INCLUDE\npart.k\n"
    path.write_bytes(b"*KEYWORD\n" + prefix + part + b"*END\n")
    return path


@pytest.mark.parametrize("keyword", ["*INCLUDE_TRANSFORM", "*INCLUDE_AUTO_OFFSET"])
@pytest.mark.parametrize("include_mesh", [True, False])
def test_transformed_instances_are_never_audited_as_repeated_unshifted_nodes(tmp_path, keyword, include_mesh):
    deck = plate_model(tmp_path / "model")
    deck.write_bytes(deck.read_bytes().replace(b"*INCLUDE_TRANSFORM", keyword.encode("ascii")))
    payloads = {p: p.read_bytes() for p in deck.parent.glob("*.k")}
    job = _result(deck, include_mesh=include_mesh)
    assert job.status == "failed" and not job.execution_accepted
    assert keyword in job.error["message"] and str(deck) in job.error["message"]
    assert job.data["read_only"] and not job.data["complete"] and not job.data["ok"]
    assert not job.artifacts and not job.evidence and not job.job_id
    assert not job.data.keys() & {"references", "quality", "errors"}
    assert {p: p.read_bytes() for p in deck.parent.glob("*.k")} == payloads


@pytest.mark.parametrize("include_mesh", [False, True])
@pytest.mark.parametrize(("token", "prefix", "kind"), [
    (b"&UNDEF", b"", "undefined_parameter"),
    (b"-&UNDEF", b"", "undefined_parameter"),
    (b"<&UNDEF+1>", b"", "undefined_parameter"),
    (b"&fraction", b"*PARAMETER\nRfraction,1.5\n", "parameter_error"),
    (b"&text", b"*PARAMETER\nCtext,blue\n", "parameter_error"),
])
def test_bad_part_mid_in_nested_member_has_exact_site_and_no_invented_id(tmp_path, token, prefix, kind, include_mesh):
    path = _parameter_case(tmp_path, token, prefix)
    job = _result(path, include_mesh=include_mesh)
    assert job.status == "succeeded" and job.check_status == "failed"
    assert not job.data["ok"] and not job.data["complete"] and job.data["read_only"]
    assert not job.data["references"]["dangling"]
    defect, = [entry for entry in job.data["errors"] if entry["kind"] == "parameter_field"]
    assert defect["count"] == 1
    record, = defect["sample"]
    assert record["file"] == str(tmp_path / "part.k") and record["line"] == 4
    assert record["keyword"] == "*PART" and record["field"] == "mid" and record["row"] == 10
    assert record["kind"] == kind and record["raw"] == token.decode("ascii")
    assert record["entity"] == "part" and record["id"] == 10
    assert record["message"] and record["parameter"]
    assert {c.name: c.status for c in job.checks}["defect:parameter_field"] == "failed"


@pytest.mark.parametrize(("card", "field"), [
    (b"*NODE\n&missing,1,2,3\n", "nid"),
    (b"*NODE\n11,&missing,2,3\n", "x"),
    (b"*PART\npart\n&missing,1,2\n", "pid"),
])
def test_parameter_resolution_error_for_keys_and_coordinates_is_not_a_clean_scan(tmp_path, card, field):
    path = tmp_path / "node.k"
    path.write_bytes(b"*KEYWORD\n" + card + b"*END\n")
    job = _result(path)
    assert job.status == "succeeded" and job.check_status == "failed"
    assert not job.data["complete"] and not job.data["ok"]
    defect, = [e for e in job.data["errors"] if e["kind"] == "parameter_field"]
    sample, = defect["sample"]
    assert sample["field"] == field and sample["raw"] == "&missing"
    assert sample["file"] == str(path) and sample["line"] == 2 + card.count(b"\n") - 1
    assert sample["kind"] == "undefined_parameter"
    if field == "x":
        assert sample["entity"] == "node" and sample["id"] == 11
    else:
        assert "id" not in sample and "entity" not in sample


def test_resolved_numeric_field_still_reports_its_real_dangling_id_and_ignores_text(tmp_path):
    path = _parameter_case(tmp_path, b"&valid", b"*PARAMETER\nIvalid,123\n")
    job = _result(path)
    assert job.status == "succeeded"
    assert [e["kind"] for e in job.data["errors"]] == ["dangling_references"]
    missing, = job.data["errors"][0]["sample"]
    assert missing["id"] == 123 and missing["kind"] == "material"


def test_literal_titles_and_comments_are_not_numeric_fields(tmp_path):
    path = _parameter_case(tmp_path, b"", include=False)
    job = _result(path)
    assert job.status == "succeeded" and job.data["complete"] and job.data["ok"]
    assert job.check_status == "passed" and not job.data["errors"]


@pytest.mark.parametrize("profile", ["full", "compact"])
def test_stdio_distinguishes_unsupported_instancing_and_an_invalid_reference(tmp_path, profile):
    pytest.importorskip("mcp")

    async def exercise():
        root = tmp_path / "work"
        root.mkdir()
        transformed = plate_model(root / "shifted")
        invalid = _parameter_case(root)
        async with connect(root, profile) as client:
            reply = await call(client, profile, "check_model", model=str(transformed))
            assert reply["status"] == "failed" and "*INCLUDE_TRANSFORM" in reply["error"]["message"]
            reply = await call(client, profile, "check_model", model=str(invalid))
            job = JobResult.model_validate(reply)
            assert job.check_status == "failed" and not job.data["complete"]
            assert job.data["errors"][0]["sample"][0]["field"] == "mid"

    asyncio.run(exercise())


def test_malformed_parameter_definition_is_a_defect_even_without_a_reference(tmp_path):
    path = tmp_path / "bad.k"
    path.write_bytes(b"*KEYWORD\n*PARAMETER\nRbad-name,10\n*END\n")
    job = _result(path)
    assert job.status == "succeeded" and job.check_status == "failed"
    assert not job.data["ok"] and not job.data["complete"]
    defect, = [e for e in job.data["errors"] if e["kind"] == "parameter_field"]
    item, = defect["sample"]
    assert item["line"] == 3 and item["file"] == str(path) and item["keyword"] == "*PARAMETER"
    assert "Invalid parameter name" in item["message"]


def test_fields_observe_local_parameter_scopes_and_bound_the_diagnostic_sample(tmp_path):
    path = tmp_path / "assembly.k"
    path.write_bytes(b"*KEYWORD\n*INCLUDE\nlocal.k\n*INCLUDE\nother.k\n*END\n")
    (tmp_path / "local.k").write_bytes(b"*PARAMETER_LOCAL\nIlocal,123\n*PART\nlocal\n1,,&local\n")
    other = tmp_path / "other.k"
    other.write_bytes(b"*PART\n" + b"".join(f"part {i}\n{i},,&local\n".encode() for i in range(2, 56)))
    job = _result(path)
    assert not job.data["complete"] and not job.data["ok"]
    defect, = [e for e in job.data["errors"] if e["kind"] == "parameter_field"]
    assert defect["count"] == 54 and len(defect["sample"]) == 50
    assert {entry["file"] for entry in defect["sample"]} == {str(other)}
    assert {entry["row"] for entry in defect["sample"]} == set(range(2, 52))
    assert job.data["references"]["dangling"] == 1
