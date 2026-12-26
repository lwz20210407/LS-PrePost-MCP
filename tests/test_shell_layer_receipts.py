"""Public shell-layer selection, six-component residuals and native PNG receipts."""

import hashlib
import json
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROOF = ROOT / "docs/decisions/evidence/q02-shell-layer/verified-auto.json"
VERSIONS = {f"4.{v}.0.1" for v in range(10, 14)}


def lf_sha(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_replay_uses_fresh_jobs_and_preserves_numeric_exports():
    first = json.loads(PROOF.with_name("verified.json").read_bytes())
    latest = json.loads(PROOF.read_bytes())
    before = {r[k] for r in first["renders"] for k in ("native_tensor_job", "native_plot_job", "render_job")}
    after = {r[k] for r in latest["renders"] for k in ("native_tensor_job", "native_plot_job", "render_job")}
    assert len(before) == len(after) == 24 and before.isdisjoint(after)
    for a, b in zip(first["renders"], latest["renders"], strict=True):
        for field in ("version", "state", "part_id", "layer", "stored_point", "csv_sha256",
                      "family_sha256", "native_plot_sha256", "software_sha256", "extrema"):
            assert a[field] == b[field]
        assert a["tensor"]["native_sha256"] == b["tensor"]["native_sha256"]
    for a, b in zip(first["ambiguous"], latest["ambiguous"], strict=True):
        assert a["version"] == b["version"] and a["sha256"] == b["sha256"] and a["job"] != b["job"]


def test_public_receipts_remain_bound_to_the_executed_files():
    proof = json.loads(PROOF.read_bytes())
    assert proof["execution_tree"] == "7c63e0864e03a0c62aee8756871e0007e66a82f2"
    assert proof["layer_selection_source"] == "b017fa74d917a125c60bd52605eeee14b0807165"
    assert lf_sha(PROOF) == "f27f470745844e6a8dfa9e866056950a2b643a92b3de3a9a0a56a02f5a51e15b"
    archive = PROOF.with_name("verified.json")
    assert lf_sha(archive) == "2dc8a46c6a5aef5e8a00591674b95a38f63988049fcee6f0dcf5c6ebfdf97c98"
    original = json.loads(archive.read_bytes())
    assert original["engine_source"] == proof["layer_selection_source"]
    assert proof["layer_selection"] == original["layer_selection"]
    assert proof["host_refusals"] == original["host_refusals"]
    assert proof["module_sha256_lf"].keys() == {
        "examples/workflows/shell_layer_fringe.py", "examples/workflows/tensor_sampling.py",
        "src/ls_prepost_mcp/fringe_render.py", "src/ls_prepost_mcp/domain/results/invariants.py",
    }
    for name, sha in proof["module_sha256_lf"].items():
        assert hashlib.sha256((ROOT / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() == sha


def test_bolt_selector_by_tensor_each_build():
    observations = json.loads(PROOF.read_bytes())["layer_selection"]
    mappings = {"inner": 2, "mid": 1, "outer": 3}
    assert len(observations) == len({row["job"] for row in observations}) == 12
    assert {(row["version"], row["selector"]) for row in observations} == set(product(VERSIONS, mappings))
    assert sum(row["count"] * 6 for row in observations) == 40032
    for row in observations:
        assert row["count"] == 556 and row["max_abs"] == 0
        point = row["point"]
        assert point == mappings[row["selector"]]
        assert [i for i, n in enumerate(row["mismatched_components"], 1) if n == 0] == [point]


def test_native_plots_follow_unique_selection_and_match_legend():
    observations = json.loads(PROOF.read_bytes())["renders"]
    expected = {"uqpy-auto": (40, None, "mid", 1, 75, 5, 65),
                "bolt-auto": (102, 20, "outer", 3, 556, 200510, 200018)}
    assert len(observations) == 8
    assert {(r["case"], r["version"]) for r in observations} == set(product(expected, VERSIONS))
    assert sum(r["active"] for r in observations) == 2524
    assert len({r[k] for r in observations for k in ("native_tensor_job", "native_plot_job", "render_job")}) == 24
    for case in expected:
        group = [r for r in observations if r["case"] == case]
        assert len({r["family_sha256"] for r in group}) == 1
        assert len({r["software_sha256"] for r in group}) == 4
        assert len({r["csv_sha256"] for r in group}) == 1
    for r in observations:
        legend = r["legend"]
        assert (r["state"], r["part_id"], r["layer"], r["stored_point"], r["active"],
                legend["min_id"], legend["max_id"]) == expected[r["case"]]
        assert r["status"] == "matched" and r["deleted"] == 0
        assert r["stored_point"] == r["tensor"]["point"] and r["native_tensor_job"] == r["tensor"]["job"]
        assert r["layer"] == r["tensor"]["selector"] and r["version"] == r["tensor"]["version"]
        assert r["active"] == r["tensor"]["count"] == r["extrema"]["count"]
        assert r["max_abs_tensor_scalar"] == r["max_abs_native_tensor_scalar"] == 0
        assert r["max_abs_native_fringe_scalar"] == r["max_abs_native_fringe_tensor"] < 2.36e-8
        assert len(legend["ticks"]) == 11 and legend["quantity"] == "von_mises"
        assert all(legend[k+"_id"] == r["extrema"][k]["id"] for k in ("min", "max"))


def test_ties_and_preflight_failures_not_counted_as_plots():
    data = json.loads(PROOF.read_bytes())
    ambiguous = data["ambiguous"]
    assert len(ambiguous) == len({r["job"] for r in ambiguous}) == 4
    assert {r["version"] for r in ambiguous} == VERSIONS
    assert all(r["requested"] == ["mid"] and r["part"] == 3000 and r["state"] == 1
               and r["status"] == "rejected" and r["matches"] == [1, 2, 3, 4, 5] for r in ambiguous)
    preflight = data["host_refusals"]
    assert len(preflight) == 3 and all(r["executed_native"] is False for r in preflight)
    assert {r["case"]: r["error"] for r in preflight} == {
        "qd": "ValueError: Request 1..1000 unique live user IDs in this selection",
        "water": "ValueError: Expected an existing 1-based state",
        "bird": "ValueError: Unrecognized deletion or material codes",
    }
