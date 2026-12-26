"""Check the published K-agent speed runs without distributing the original decks."""

import asyncio
import csv
import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from examples.workflows import tube_speed_sweep as client

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs/decisions/evidence/a09-tube-speed"
TABLES = ROOT / "examples/workflows"


def test_cached_sources_and_all_velocity_edits():
    report = json.loads((DATA / "observations.json").read_bytes())
    sources = {Path(s["path"]).name: s["sha256"] for s in report["sources"]}
    assert sources == client.ORIGINAL
    assert report["native_executed"] is False and report["solver_executed"] is False
    assert report["unit_system"] == "mm-ton-s" and report["unit_declaration_lines"] == [3, 99]
    assert report["source_velocity_line"] == 102 and report["field_columns"] == [51, 60]
    assert report["part_id"] == 1 and report["styp"] == 2 and report["component"] == "vz"
    assert report["original_vz_mm_s"] == -10000 and report["original_speed_m_s"] == 10
    assert [s["profile"] for s in report["runs"]] == ["compact", "full"]
    jobs, files = set(), set()
    for result, profile in zip(report["runs"], ("compact", "full"), strict=True):
        name = "study" if profile == "compact" else "reference"
        assert result["table"] == f"tube_speed_{name}.csv"
        table = TABLES / result["table"]
        text = table.read_text(encoding="utf8")
        assert hashlib.sha256(text.encode()).hexdigest() == result["table_sha256_lf"]
        rows = client.table(table.read_bytes())
        assert len(rows) == 9
        for i, (line, case, recorded) in enumerate(
            zip(csv.DictReader(text.splitlines()), rows, result["cases"], strict=True)
        ):
            target = Decimal(600 + 50 * i) if profile == "compact" else Decimal(6) + Decimal("0.5") * i
            speed = -int(1000 * target)
            assert line["id"] == case["id"] == recorded["id"]
            assert Decimal(line["speed_m_s"]) == Decimal(recorded["speed_m_s"]) == target
            assert case["vz_mm_s"] == recorded["vz_mm_s"] == Decimal(recorded["vz_field"]) == speed
            assert client.edit(case) == dict(
                op="set",
                keyword="*INITIAL_VELOCITY_GENERATION",
                match={"id": 1, "styp": 2},
                field="vz",
                value=speed,
            )
            assert len(recorded["vz_field"]) == 10
            assert recorded["job_id"] not in jobs and re.fullmatch("[a-f0-9]{32}", recorded["job_id"])
            jobs.add(recorded["job_id"])
            assert recorded["mesh_sha256"] == sources["mesh_tube.k"]
            assert re.fullmatch("[a-f0-9]{64}", recorded["main_sha256"])
            files.add(recorded["main_sha256"])
    assert len(jobs) == len(files) == 18


@pytest.mark.parametrize(
    "row",
    [
        "",
        "bad,0",
        "bad,0.0",
        "bad,-1",
        "bad,+1",
        "bad,600 mm/s",
        "bad,1e3",
        "bad,6.0001",
        "bad,10000",
        "bad,NaN",
        "bad,inf",
        "x,8,9",
        "x,1\nX,2",
        "=alert,1",
        "../case,6",
        "\n".join(f"case_{i},600" for i in range(51)),
    ],
)
def test_refuse_ambiguous_or_unrepresentable_speeds(row):
    with pytest.raises(ValueError):
        client.table(("id,speed_m_s\n" + row).encode())


def test_low_positive_speed_is_exact():
    (case,) = client.table(b"id,speed_m_s\nlow,0.001\n")
    assert case["vz_mm_s"] == -1
    assert case["directory"] == "decks/01_low"


def test_wrong_speed_column_rejected():
    with pytest.raises(ValueError, match="speed_m_s"):
        client.table(b"id,vz_mm_s\nlow,6\n")


def test_different_source_refuses_before_mcp(tmp_path, monkeypatch):
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    monkeypatch.setattr(client, "connect", lambda *_: pytest.fail("unexpected connection"))
    folder = tmp_path / "model"
    folder.mkdir()
    model = folder / "crash.k"
    model.write_bytes(b"unrelated")
    cases = tmp_path / "cases.csv"
    cases.write_bytes(b"id,speed_m_s\ncontrol,10\n")
    with pytest.raises(ValueError, match="Unexpected public source crash.k"):
        asyncio.run(client.run(model, cases, tmp_path / "output"))
    assert not (tmp_path / "output").exists()


def test_published_pair_is_verified_as_one_unit(tmp_path):
    folder = tmp_path / "decks" / "01_demo"
    folder.mkdir(parents=True)
    (folder / client.MAIN).write_bytes(b"main")
    (folder / client.MESH).write_bytes(b"include")
    case = dict(directory="decks/01_demo")
    state = dict(files={k: client.digest(folder / k) for k in client.ORIGINAL})
    client.check_output(tmp_path, case, state)
    (folder / client.MESH).write_bytes(b"changed")
    with pytest.raises(ValueError, match="Published case"):
        client.check_output(tmp_path, case, state)


def test_tube_reopen_identity():
    from datetime import datetime

    host = json.loads((DATA / "observations.json").read_bytes())
    runs = json.loads((DATA / "reopen.json").read_bytes())
    assert len(runs) == 2
    jobs = set()
    previous = None
    for source, native in zip(host["runs"], runs, strict=True):
        assert native["file_version"] == "4.13.0.1" and native["status"] == "passed"
        assert not any(native[k] for k in ("graphics", "solver", "exported")) and native["mode"] == "c"
        for case, row in zip(source["cases"], native["cases"], strict=True):
            assert case["job_id"] == row["host_job"] and row["status"] == "passed"
            assert all(case[k] == row[k] for k in ("main_sha256", "mesh_sha256", "id", "speed_m_s", "vz_mm_s"))
            assert row["counts"]["nodes"] == row["counts"]["elements"] == 1968
            assert [r["role"] for r in row["observations"]] == ["before_save", "after_reopen"]
            jobs.update((row["host_job"], row["save_job"]))
            for item in row["observations"]:
                started, ended = (datetime.fromisoformat(item[k]) for k in ("created_at", "finished_at"))
                assert (previous is None or previous <= started) and started <= ended
                previous = ended
                jobs.add(item["job_id"])
    assert len(jobs) == 72
