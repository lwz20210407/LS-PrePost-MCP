"""Synthetic checks for the public-solid audit. No vendor data or native process is used."""

import asyncio
import hashlib

import pytest

from examples.workflows import reviewed_cfile as batch
from examples.workflows import solid_keyword_audit as audit
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service


def report(name):
    """Independent synthetic report with separate totals, categories and native detail groups."""
    counts = dict(ELEMENT=5, KEYWORD=1, MAT=2 if name == "unused" else 1,
                  NODE=25 if name == "coincident" else 24, PART=1, SECTION=1, TITLE=1)
    groups = {k: [] for k in counts}
    numbers = {k: [0, 0, 0, 0] for k in counts}
    if name == "inverted":
        numbers["ELEMENT"][1] = 1
        groups["ELEMENT"].append("ELEMENT_SOLID(ID: 1): volume is negative")
    if name in ("missing_node", "coincident"):
        numbers["NODE"][2] = 1
        code = 19 if name == "missing_node" else 70
        groups["NODE"].append(f"NODE_NODE(ID: {code}) is unreferenced")
    if name == "missing_node":
        numbers["ELEMENT"][3] = 1
        groups["ELEMENT"].append("NODE(ID: 90) is not defined")
    if name == "unused":
        numbers["MAT"][2] = 1
        groups["MAT"].append("MAT_ELASTIC(ID: 901) is unreferenced")
    if name == "missing_material":
        numbers["MAT"][2] = 1
        numbers["PART"] = [0, 1, 0, 1]
        numbers["NODE"][0] = 24
        groups["MAT"].append("MAT_PIECEWISE_LINEAR_PLASTICITY(ID: 1) is unreferenced")
        groups["NODE"] = [f"NODE_NODE(ID: {i+1}): has no mass" for i in range(24)]
        groups["PART"] = ["PART_PART(ID: 1): No material (MID) defined", "MAT(ID: 902) is not defined"]
    lines = ["*Model Check Result"]
    for n, key in enumerate(("warning", "error", "unref", "undefine")):
        lines.append(f"Total {key} {sum(v[n] for v in numbers.values())}")
    for key, n in counts.items():
        w, e, u, d = numbers[key]
        lines.append(f"*{key} ({n}) Warning({w}) Error({e}) Unreferenced({u}) Undefine({d})")
    for key in counts:
        lines += ["*" + key, *groups[key]]
    return "\n".join([*lines, "*EndCheckInfo"])


@pytest.mark.parametrize("name", audit.PINS)
def test_all_details_are_matched_to_their_group(name):
    text = report(name)
    result = audit.native_findings(name, text)
    assert result["has_findings"] == (name not in ("clean", "duplicate_material", "stretched"))
    if name == "missing_material":
        assert result["totals"] == dict(warning=24, error=1, unref=1, undefine=1)
    if name in ("stretched", "duplicate_material"):
        assert "Host" in result["interpretation"]
    for altered in (text.replace("*NODE\n", "*MAT\n"), text.replace("ELEMENT (5)", "ELEMENT (6)"),
                    text.replace("*TITLE\n", "*TITLE\nunknown issue\n"), text[:-1]):
        with pytest.raises(ValueError):
            audit.native_findings(name, altered)


@pytest.mark.parametrize("name,original,wrong", [
    ("missing_node", "ID: 19", "ID: 90"), ("missing_node", "ID: 90", "ID: 19"),
    ("missing_material", "ID: 902", "ID: 901"), ("missing_material", "ID: 20", "ID: 21"),
    ("missing_material", "warning 24", "warning 0"), ("missing_material", "Warning(24)", "Warning(1)"),
    ("coincident", "unreferenced", "coincident"), ("inverted", "negative", "zero"),
    ("unused", "ID: 901", "ID: 1"), ("duplicate_material", "MAT (1)", "MAT (2)"),
])
def test_no_acceptance_from_counts_alone(name, original, wrong):
    text = report(name)
    assert original in text
    with pytest.raises(ValueError):
        audit.native_findings(name, text.replace(original, wrong))


def report414(name):
    """Build a separate error-first report and preserve the native 4.14 omissions."""
    import re

    text = report(name).replace("*TITLE (1) Warning(0) Error(0) Unreferenced(0) Undefine(0)\n", "")
    text = text.replace("*TITLE\n", "")
    if name in ("missing_material", "inverted"):
        text = text.replace("Total error 1", "Total error 0").replace("Error(1)", "Error(0)")
        text = text.replace("PART_PART(ID: 1): No material (MID) defined\n", "")
        text = text.replace("ELEMENT_SOLID(ID: 1): volume is negative\n", "")
    text = re.sub(r"Warning\((\d+)\) Error\((\d+)\)", r"Error(\2) Warning(\1)", text)
    text = re.sub(r"(Total warning \d+)\n(Total error \d+)", r"\2\n\1", text)
    text = re.sub(r"(\*(?:MAT|NODE)\n)([^\n]+ is unreferenced)", r"\1*Unreferenced\n\2", text)
    text = text.replace("NODE_NODE(ID: 1):", "*Warning\nNODE_NODE(ID: 1):")
    return re.sub(r"(\*(?:ELEMENT|PART)\n)([^\n]+ is not defined)", r"\1*Undefined\n\2", text)


@pytest.mark.parametrize("name", audit.PINS)
def test_native_report_interpretation_is_bound_to_version(name):
    text = report414(name)
    result = audit.native_findings(name, text, "4.14.0.1")
    assert "TITLE" not in result["counts"]
    assert result["has_findings"] == (name in ("missing_material", "missing_node", "unused", "coincident"))
    assert result["totals"]["error"] == 0
    if name == "inverted":
        assert "Host" in result["interpretation"] and "both" not in result["interpretation"]
    for wrong, version in ((text, "4.13.0.1"), (report(name), "4.14.0.1"), (text, "4.14.1.0"),
                           (text.replace("*SECTION\n", "*SECTION\n*TITLE\n"), "4.14.0.1")):
        with pytest.raises(ValueError):
            audit.native_findings(name, wrong, version)


@pytest.mark.parametrize("original,wrong", [
    ("ID: 902", "ID: 9"), ("ID: 17", "ID: 11"), ("*Warning", "*Error"),
    ("*Undefined", "*Unreferenced"), ("*Unreferenced", ""), ("Warning(24)", "Warning(1)"),
])
def test_native_414_report_still_checks_detail_groups_and_ids(original, wrong):
    text = report414("missing_material")
    assert original in text
    with pytest.raises(ValueError):
        audit.native_findings("missing_material", text.replace(original, wrong), "4.14.0.1")


@pytest.mark.parametrize("version", ("4.10.0.1", "4.11.0.1", "4.12.0.1"))
def test_legacy_missing_node_volume_diagnostic_does_not_grade_or_relabel_the_cell(version):
    name = "missing_node"
    original = report(name)
    extra = (original.replace("Total error 0", "Total error 1").replace("Error(0)", "Error(1)", 1)
             .replace("*ELEMENT\n", "*ELEMENT\nELEMENT_SOLID(ID: 1): volume is negative\n"))
    result = audit.native_findings(name, extra, version)
    assert "Volume is unverified" in result["interpretation"]
    assert result["totals"] == dict(error=1, warning=0, unref=1, undefine=1)
    repeat = audit.native_findings(name, original, version)
    assert "varies between runs" in repeat["interpretation"] and repeat["totals"]["error"] == 0
    assert "also reports negative volume" not in repeat["interpretation"]
    for changed in (extra.replace("ID: 1)", "ID: 2)"), extra.replace("ID: 90", "ID: 19"),
                    extra.replace("volume is negative", "volume is zero"),
                    extra.replace("volume is negative", "volume is negative\nELEMENT_SOLID(ID: 1): volume is negative"),
                    extra.replace("ELEMENT_SOLID(ID: 1): volume is negative\nNODE(ID: 90) is not defined",
                                  "NODE(ID: 90) is not defined\nELEMENT_SOLID(ID: 1): volume is negative"),
                    extra.replace("NODE(ID: 90) is not defined\n", ""),
                    extra.replace("Total error 1", "Total error 0"),
                    original.replace("ID: 19", "ID: 90"), original.replace("ID: 90", "ID: 19")):
        with pytest.raises(ValueError):
            audit.native_findings(name, changed, version)
    with pytest.raises(ValueError):
        audit.native_findings(name, extra, "4.13.0.1")
    with pytest.raises(ValueError):
        audit.native_findings(name, extra, "4.14.0.1")


def test_unknown_source_rejected_before_output_creation(tmp_path):
    source = tmp_path / "test_elementary_transform.k"
    source.write_bytes(b"*KEYWORD\n*END\n")
    with pytest.raises(ValueError, match="Unreviewed public model"):
        asyncio.run(audit.run(source, tmp_path / "out"))
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("change", [None, "reply", "program", "contract", "name"])
def test_host_only_prepare_checks_job_and_contract(tmp_path, monkeypatch, change):
    service = Service(Settings(tmp_path))

    async def prepare(session, profile, operation, **options):
        assert operation == "prepare_native_program"
        reply = service.prepare_native_program(**options)
        path = tmp_path / "jobs" / reply["job_id"]
        if change == "reply":
            reply["data"]["rendered_source"] += "exit"
        if change == "program":
            (path / "program.cfile").write_bytes(b"exit")
        if change == "contract":
            (path / "contract.json").write_text("{}")
        if change == "name":
            reply["job_id"] = "../external"
        return reply

    monkeypatch.setattr(batch, "call", prepare)
    plan = batch.prepare(None, "compact", tmp_path, audit.PROGRAM, [dict(name=audit.REPORT, kind="text")],
                         dict(nodes=24, elements=5))
    if change:
        with pytest.raises(ValueError):
            asyncio.run(plan)
    else:
        token = hashlib.sha256(audit.PROGRAM.encode()).hexdigest()
        assert asyncio.run(plan)["contract"]["sha256"] == token


def test_missing_or_oversized_job_file_is_not_trusted(tmp_path):
    path = tmp_path / "result"
    path.write_bytes(b"")
    with pytest.raises(ValueError, match="bounded"):
        batch.read_local(path)
    path.write_bytes(b"12345")
    with pytest.raises(ValueError, match="bounded"):
        batch.read_local(path, 4)
    assert batch.read_local(path, 5) == b"12345"


def _coverage_case():
    coverage = dict(complete=False, thresholds_incomplete=["aspect_ratio"], not_evaluated=[
        dict(keyword="*ELEMENT_SOLID", count=1, ids=[1], ids_truncated=False, reason="undefined node references"),
    ])
    return dict(complete=False, quality=dict(quality_coverage=coverage), thresholds_not_applied=[], threshold_violations=0)


def test_public_solid_audit_preserves_missing_corner_and_incomplete_limit():
    host = _coverage_case()
    assert audit._host_coverage("missing_node", host) == host["quality"]["quality_coverage"]
    with pytest.raises(ValueError, match="quality coverage"):
        audit._host_coverage("clean", host)
    host.update(complete=True, quality=dict(quality_coverage=dict(complete=True)))
    assert audit._host_coverage("clean", host) == {"complete": True}
    with pytest.raises(ValueError, match="quality coverage"):
        audit._host_coverage("missing_node", host)


@pytest.mark.parametrize("change", ["complete", "wrong_id", "truncated", "limit", "not_applied", "violations"])
def test_missing_corner_does_not_allow_other_coverage_gaps(change):
    host = _coverage_case()
    coverage = host["quality"]["quality_coverage"]
    if change == "complete":
        host["complete"] = True
    elif change == "wrong_id":
        coverage["not_evaluated"][0]["ids"] = [2]
    elif change == "truncated":
        coverage["not_evaluated"][0]["ids_truncated"] = True
    elif change == "limit":
        coverage["thresholds_incomplete"] = []
    elif change == "not_applied":
        host["thresholds_not_applied"] = ["aspect_ratio"]
    else:
        host["threshold_violations"] = 1
    with pytest.raises(ValueError, match="quality coverage"):
        audit._host_coverage("missing_node", host)
