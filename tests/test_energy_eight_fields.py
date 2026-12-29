"""Reproduce the simultaneous eight-channel GLSTAT and out-of-order part ID controls."""

import csv
import hashlib
import json
import re
from pathlib import Path

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

FOLDER = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/q12-review-round5"
FIELDS = ("total_energy", "kinetic_energy", "internal_energy", "hourglass_energy",
          "sliding_energy", "external_work", "damping_energy", "eroded_energy")
VALUES = ((120, 8, 64, 2, 1, 7, 3, 5), (135, 16, 80, 6, -4, 20, 7, 9), (148, 10, 96, 12, 3, 36, 4, 2))
PARTS = {(90, 0): (10, 1), (90, 1): (11, 2), (90, 2): (12, 3),
         (10, 0): (54, 7), (10, 1): (69, 14), (10, 2): (84, 7)}


def inputs(tmp_path):
    whole, parts = tmp_path / "glstat", tmp_path / "matsum"
    text, matsum = "", ""
    for i, sample in enumerate(VALUES):
        text += f"time.... {i}\n"
        for key, value in zip(FIELDS, sample, strict=True):
            text += f"{key.replace('_', ' ')}.... {value}\n"
        matsum += f"time = {i}\n"
        for pid in (90, 10):
            internal, kinetic = PARTS[pid, i]
            matsum += f"mat.#= {pid} inten= {internal} kinen= {kinetic}\n"
    whole.write_bytes(text.encode("ascii"))
    parts.write_bytes(matsum.encode("ascii"))
    return whole, parts


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_limits_never_change_energy_rows_or_part_ids(tmp_path):
    proof = (FOLDER / "eight-fields-d81.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(proof).hexdigest() == "cc872fca8f3cf5c2c143c6ede2f6ece170f2e6ed3a67716ae472962d81899621"
    evidence = json.loads(proof)
    assert evidence["source"]["head"] == "76d4aff0815fcca9292c0b0eeda88cc1c5389560"
    assert evidence["native_executed"] is evidence["solver_executed"] is False
    whole, parts = inputs(tmp_path)
    service = Service(Settings(tmp_path / "jobs", allowed_roots=(tmp_path,)))
    jobs = set()
    for limit, verdict in ((None, None), (.125, True), (.124, False)):
        options = {} if limit is None else {"hourglass_ratio_limit": limit}
        result = service.check_energy(str(whole), "J", time_units="s", input_format="ascii",
                                      matsum_path=str(parts), native_check=False, include_parts=True, **options)
        assert result["status"] == "succeeded" and result["data"]["passed"] is verdict
        files = {Path(a["path"]).name: Path(a["path"]) for a in result["artifacts"]}
        combined, detail = files["energy_balance.csv"], files["part_energy.csv"]
        for i, data in enumerate(read_rows(combined)):
            assert float(data["time"]) == i
            assert tuple(float(data[k]) for k in FIELDS) == VALUES[i]
            assert float(data["balance_residual"]) == (0, 2, -1)[i]
        assert len(read_rows(combined)) == 3
        lines = read_rows(detail)
        assert len(lines) == 6
        assert {(int(row["part_id"]), float(row["time"])):
                (float(row["internal_energy"]), float(row["kinetic_energy"])) for row in lines} == PARTS
        for profile in ("full", "compact"):
            receipt, = [r for r in evidence["runs"] if r["profile"] == profile and r["limit"] == limit]
            assert receipt["verdict"] is verdict
            assert re.fullmatch("[0-9a-f]{32}", receipt["job"]) and receipt["job"] not in jobs
            jobs.add(receipt["job"])
            assert receipt["input"] == [digest(whole), digest(parts)]
            assert receipt["global_csv"] == digest(combined) and receipt["parts_csv"] == digest(detail)
    assert len(jobs) == len(evidence["runs"]) == 6
