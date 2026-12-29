"""G03. Bind real paired shell selections to their checked Q03 and Q05 observations."""

import hashlib
import json
import re
from pathlib import Path

from tests.g03_part_scope_checks import (
    check_feature_pairs,
    check_paired,
    check_pairs,
    check_part_pairs,
    check_segment_pairs,
    check_state_replay,
)
from tests.part_endpoint_evidence import check_endpoint_source

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
OBS = EV / "g03-feature-angle-states/observations.json"
PAIRS = EV / "g03-result-surface/observations.json"
BEFORE = json.loads(OBS.read_bytes())
REPLAY = EV / "g03-endpoint-replay"
DATA = json.loads((REPLAY / "states.json").read_bytes())
CASES = {r["tag"]: r for r in DATA["cases"]}


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def checked_ids(group):
    assert re.fullmatch("[0-9a-f]{64}", group["sha256"])
    ids = group["ids"]
    if ids is None:
        assert group["count"] > 80
    else:
        assert ids == sorted(set(ids)) and len(ids) == group["count"] <= 80
        raw = json.dumps(ids, separators=(",", ":")).encode()
        assert hashlib.sha256(raw).hexdigest() == group["sha256"]
    return group["count"]


def test_same_three_result_families_and_measured_code():
    assert digest(OBS) == "be467ea08109f131e4a52b02720053ee663813134a5a37e7ddb4a3e7b6cab8c3"
    assert DATA["task"] == "G03" and DATA["schema"] == 1 and DATA["native_executed"] is False
    assert BEFORE["tree"] == "4c1a1245f9ef72db2c4d14eac61aeb4d3976cf49"
    assert digest(REPLAY / "states.json") == "412689aeb58053a264e4281b3c23a0816832165079d7a8df22edfb2d6c53e914"
    assert DATA["tree"] == "58a21f29a4443780a7f45c0491c5b4fffa0f8284"
    assert DATA["paired_manifest_sha256_lf"] == digest(PAIRS)
    prior = json.loads(PAIRS.read_bytes())
    current = json.loads((REPLAY / "surface.json").read_bytes())
    assert DATA["tree"] == current["tree"] and DATA["measured_source"] == current["measured_source"]
    assert DATA["sources"] == current["sources"] == prior["sources"] and len(DATA["sources"]) == 3
    modules, old = DATA["modules_sha256_lf"], BEFORE["modules_sha256_lf"]
    assert modules.keys() == old.keys()
    assert {k for k in modules if modules[k] != old[k]} == {"src/ls_prepost_mcp/entity_query.py"}
    states, new_state_jobs = check_pairs("states")
    surfaces, new_surface_jobs = check_pairs("surface")
    assert states["sources"] == surfaces["sources"] == DATA["sources"]
    replay, new_jobs = check_state_replay(states)
    for path, sha in DATA["modules_sha256_lf"].items():
        check_endpoint_source(path, replay["modules_sha256_lf"][path])
        if path in prior["modules_sha256_lf"]:
            assert prior["modules_sha256_lf"][path] == old[path]
            assert current["modules_sha256_lf"][path] == sha
    for key in set(BEFORE) - {"modules_sha256_lf", "tree", "measured_source", "cases"}:
        assert DATA[key] == BEFORE[key]
    for previous, row in zip(BEFORE["cases"], DATA["cases"], strict=True):
        assert row == dict(previous, runs=row["runs"])
    jobs = [uid for doc in (prior, current, BEFORE, DATA) for case in doc["cases"]
            for profile in case["runs"].values() for uid in profile.values()]
    assert len(set(jobs)) == len(jobs) == 2 * (62 + 56)
    _, previous_state_jobs = check_part_pairs("states")
    _, previous_surface_jobs = check_part_pairs("surface")
    assert previous_state_jobs.isdisjoint(previous_surface_jobs)
    assert (previous_state_jobs | previous_surface_jobs).isdisjoint(jobs)
    jobs.extend(previous_state_jobs | previous_surface_jobs)
    assert len(set(jobs)) == len(jobs) == 3 * (62 + 56)
    _, feature_states = check_feature_pairs("states")
    _, feature_surface = check_feature_pairs("surface")
    assert feature_states.isdisjoint(feature_surface)
    jobs.extend(feature_states | feature_surface)
    assert len(set(jobs)) == len(jobs) == 4 * (62 + 56)
    _, segment_states = check_segment_pairs("states")
    _, segment_surface = check_segment_pairs("surface")
    assert segment_states.isdisjoint(segment_surface)
    jobs.extend(segment_states | segment_surface)
    assert len(set(jobs)) == len(jobs) == 5 * (62 + 56)
    _, paired_states = check_paired("states")
    _, paired_surface = check_paired("surface")
    assert paired_states.isdisjoint(paired_surface)
    jobs.extend(paired_states | paired_surface)
    assert len(set(jobs)) == len(jobs) == 6 * (62 + 56)
    assert new_surface_jobs.isdisjoint(new_state_jobs)
    assert (new_state_jobs | new_surface_jobs).isdisjoint(jobs)
    assert len(set(jobs) | new_state_jobs | new_surface_jobs) == 7 * (62 + 56)
    assert len(set(jobs) | new_state_jobs | new_surface_jobs | new_jobs) == 7 * (62 + 56) + 56


def test_dual_profile_histories_and_part_fields_remain_bound_to_deformed_ids():
    # Part, seed, angle, state, reference shells, deformed shells/nodes, Part size, stress, slot, axis.
    expected = {
        "bolt": (20, 200000, 2, 102, 556, 24, 45, 556, "sxx", 2, "z"),
        "tight": (20, 200000, 2, 102, 0, 1, 4, 556, "sxx", 2, "z"),
        "empty": (20, 200000, 2, 102, 1, 0, 0, 556, "sxx", 2, "z"),
        "tri": (120, 1200000, .5, 102, 46, 42, 56, 46, "syy", 1, "x"),
        "air": (1, 2, 8, 1, 9, 9, 19, 2565, "sxy", 3, "y"),
        "hat": (1, 1000001, .05, 3, 700, 1, 4, 3800, "szz", 10, "z"),
    }
    assert set(CASES) == set(expected) and len(DATA["cases"]) == 6
    jobs = set()
    scope_rows = selected_rows = curves = samples = 0
    for tag, item in CASES.items():
        ref = item["frames"]["reference"]
        deformed = item["frames"]["deformed"]
        part, = item["part_ids"]
        field = item["field"]
        history = item["history"]
        for frame in (ref, deformed):
            count = checked_ids(frame["grown"])
            assert checked_ids(frame["shells"]) <= count <= item["scope_count"]
            assert frame["triangles"] <= frame["shells"]["count"]
            checked_ids(frame["nodes"])
        shell_count = deformed["shells"]["count"]
        node_count = deformed["nodes"]["count"]
        assert (
            part, item["seed_id"], item["feature_angle_degrees"], item["state"],
            ref["shells"]["count"], shell_count, node_count, item["scope_count"],
            field["quantity"], field["stored_point"], history["quantity"].removeprefix("displacement_"),
        ) == expected[tag]
        assert 1 <= item["state"] <= item["state_count"]
        assert field["stored_point"] <= field["slots"]
        assert field["scope_rows"] == (item["scope_count"] if shell_count else 0)
        assert field["selected_rows"] == shell_count and history["curves"] == node_count
        assert history["samples"] == node_count * item["state_count"]
        for token in (field["scope_sha256"], field["csv_sha256"], history["csv_sha256"]):
            if shell_count:
                assert re.fullmatch("[0-9a-f]{64}", token)
            else:
                assert token is None
        if shell_count:
            first = field["first"]
            assert first["shell_id"] == deformed["shells"]["ids"][0] and first["part_id"] == part
            assert first["alive"] is True
        else:
            assert field["first"] is None
        assert set(item["warnings"]) == {"keyword", "reference", "deformed"}
        assert all(item["warnings"].values()) and set(item["runs"]) == {"full", "compact"}
        for run in item["runs"].values():
            assert set(run) == set(item["warnings"]) | ({"field", "history"} if shell_count else set())
            for uid in run.values():
                assert re.fullmatch("[0-9a-f]{32}", uid) and uid not in jobs
                jobs.add(uid)
            scope_rows += field["scope_rows"]
            selected_rows += shell_count
            curves += node_count
            samples += history["samples"]
    assert len(jobs) == DATA["job_count"] == 56
    assert scope_rows == DATA["scope_rows"] == 15046 and selected_rows == DATA["selected_rows"] == 154
    assert curves == DATA["curves"] == 256 and samples == DATA["samples"] == 21482


def test_clipping_occurs_after_growth_and_part_boundary_is_not_a_crease():
    a, b, c = (CASES[tag] for tag in ("bolt", "tight", "empty"))
    assert b["centroid_box"] == [8.5, -3.1, -5.1, 8.8, -2.8, -4.7]
    assert c["centroid_box"] == [4.5, -.1, -5.2, 4.8, .1, -5.]
    assert b["frames"]["deformed"]["shells"]["ids"] == c["frames"]["reference"]["shells"]["ids"] == [200000]
    assert a["field"]["scope_sha256"] == b["field"]["scope_sha256"]
    assert a["field"]["first"] == b["field"]["first"] == dict(
        shell_id=200000, part_id=20, value=0.30373892188072205, alive=True)
    for name in ("reference", "deformed"):
        original, entered, left = (x["frames"][name] for x in (a, b, c))
        assert original["grown"] == entered["grown"] == left["grown"] == original["shells"]
        assert original["edges"] == entered["edges"] == left["edges"]
        assert CASES["tri"]["frames"][name]["triangles"] == 4
        bag = CASES["air"]["frames"][name]
        assert bag["edges"]["part_cut"] == bag["unrestricted_grown"] == 10
        assert bag["grown"]["count"] == 9
