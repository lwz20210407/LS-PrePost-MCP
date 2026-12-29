"""A09. Preserve fixed VZ column layout, unrelated cards and strict target ownership."""

import csv
import json
from pathlib import Path
from xml.etree import ElementTree

import pytest

from ls_prepost_mcp.service import Service
from tests.test_velocity_sweep import PART, args, card, identity, model, no_dispatch

OTHER = PART.replace("Projectile", "Other").replace("         7", "         8")
SET = "*SET_PART_LIST\r\n        25\r\n         8\r\n"
PARAM = "*PARAMETER\r\nRspeed,45.5\r\n"


@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("before,after", [
    ("-10.0     ", "-600.0    "),
    ("  -10.0   ", "  -600.0  "),
    ("     -1.0 ", "-600.0    "),
    ("-10.0     ", "-10.0     "),
])
def test_preserve_exact_target_column_for_edit_and_resume(tmp_path, monkeypatch, nested, before, after):
    pytest.importorskip("ansys.dyna.core")
    service, source = model(tmp_path, velocity=card(vz=before), nested=nested)
    original = {p: identity(p) for p in source.parent.glob("*.k")}
    request = args(source, [float(after), 30.25])
    result = service.run_sweep(**request, max_cases=1)
    assert result["data"]["counts"] == {"succeeded": 1, "pending": 1}, result["data"]["cases"]
    base = Path(result["data"]["directory"])
    first = result["data"]["cases"][0]
    edited = base / first["edited_file"]
    assert edited.read_bytes() == (source.parent / edited.name).read_bytes().replace(before.encode(), after.encode(), 1)
    saved = {p: identity(p) for p in (base / "c00").rglob("*") if p.is_file()}
    request["resume_job_id"] = base.name
    final = service.run_sweep(**request)
    assert final["status"] == "succeeded"
    with (base / "summary.csv").open(encoding="utf8", newline="") as stream:
        rows = list(csv.DictReader(stream, strict=True))
    assert [float(row["written_vz"]) for row in rows] == [float(after), 30.25]
    for row in rows:
        changed = base / row["edited_file"]
        assert row["edited_sha256"] == identity(changed)[1]
        assert float(changed.read_bytes().splitlines()[int(row["line"]) - 1][50:60]) == float(row["written_vz"])
    svg = ElementTree.parse(base / "velocity.svg")
    assert [float(t.text.split()[-1]) for t in svg.findall(".//{*}title")] == [float(after), 30.25]
    monkeypatch.setattr(Service, "edit_keywords", no_dispatch)
    assert service.run_sweep(**request) == final
    assert all(identity(p) == v for p, v in (original | saved).items())


@pytest.mark.parametrize("unrelated", [
    PARAM + card(pid=8, vz="&speed"),
    SET + card(pid=25, styp=1),
    SET + PARAM + card(pid=25, styp=1, vz="&speed"),
])
def test_edit_does_not_touch_provably_distinct_other_velocity(tmp_path, unrelated):
    pytest.importorskip("ansys.dyna.core")
    original = card() + OTHER + unrelated
    service, source = model(tmp_path, velocity=original, nested=True)
    result = service.run_sweep(**args(source, [-900]))
    assert result["status"] == "succeeded", result["data"]
    row, = result["data"]["cases"]
    target = Path(result["data"]["directory"]) / row["edited_file"]
    assert target.read_bytes() == original.replace("     -10.0", "    -900.0", 1).encode()
    assert json.loads((target.parent.parent / "job.json").read_bytes())["result"]["status"] == "succeeded"


@pytest.mark.parametrize("ambiguous", [
    card(pid="&unknown"), card(pid=8, styp="&unknown"), card(styp=1, pid=25),
    SET.replace("         8", "         7") + card(styp=1, pid=25),
    SET * 2 + card(styp=1, pid=25), card(pid=25, styp=3),
    PARAM + card(vz="&speed"), card(pid=8, styp=4),
])
def test_unresolved_or_overlapping_velocity_still_fails_before_dispatch(tmp_path, ambiguous):
    pytest.importorskip("ansys.dyna.core")
    service, source = model(tmp_path, velocity=card() + OTHER + ambiguous)
    with pytest.raises(ValueError):
        service.run_sweep(**args(source, [-900]))
    assert not service.jobs.root.exists()
