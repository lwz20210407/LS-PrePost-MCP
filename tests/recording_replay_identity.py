"""Cross-check old A07 artifacts against the two documented generator changes."""

import hashlib
import json
from pathlib import Path

OLD_KEYWORD_L2 = "8e3cd8d7f2fe1e35ff2751f983afc0006ed5ed92895d4f57ff336250c6d92f4d"
OLD_D3PLOT_L2 = "88b4936689e2d4fa0d3c67dee8260aae3c574c052a5b8d9b1bed7a744942e12b"
CURRENT_KEYWORD_L2 = "ecf7b30df60e2aa57b012a11fc572201e56d12742b483e692dfa380119c7cb00"
CURRENT_D3PLOT_L2 = "00b8612ba9140a7d33d43e94a977a1863dfaf789ac919a5b6367e71a7811ca7a"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def compare_generation(result, original, *, recognized_views=()):
    """Preserve all original hashes, including the audit before reclassification."""
    files = {Path(a["path"]).name: digest(Path(a["path"]).read_bytes()) for a in result["artifacts"]}
    assert len(files) == len(result["artifacts"]) == 5
    assert files == {Path(a["path"]).name: a["sha256"] for a in result["artifacts"]}
    if recognized_views:
        assert files["test_recording_l2.py"] == CURRENT_D3PLOT_L2
        files["test_recording_l2.py"] = OLD_D3PLOT_L2
        audit = json.loads((Path(result["data"]["recipe"]).parent / "audit.json").read_bytes())
        assert files["audit.json"] == digest(json.dumps(audit, indent=2, ensure_ascii=False).encode())
        assert audit["unverified_lines"] == result["data"]["unverified_lines"]
        changed = [row for row in audit["retained"] if row["source_line"] in recognized_views]
        assert tuple(row["source_line"] for row in changed) == recognized_views
        for row in changed:
            assert row["kind"] == "view"
            row["kind"] = "unverified"
        audit["unverified_lines"] = sorted([*recognized_views, *audit["unverified_lines"]])
        files["audit.json"] = digest(json.dumps(audit, indent=2, ensure_ascii=False).encode())
    else:
        assert files["test_recording_l2.py"] == CURRENT_KEYWORD_L2
        files["test_recording_l2.py"] = OLD_KEYWORD_L2
    assert files == original
