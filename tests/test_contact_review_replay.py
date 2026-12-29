"""Keep the review counterexamples and versioned offline replays independently verifiable."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "docs/decisions/evidence/p06-contact-review"
HEAD = "426616d8770b2c9db0ccd2f9e13104891230b436"
MODES = {"full", "compact"}


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def _proof():
    raw = (HERE / "observations.json").read_bytes().replace(b"\r\n", b"\n")
    assert _digest(raw) == "21040ae2ff9beb6635eeb5a8751ce6f9e5e6eeee37bd4729cd17a0dec0111af8"
    return json.loads(raw)


def test_reviewed_files_match_measured_checkout():
    proof = _proof()
    assert proof["schema"] == 1 and proof["task"] == "P06"
    assert not proof["native_launched"] and not proof["solver_launched"] and not proof["acceptance_changed"]
    source = proof["source"]
    assert source == {
        "head": HEAD,
        "tree": "84fa9528b71db30271b98daa337c49fe61ac10dc",
        "snapshot": "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7",
        "files": 1295,
    }
    git = subprocess.check_output
    assert (
        git(["git", "rev-parse", HEAD + "^{tree}"], cwd=ROOT, timeout=20).decode().strip() == source["tree"]
    )
    passed = proof["tests"]["passed"]
    assert len(passed) == 23 and len(proof["components"]) == 15
    assert all(row["count"] > 0 for row in passed.values())
    assert sum(row["count"] for row in passed.values()) == proof["tests"]["total"] == 447
    expected = {**proof["components"], **{name: row["lf_sha256"] for name, row in passed.items()}}
    requests = "".join(f"{HEAD}:{path}\n" for path in expected).encode()
    blobs = git(["git", "cat-file", "--batch"], cwd=ROOT, input=requests, timeout=45)
    for path, sha in expected.items():
        header, blobs = blobs.split(b"\n", 1)
        _, kind, size = header.split()
        end = int(size)
        assert kind == b"blob" and blobs[end : end + 1] == b"\n"
        assert _digest(blobs[:end].replace(b"\r\n", b"\n")) == sha, path
        blobs = blobs[end + 1 :]
    assert not blobs
    issues = re.findall(r"^\| (P[012]-\d+) \|", (HERE / "report.md").read_text(encoding="utf8"), re.M)
    assert issues == [f"P{tier}-{i}" for tier, n in enumerate((8, 7, 5)) for i in range(1, n + 1)]


def test_host_rejects_bad_surfaces_and_distinguishes_remaining_penetration():
    data = _proof()["adversarial"]
    assert data["source"] == HEAD
    for name in ("original6", "missing", "negative"):
        case = data["geometry"][name]
        assert case["complete"] is False and case["reason"] and case["count"] == []
    assert [
        data["geometry"][name]["count"]
        for name in ("correct6", "slave6", "partADD", "outside", "edge", "inside")
    ] == [
        [4],
        [4],
        [4],
        [0],
        [1],
        [1],
    ]
    moves = data["correction"]
    reverse = moves["reverse"]
    assert reverse["status"] == "succeeded" and reverse["check_status"] == "failed" and reverse["remaining"]
    assert reverse["counts"] == [[0, 2], [0, 4]]
    for case in ("supported", "separated"):
        row = moves[case]
        assert row["counts"] == [[9, 1], [0, 0]] and row["check_status"] == "passed" and not row["remaining"]
    for case in ("offset", "unknown", "inverted", "micro"):
        assert moves[case]["status"] == "failed" and moves[case]["error"]
    assert not moves["inverted"]["ok"] and moves["inverted"]["errors"]
    assert not moves["unknown"]["complete"] and moves["unknown"]["unchecked"]
    assert {n for n, r in data["create"].items() if r["status"] == "succeeded"} == {"zero", "single"}
    for case in ("erosion", "erosop", "iadj", "optional", "params", "null", "tab"):
        assert data["create"][case]["status"] == "failed" and data["create"][case]["error"]


def test_stdio_retains_the_original_errors_and_has_no_silent_writes():
    data = _proof()["stdio"]
    assert data["original_unpinned"]["full"]["legacy"]["status"] == "succeeded"
    assert data["original_unpinned"]["compact"]["legacy"]["status"] == "mcp-error"
    for mode in MODES:
        rows = data["current"][mode]
        prev = data["original_unpinned"][mode]
        assert rows.keys() == prev.keys()
        assert len(rows) == (6 if mode == "full" else 8)
        for name, row in rows.items():
            raw = json.dumps(row["request"], sort_keys=True, separators=(",", ":")).encode()
            assert _digest(raw) == row["request_sha256"] == prev[name]["request_sha256"]
            assert row["input_sha256"] == prev[name]["input_sha256"]
        for name in {"extra", "dry", "legacy"} if mode == "compact" else {"legacy"}:
            assert rows[name]["status"] == "mcp-error" and rows[name]["jobs"] == 0
        assert rows["threshold"]["status"] == "failed" and not rows["threshold"]["jobs"]
        for name in ("plane", "move"):
            assert prev[name]["status"] == "succeeded" and prev[name]["decks"] == 1
            assert rows[name]["status"] == "failed" and rows[name]["decks"] == 0 and rows[name]["jobs"] == 1
        assert not prev["single"]["sides"] and rows["single"]["sides"] == {"ssid": 2, "sstyp": 3}
        assert [r["name"] for r in prev["normal"]["models"]] == ["before.k", "before.k"]
        assert rows["normal"]["models"] == [
            {"name": role + ".k", "role": role} for role in ("before", "after")
        ]
        assert rows["normal"]["sha256"] == prev["normal"]["sha256"]
        assert len(set(rows["normal"]["sha256"])) == 2


def test_reference_checks_keep_unknown_separate_from_errors():
    proof = _proof()
    data = proof["stdio"]["references"]
    previous = data["prior_only"]
    current = data["current"]
    assert len(previous) == 12 and len(current) == 14 and len(set(data["valid"].values())) == 33
    assert set(current) - previous.keys() == {"node_member", "child_missing"}
    method = "validate_model_references"
    assert all(row[method][0] for row in previous.values())
    for name, row in current.items():
        valid, _, errors, covered = row[method]
        ok, complete, issues, _ = row["check_model"]
        if name == "unsupported":
            assert ok and not complete and not valid and not covered and not errors and not issues
        elif name in ("mixed", "all"):
            assert ok and complete and valid and covered and not errors and not issues
        else:
            assert not valid and not ok and covered and complete
            if name in ("invalid", "invalidtype"):
                assert errors == issues == ["invalid_contact_surface"]
            else:
                assert errors == ["missing_reference"] and issues == ["dangling_references"]
    links = proof["recipe_links"]
    assert (links["setup_valid"], links["setup_rejected"]) == (33, 16)
    assert links["search"] == {
        mode: {"calls": 57, "declined": 24, "created": 7, "created_by_declined": 0} for mode in MODES
    }


def test_formats_preserve_the_raw_rounding_and_version_conflict():
    archived = _proof()["archived_formats"]
    assert archived["source"]["head"] == "2b639fafde8049342b796d389fd52a68b3f0bb22"
    assert set(archived["profiles"]) == {"410", "413", "414"}
    ids = set()
    for tag, profile in archived["profiles"].items():
        assert profile["runtime_verified"] is False
        assert profile["version"] == f"4.{tag[1:]}.0.1"
        assert profile["resource_conflict"] == (tag == "410")
        assert profile["fixed_version"] == ("4.9.0.1" if tag == "410" else profile["version"])
        cases = profile["cases"]
        assert cases["cidzero"]["status"] == "failed" and not cases["cidzero"]["bindings"]
        for name, (count, depth) in {
            "unit": (5, 0.99999),
            "large": (13, 10.1234),
            "tiny": (5, 0.00004),
            "rounded": (5, 9.95e-6),
            "dense": (265, 0.12499),
            "gap": (0, 0.0),
        }.items():
            row = cases[name]
            assert row["native_count"] == count and row["depth"] == depth
            assert row["inline"] == min(count, 100) and row["truncated"] == (count > 100)
            assert sum(row["sides"].values()) == count
            assert row.get("dump_rows", 0) == count and len(row["bindings"]) == 1 + bool(count)
            for prepared, executed, manifest in row["bindings"]:
                assert prepared != executed and not ids.intersection({prepared, executed})
                ids.update([prepared, executed])
                assert re.fullmatch("[0-9a-f]{64}", manifest)
        assert cases["dense"]["sides"] == {"A": 144, "B": 121}
        assert cases["rounded"]["nominal_overlap"] == 5e-8
    assert len(ids) == 66


def test_replayed_reports_change_only_the_executed_operation_label():
    proof = _proof()
    data = proof["correction"]
    assert data["head"] == HEAD and data["previous"] == "648be4db083f78f8b7304190093100e4593787ae"
    assert not data["native_executed"] and not data["solver"]
    assert data["initial_assertion"] == {
        "verdict": "failed",
        "condition": "printed depth equals analytic overlap",
        "source_build": "4.13.0.1",
        "expected": 0.125,
        "observed": 0.12499,
    }
    expected = {("small", str(tag), mode) for tag in range(410, 415) for mode in MODES}
    expected.update({("dense", "410", "full"), ("dense", "413", "full"), ("dense", "414", "compact")})
    assert len(data["replayed"]) == 26
    assert {(r["case"], r["build"], r["profile"], r["stage"]) for r in data["replayed"]} == {
        (*identity, stage) for identity in expected for stage in ("before", "after")
    }
    ids = set()
    for mode in MODES:
        host = data["host"][mode]
        assert host["small"]["models"] == proof["stdio"]["current"][mode]["normal"]["sha256"]
        for case, nodes, count in (("small", 27, [9, 1]), ("dense", 288, [144, 121])):
            model = host[case]
            assert model["moved"] == nodes and model["error"] <= 1e-10
            assert model["models"] == data["host"]["full"][case]["models"] and len(set(model["models"])) == 2
            for stage in ("before", "after"):
                directions = [model[stage][key] for key in ("a_to_b", "b_to_a")]
                assert [r["count"] for r in directions] == (count if stage == "before" else [0, 0])
                assert all(r["searched"] + r["outside"] == r["total"] for r in directions)
    for row in data["replayed"]:
        before = row["stage"] == "before"
        small = row["case"] == "small"
        assert row["model"] == data["host"][row["profile"]][row["case"]]["models"][0 if before else 1]
        assert row["count"] == ((10 if small else 265) if before else 0)
        assert row["native_depth"] == ((0.399997 if small else 0.12499) if before else 0.0)
        assert row["same_after_removing_label"]
        assert row["old_pending"].count("native_contact_check") == 1
        assert row["new_pending"] == [key for key in row["old_pending"] if key != "native_contact_check"]
        assert {"native_keyword_check", "solver_validation"} <= set(row["new_pending"])
        assert len(row["jobs"]) == 1 + int(before) and not ids.intersection(row["jobs"])
        ids.update(row["jobs"])
    assert len(ids) == 39


def test_recreate_exemption_add_and_open_segment_models(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    from ls_prepost_mcp.config import Settings
    from ls_prepost_mcp.service import Service
    from tests.test_contact_failure_modes import SURFACE, patch, save
    from tests.test_keyword_engine_contact import _box

    def boxes_abc(ids):
        # 1 overlaps 2 by .4 in the x direction. Model 3 is 100 units away.
        boxes = [
            _box(1, 1, ids[0], (0.6, 0.25, 0.25), (1.6, 0.75, 0.75)),
            _box(101, 2, ids[1], (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)),
            _box(201, 3, ids[2], (100.0, 0.0, 0.0), (101.0, 1.0, 1.0)),
        ]
        parts = "".join(f"*PART\nSolid {p}\n{p:10}         1         1\n" for p in ids)
        return (
            parts
            + "*SECTION_SOLID\n         1         1\n*MAT_ELASTIC\n         1    7.8e-9    210000       0.3\n*NODE\n"
            + "".join(x for x, _ in boxes)
            + "*ELEMENT_SOLID\n"
            + "".join(y for _, y in boxes)
        )

    abd = boxes_abc((1, 2, 3))
    nested = boxes_abc((10, 20, 1))
    geo = {
        "original6": abd + "*SET_PART_LIST\n        10\n         3\n" + SURFACE + "\n1,10,3,6\n",
        "correct6": abd + "*SET_PART_LIST\n        10\n         3         1\n" + SURFACE + "\n1,10,3,6\n",
        "slave6": abd + "*SET_PART_LIST\n        10\n         3         2\n" + SURFACE + "\n10,2,6,3\n",
        "partADD": nested
        + "*SET_PART_LIST\n         1\n        10\n*SET_PART_ADD\n         2\n         1\n"
        + SURFACE
        + "\n2,20,2,3\n",
        "outside": patch(1.5, 0.5),
        "edge": patch(1.0, 0.5),
        "inside": patch(0.5, 0.5),
        "missing": patch(nodes=(1, 2, 3, 999)),
        "negative": patch(nodes=(1, 2, 3, -1)),
    }
    measured = _proof()["adversarial"]["geometry"]
    assert measured.keys() == geo.keys()
    for name, lines in geo.items():
        folder = tmp_path / name
        folder.mkdir()
        path = save(folder, lines)
        original = path.read_bytes()
        row = measured[name]
        # The Windows fixture writer used CRLF. Preserve those bytes on other test hosts.
        assert _digest(original.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")) == row["model_sha256"]
        result = Service(Settings(folder)).check_model(str(path), contact_geometry={})
        assert result["status"] == row["status"] and path.read_bytes() == original
        values = result["data"]["contact_geometry"]
        assert values["coverage"]["complete"] == row["complete"]
        assert [v["penetrating"] for v in values["evaluated"]] == row["count"]
        assert [v["reason"] for v in values["not_checked"]] == row["reason"]
        assert sorted({round(v["depth"], 9) for v in values["candidates"]}) == row["depth"]
