"""Q01/Q02: a native read of both unmodified 971 volumes, distinct from the LASSO workaround."""

import hashlib
import json
import sys
from pathlib import Path

import pytest

from examples.workflows import hemi_draw_native as native
from examples.workflows import hemi_draw_source as raw
from ls_prepost_mcp.fringe_image import compare

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/decisions/evidence/q12-hemi-draw/original-413.json"
RECEIPT = json.loads(FILE.read_bytes())
HOST = json.loads(FILE.with_name("host.json").read_bytes())["observations"]
RUN = RECEIPT["observed"]
PLAN, FIELD, INV = RUN["plan"], RUN["field"], RUN["inventory"]


def fingerprint(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_readback_pins_both_original_volumes_and_keeps_reader_failures_distinct():
    assert fingerprint(FILE) == "c16a9586ea130ae8fb58833618bc226cc393e751eb79064575628e1f4995819e"
    assert RECEIPT["source_head"] == "46faa7f5fd99313f903b0250a0740d05c4309f7f"
    assert RECEIPT["source_tree"] == "0979a0351a9c694ec2bcee7edcd4a0ab33ba11a2"
    for name, expected in RECEIPT["readback_client_sha256_lf"].items():
        assert fingerprint(ROOT / name) == expected
    hashes = {k: d for k, (_, d) in raw.INPUTS.items() if ".d3plot" in k}
    assert PLAN["original_sha256"] == hashes and PLAN["source"] == raw.SOURCE
    assert not PLAN["compatibility_copy"] and PLAN["operation"] == "run_script" and PLAN["profile"] == "compact"
    for host in HOST.values():
        assert host["original"]["result_info"]["status"] == "failed"
        if copy := host["compatibility_copy"]:
            assert copy["sha256"]["d3plot"] != hashes["hemi_draw.d3plot"]
            assert copy["inventory"]["job"] != INV["job_id"]
            assert all(copy["fields"][0][k] == PLAN[k] for k in ("state", "time", "quantity", "minimum", "maximum"))


def test_final_inventory_uses_the_continuation_and_reports_untitled_parts():
    assert FIELD["version"] == INV["version"] == "4.13.0.1"
    assert FIELD["job"] != INV["job_id"] and FIELD["pid"] != INV["pid"]
    for job in (FIELD, INV):
        assert job["returncode"] == 0 and job["graphics"] is False
    assert INV["nodes"] == 1603 and INV["active_shells"] == 1453
    times = INV["times"]
    assert len(times) == INV["current_state"] == 32 and times[0] == 0.0
    assert all(a < b for a, b in zip(times, times[1:]))
    assert times[-2:] == [5.998927593231201, 6.000560283660889]
    assert INV["parts"] == [{"id": k, "title": ""} for k in range(1, 6)]
    assert native.sha(native.probe.SCRIPT) == PLAN["inventory"]


def test_original_part_tensor_and_rendered_extrema_at_the_same_time():
    assert PLAN["part"] == 1 and PLAN["units"] == "as_stored"
    assert FIELD["rows"] == PLAN["ids"] == 528 and FIELD["files"].keys() == native.EXPECTED.keys()
    assert PLAN["candidate_layer"] == "inner" and PLAN["candidate_point"] == FIELD["point"]["point"] == 2
    assert FIELD["point"]["mismatched_entities"] == [528, 0, 528]
    assert FIELD["point"]["max_absolute_error"] == 0.0 and 0 < FIELD["max_abs_error"] < 5.4e-8
    assert PLAN["state"] == 30 and INV["times"][29] == PLAN["time"]
    assert RECEIPT["image_pixels"] == [3300, 2550] and RECEIPT["title_checked"] is False
    extrema = {PLAN[k]["id"]: PLAN[k]["value"] for k in ("minimum", "maximum")}
    assert extrema == {165: 0.022181225659302972, 391: 0.4951667086068254}
    image = FIELD["image"]
    assert not compare(image, time=PLAN["time"], values=extrema)
    assert "time" in compare(image, time=INV["times"][30], values=extrema)
    assert "max_id" in compare(dict(image, max_id=165), time=PLAN["time"], values=extrema)


@pytest.mark.parametrize("state", [1, 0, -1, True, 2.5, 33])
def test_invalid_state_rejected_before_read_or_launch(state, tmp_path):
    with pytest.raises(ValueError, match="noninitial"):
        native.prepare(tmp_path, state, "isometric")


def test_preparation_is_the_default_and_verify_does_not_launch(monkeypatch, tmp_path):
    source, output = tmp_path / "input", tmp_path / "prior"
    source.mkdir()
    output.mkdir()
    argv = ["hemi_draw_native", str(source)]
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(native, "prepare", lambda *args: (PLAN,))
    monkeypatch.setattr(native, "execute", lambda *args: pytest.fail("unexpected native launch"))
    assert native.main() == PLAN
    config, exe = tmp_path / "lsppconf", tmp_path / "stub"
    config.touch()
    exe.touch()
    argv.extend(["--verify", str(output), "--config", str(config), "--executable", str(exe)])
    monkeypatch.setattr(native, "verify", lambda *args: RUN)
    assert native.main() == RUN
    assert not list(output.iterdir())
