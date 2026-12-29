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


def verify_current_capture(run, raw):
    assert run["schema"] == 3 and run["version"] == "4.13.0.1"
    assert run["head"] == "bbd99685d45173795822b1aff599f5c12858c045"
    assert run["tree"] == "831c8de3da4a678325062935efb799940c51b032"
    assert run["snapshot"] == "aa815b9b3e6ef36ed2d0fc44779fd6686488d71b2b8cace1011f255a2a97de48"
    assert run["exe"] == "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"
    capture = run["capture"]
    assert capture["entry"] == "full" and capture["isolated"] == "windows_job"
    assert capture["profile_unchanged"] and capture["transport"] == "win32"
    assert capture["closed"] == "closed" and not capture["after_alive"]
    assert capture["mode"] == "append" and capture["managed_steps"] == 0
    assert capture["bytes"] == len(raw) and capture["source"] == digest(raw)
    assert len({row["control_id"] for row in capture["lines"]}) == 1
    prefix = b""
    for i, (item, line) in enumerate(zip(capture["lines"], raw.splitlines(keepends=True), strict=True), 1):
        prefix += line
        assert item["command"] == line.decode().strip() and item["index"] == i
        assert item["through_byte"] == len(prefix) and item["sha256"] == digest(prefix)


def verify_current_artifacts(result, expected, generated_l2):
    files = {Path(row["path"]).name: digest(Path(row["path"]).read_bytes()) for row in result["artifacts"]}
    assert len(files) == len(result["artifacts"]) == 5
    assert expected == files == {Path(row["path"]).name: row["sha256"] for row in result["artifacts"]}
    assert files["test_recording_l2.py"] == generated_l2
