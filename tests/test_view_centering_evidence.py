"""Public G01 observations cover native images, not camera readback or a GUI session."""
import hashlib
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "docs/decisions/evidence/g01/centering.json"


def test_centering_matrix_preserves_both_original_failures_and_full_frame_replay():
    raw = RECORD.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "0ec0c7e287360fd844a65d822a77872bb352ae3e7717f18fecf3b35d22ffbeb5"
    data = json.loads(raw)
    jobs = set()
    last = None
    for phase in ("previous", "current"):
        matrix = data[phase]["matrix"]
        assert sorted(row["build"] for row in matrix) == ["410", "411", "412", "413", "414"]
        for row in matrix:
            if phase == "previous":
                assert row["counterexample"] == (
                    "gradient_background" if row["build"] == "410" else "fit_normalizes_scale")
            first, control, restored = row["runs"]
            assert first["pixel_sha256"] == restored["pixel_sha256"] != control["pixel_sha256"]
            assert first["color"] == restored["color"] != control["color"]
            for run, part in zip(row["runs"], [3, 1, 3], strict=True):
                assert run["job"] not in jobs
                jobs.add(run["job"])
                start = datetime.fromisoformat(run["start"])
                assert last is None or start >= last
                last = datetime.fromisoformat(run["end"])
                assert last > start
                assert run["pid"] == part and run["input_sha256"] == first["input_sha256"]
                assert run["program"][:6] == ["front", "parallel", f"m {part}", "ac", "pall", "zoom 2"]
                assert not run["zoom_echoed"]
                w, h = run["frame"]
                x0, y0, x1, y1 = run["face"]
                assert (x0 + x1 + 1, y0 + y1 + 1) == (w, h)
                expected_width = 760 if phase == "current" and part == 3 else 1140
                assert (x1 - x0 + 1, y1 - y0 + 1) == (expected_width, 1140)
    assert len(jobs) == 30
