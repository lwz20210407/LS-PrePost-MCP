"""Reopen measured exports and compare their exact byte identities and model contents."""

import hashlib
import json
from datetime import datetime
from pathlib import Path

import pytest

from examples.workflows.macro_panel import _mesh

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "docs/decisions/evidence/a05-410-batch"
EARLY = json.loads((HERE / "observations.json").read_bytes())
RECENT = json.loads((HERE.parent / "a05-compact-session/observations.json").read_bytes())
EXPORTS = json.loads((HERE / "exports.json").read_bytes())


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def test_410_macro_preserves_the_same_request_program_and_measured_distance():
    data = (HERE / "observations.json").read_bytes().replace(b"\r\n", b"\n")
    assert _digest(data) == "289ae9679175e973974a255f02f0472161a5b951f94931962ca6e9aa16671fdb"
    assert EARLY["file_version"] == "4.10.0.1" and EARLY["fixed_file_version"] == "4.9.0.1"
    assert EARLY["raw"]["n01"]["file_count"] == 55
    assert EARLY["serial_processes"] == EARLY["private_desktops"] == 1
    assert EARLY["exe_sha256"] != RECENT["exe_sha256"] and EARLY["config_sha256"] != RECENT["config_sha256"]
    assert EARLY["output_body_lf_sha256"] != RECENT["output_body_lf_sha256"]
    for key in ("actual_git_revision", "tree", "source_snapshot_sha256", "source_files", "source_lf",
                "version_source", "source_macro_sha256", "source_model_sha256", "geometry", "selection", "dispatch",
                "native_macro_exec", "whole_file_dispatched", "automatic_task_promotion", "protected_user_settings_unchanged"):
        assert EARLY[key] == RECENT[key]
    batch, = EARLY["runs"]
    other = RECENT["runs"][0]
    for key in ("profile", "context", "route", "request_sha256", "bindings", "overrides", "bound", "bound_sha256",
                "bundle_sha256", "status", "error", "verified_artifacts", "counts", "program_sha256", "native_trace",
                "distance_printed", "distance_reference", "delta", "transport", "launch_mode", "graphics",
                "engine_status", "returncode"):
        assert batch[key] == other[key]
    assert len({job[k] for job in [batch, *RECENT["runs"]]
                for k in ("job", "actual_preparation", "prepared_macro")}) == 9
    assert batch["engine_status"] == "unverified" and batch["status"] == "succeeded"


@pytest.mark.parametrize("label,receipt,index", [
    ("410-batch", EARLY, 0), ("413-batch", RECENT, 0), ("413-session", RECENT, 1),
], ids=["410-batch", "413-batch", "413-session"])
def test_reopen_the_original_saved_keyword_bytes(tmp_path, label, receipt, index):
    assert set(EXPORTS) == {"410-batch", "413-batch", "413-session"}
    run = receipt["runs"][index]
    data = "".join(EXPORTS[label]).encode("ascii")
    assert len(data) == run["output_bytes"] and _digest(data) == run["output_sha256"]
    assert _digest(b"\n".join(data.splitlines()[2:])) == receipt["output_body_lf_sha256"]
    assert (b"V4.10.11-27Mar2024" if receipt is EARLY else b"v4.13.4") in data.splitlines()[0]
    restored = tmp_path / run["bindings"]["dst"]
    restored.write_bytes(data)
    assert _mesh(restored) == _mesh(ROOT / "examples/native/part_sets/panels.k")
    assert restored.read_bytes() == data


ADDED = HERE.parent / "a05-batch-versions"
ADDED_OBSERVATIONS = {
    "411": "65f28f48d8526e3ead685a283647a1b3413675ba8ed388925a4cf1d0a84df246",
    "412": "4de2dd03bacb422a0bf09cb4a668bac96c2b4468dc13de22d66f15f66608b77e",
    "414": "074130ff51267c3af76c9d8d0ef3373c4359c2b3d28913855c58f19d093a0210",
}
VERSIONS = {
    "410": ("4.10.0.1", "4.9.0.1", b"V4.10.11-27Mar2024"),
    "411": ("4.11.0.1", "4.9.0.1", b"2024/R2(4.11.3)-19Apr2024"),
    "412": ("4.12.0.1", "4.12.0.1", b"2025 R1 (v4.12.0) - 13Sep2024"),
    "413": ("4.13.0.1", "4.13.0.1", b"2026 R1 (v4.13.4)"),
    "414": ("4.14.0.1", "4.14.0.1", b"2027 R1 (v4.14) - 06Nov2026"),
}


def _receipts():
    receipts = {"410": EARLY, "413": RECENT}
    for tag, checksum in ADDED_OBSERVATIONS.items():
        raw = (ADDED / f"{tag}.json").read_bytes().replace(b"\r\n", b"\n")
        assert _digest(raw) == checksum
        receipts[tag] = json.loads(raw)
    return receipts


def test_five_batch_runs_used_one_macro_request_and_separate_processes():
    receipts = _receipts()
    assert receipts.keys() == VERSIONS.keys()
    for key in ("exe_sha256", "config_sha256"):
        assert len({receipt[key] for receipt in receipts.values()}) == 5
    runs = []
    reference = RECENT["runs"][0]
    for tag, receipt in receipts.items():
        assert (receipt["file_version"], receipt["fixed_file_version"]) == VERSIONS[tag][:2]
        assert receipt["private_desktops"] == 1 and receipt["protected_user_settings_unchanged"] is True
        assert receipt["automatic_task_promotion"] is receipt["native_macro_exec"] is False
        assert receipt["whole_file_dispatched"] is False
        for key in ("actual_git_revision", "tree", "source_snapshot_sha256", "source_files", "source_lf",
                    "version_source", "source_macro_sha256", "source_model_sha256", "geometry", "selection", "dispatch"):
            assert receipt[key] == RECENT[key], (tag, key)
        if tag != "413":
            assert len(receipt["runs"]) == receipt["serial_processes"] == 1
            assert receipt["raw"]["n01"]["file_count"] == 55
        batch, = (r for r in receipt["runs"] if r["context"] == "batch")
        assert batch["status"] == "succeeded" and batch["engine_status"] == "unverified"
        assert batch["bindings"] == dict(mstart=11, mend=37, dst="selected.k")
        assert batch["delta"] == [1, 1, 0] and batch["distance_printed"] == 1.41421
        assert abs(batch["distance_printed"] - 2 ** 0.5) < 0.000005
        for key in ("profile", "route", "request_sha256", "overrides", "bound", "bound_sha256", "bundle_sha256",
                    "error", "verified_artifacts", "counts", "program_sha256", "native_trace", "distance_reference",
                    "transport", "launch_mode", "graphics", "returncode"):
            assert batch[key] == reference[key], (tag, key)
        runs.extend(receipt["runs"])
    assert len(runs) == 6 and len({r["output_sha256"] for r in runs}) == 6
    assert len({r[k] for r in runs for k in ("job", "actual_preparation", "prepared_macro")}) == 18
    runs.sort(key=lambda r: r["started_at"])
    times = [datetime.fromisoformat(r[k]) for r in runs for k in ("started_at", "finished_at")]
    assert all(a < b for a, b in zip(times, times[1:]))
    assert RECENT["output_body_lf_sha256"] == receipts["414"]["output_body_lf_sha256"]
    assert len({r["output_body_lf_sha256"] for r in receipts.values()}) == 4


def _attributes(raw):
    cards = {}
    for line in raw.decode("ascii").splitlines():
        line = line.strip()
        if not line or line.startswith("$"):
            continue
        if line.startswith("*"):
            current = []
            cards.setdefault(line, []).append(current)
        else:
            current.append(line.replace(",", " ").split())
    sets = {}
    for kind in ("NODE", "SHELL", "PART"):
        for header, members in cards[f"*SET_{kind}_LIST"]:
            key = f"{kind}:{header[0]}"
            assert key not in sets
            sets[key] = [int(value) for value in members if int(value)]
    (section, thickness), = cards["*SECTION_SHELL"]
    assert list(map(float, thickness[:4])) == [0.1] * 4
    (elastic,), = cards["*MAT_ELASTIC"]
    parts = [[" ".join(name), list(map(int, ids[:3]))] for name, ids in cards["*PART"]]
    return dict(sets=sets, parts=parts, section=[int(section[0]), int(section[1]), float(thickness[0])],
                elastic=list(map(float, elastic[:4])))


@pytest.mark.parametrize("tag", VERSIONS)
def test_batch_keyword_preserves_mesh_sets_section_and_material(tmp_path, tag):
    raw = (ADDED / "exports.json").read_bytes().replace(b"\r\n", b"\n")
    assert _digest(raw) == "fca263f34f65e8ff6d25c61d11859d997bc49b2c04ed053aa9ad995b8a952abc"
    extra = json.loads(raw)
    assert set(extra) == {f"{version}-batch" for version in ADDED_OBSERVATIONS}
    data = "".join({**EXPORTS, **extra}[tag + "-batch"]).encode("ascii")
    receipt = _receipts()[tag]
    run = receipt["runs"][0]
    assert len(data) == run["output_bytes"] and _digest(data) == run["output_sha256"]
    header, timestamp, *body = data.splitlines()
    assert VERSIONS[tag][2] in header and timestamp.startswith(b"$# Created on ")
    assert _digest(b"\n".join(body)) == receipt["output_body_lf_sha256"]
    restored = tmp_path / run["bindings"]["dst"]
    restored.write_bytes(data)
    original = ROOT / "examples/native/part_sets/panels.k"
    assert _mesh(restored) == _mesh(original)
    attributes = _attributes(original.read_bytes())
    assert _attributes(restored.read_bytes()) == attributes
    assert all(receipt["geometry"][k] == value for k, value in attributes.items())
    assert restored.read_bytes() == data
