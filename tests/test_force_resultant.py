"""Q06 ASCII vector norms, one record at a time with no side or frame mixing."""

import csv
import hashlib
import math

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.service import Service

CONTACT = """Example
 slave 2 time 0 x -3 y 4 z 0 mass 2
 master 2 time 0 x 5 y 0 z -12 mass 1
 slave 2 time 1 x 2 y 3 z 6 mass 2
 master 2 time 1 x -2 y -3 z -6 mass 1
"""
SECTION = """Example
line#1 section# time x-force y-force z-force magnitude
line#2 resultant moments x-moment y-moment z-moment magnitude
line#3 centroids x y z area
1 0 1 1 1 1.7321
ac ID = 123 8 9 10 15
1 2 3 5
1 2 3D+0 4 0 5
ac ID = 123 1 2 3 4
1 2 3 4
"""


def extract(tmp_path, database, content, **kwargs):
    p = tmp_path / database
    p.write_text(content, encoding="ascii")
    original = p.read_bytes()
    service = Service(Settings(tmp_path))
    result = JobResult.model_validate(service.extract_database(
        str(p), database, kwargs.pop("component", "resultant_force"), "kN", time_units="ms", **kwargs))
    assert p.read_bytes() == original
    if result.status == "failed":
        assert not result.artifacts
        return result, []
    assert result.status == "succeeded" and len(result.artifacts) == 1
    artifact = result.artifacts[0]
    assert artifact.verification == "verified"
    with open(artifact.path, "rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == artifact.sha256
    with open(artifact.path, newline="", encoding="utf8") as stream:
        return result, list(csv.DictReader(stream))


@pytest.mark.parametrize("side_a,side_b", [("slave", "master"), ("SURFA", "SURFB")])
def test_contact_resultant_keeps_each_side_and_signed_inputs(tmp_path, side_a, side_b):
    src = CONTACT.replace("slave", side_a).replace("master", side_b)
    r, rows = extract(tmp_path, "rcforc", src, entity_ids=[2])
    assert r.data["source_column_names"] == ["x", "y", "z"]
    assert r.data["entity_metadata"]["derived_component"]["components"] == ["x_force", "y_force", "z_force"]
    assert r.data["units"] == "kN" and r.data["time_units"] == "ms"
    assert r.data["ids"] == [2, 2] and r.data["column_key"] == ["entity_id", "side"]
    assert [(float(row["time"]), int(row["side"]), float(row["resultant_force"])) for row in rows] == [
        (0, 0, 5), (0, 1, 13), (1, 0, 7), (1, 1, 7)]
    raw, signed = extract(tmp_path, "rcforc", src, component="x_force")
    assert "derived_component" not in raw.data["entity_metadata"]
    assert [float(row["x_force"]) for row in signed] == [-3, 5, 2, -2]


def test_section_norm_is_distinct_from_the_printed_magnitude(tmp_path):
    computed, rows = extract(tmp_path, "secforc", SECTION)
    stored, printed = extract(tmp_path, "secforc", SECTION, component="force_magnitude")
    assert computed.data["source_column_names"] == ["x-force", "y-force", "z-force"]
    assert computed.data["entity_metadata"]["local_frame_reference"][0]["id"] == 123
    assert "derived_component" not in stored.data["entity_metadata"]
    assert [float(r["resultant_force"]) for r in rows] == [math.sqrt(3), 5.]
    assert [float(r["force_magnitude"]) for r in printed] == [1.7321, 5.]


def test_scaled_hypot_avoids_spurious_square_overflow(tmp_path):
    _, rows = extract(tmp_path, "rcforc", "slave 9 time 0 x 3D+205 y 4D+205 z 0 mass 0\n")
    assert float(rows[0]["resultant_force"]) == pytest.approx(5e205)


@pytest.mark.parametrize("text", [
    "interface number, 2,is single surface-resultants are undefined\n",
    CONTACT.replace(" y 4", ""),
    CONTACT.replace("x -3 y 4", "x 1.7e308 y 1.7e308"),
    CONTACT.replace("x -3", "x NaN"),
    CONTACT.replace("master 2 time 1", "master 2 time 2"),
])
def test_no_norm_for_incomplete_invalid_or_nonfinite_records(tmp_path, text):
    result, _ = extract(tmp_path, "rcforc", text)
    assert result.status == "failed"


def test_no_cross_frame_norm_history(tmp_path):
    result, _ = extract(tmp_path, "secforc", SECTION.replace("123", "124", 1))
    assert result.status == "failed" and "reference changes" in result.error["message"]


def test_derived_column_cannot_claim_direct_native_comparison(tmp_path):
    result, _ = extract(tmp_path, "rcforc", CONTACT, native_check=True)
    assert result.status == "failed" and not result.job_id


@pytest.mark.parametrize("side,selector", [(0, "SA-2"), (1, "SB-2")])
def test_native_contact_uses_case_sensitive_staged_surface_label(tmp_path, monkeypatch, side, selector):
    from ls_prepost_mcp import native_results

    def finish(settings, jobs, action, params, source, build, parse):
        data = CONTACT.replace("master", "SURFB").replace("slave", "SURFA")
        (tmp_path / "input_data").write_text(CONTACT.replace(" 2 time", " 12 time") + data)
        build(tmp_path)
        return (tmp_path / "commands.cfile").read_text(encoding="utf8")

    monkeypatch.setattr(native_results, "finish_native", finish)
    commands = native_results.native_ascii(None, None, None, "rcforc", 3, 2, "N", side=side)
    assert f"ascii rcforc plot 3 {selector}" in commands.splitlines()


@pytest.mark.parametrize("content", [
    CONTACT.replace("slave", "SURFA", 1),
    CONTACT.replace("slave 2", "slave 12"),
    "{BEGIN LEGEND}\nSURFA 2 time 1 x 1 y 1 z 1 mass 0\n{END LEGEND}\n",
])
def test_ambiguous_or_absent_contact_label_does_not_guess(tmp_path, content):
    from ls_prepost_mcp.domain.results.ascii_forces import contact_side_token
    from ls_prepost_mcp.domain.results.lasso_backend import ResultsError

    source = tmp_path / "input_data"
    source.write_text(content)
    with pytest.raises(ResultsError, match="no unique written side"):
        contact_side_token(source, 2, 0)
