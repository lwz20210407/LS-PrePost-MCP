"""Link G04 result queries to existing public input manifests and matched Q03 jobs."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "docs/decisions/evidence"
FILE = EV / "g04-result-selectors/observations.json"
DATA = json.loads(FILE.read_bytes())
CASES = {row["case"]: row for row in DATA["cases"]}


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_joined_result_probe_uses_the_same_six_public_families():
    assert digest(FILE) == "03a612f03c45b4776c812bf90769aec88cb4cfcc8e3034b99343928f789f6670"
    assert DATA["tree"] == "c42dc609ff49973e1acf546cefd7aec4f41303e0"
    assert DATA["native_executed"] is False and DATA["reader"] == "lasso-python 2.0.4"
    for name in ("entity_query.py", "result_entities.py"):
        assert digest(ROOT / "src/ls_prepost_mcp" / name) == DATA["modules_sha256_lf"][name]
    sources = DATA["sources"]
    assert len(sources) == 6 and {row["key"] for row in CASES.values()} == set(sources)
    inputs = json.loads((EV / "q02-fringe-display/titles.json").read_bytes())["sources"]
    for key in ("bolt", "projectile", "uqpy", "solid-int"):
        assert sources[key] == dict(family_sha256=inputs[key]["family_sha256"], volumes=inputs[key]["files"])
    beams = json.loads((EV / "q05-beam-axial/evidence.json").read_bytes())["shared_backend_readback"]["cases"]
    for key, case in zip(("beam", "beamip"), beams, strict=True):
        hashes = sorted(case["family_sha256"].items())
        lines = "".join(f"{name}\t{sha}\n" for name, sha in hashes)
        assert sources[key] == dict(
            family_sha256=hashlib.sha256(lines.encode()).hexdigest(), volumes=len(hashes)
        )


def test_actual_query_examples_and_q03_counts():
    blocks = FILE.with_name("report.md").read_text(encoding="utf8").split("~~~json")[1:]
    full, compact = (json.loads(b.split("~~~")[0]) for b in blocks)
    assert compact["operation"] == "query_entities" and compact["execution"] == "direct"
    for case, params in (("ansys-axial", full), ("uqpy-1", compact["arguments"])):
        assert params.pop("path") == CASES[case]["key"] + "/d3plot"
        assert params == CASES[case]["parameters"]
    assert len(CASES) == len(DATA["cases"]) == 19
    records = list(CASES.values())
    compared = [r["q03"] for r in records if "q03" in r]
    assert all(set(r["jobs"]) == {"full", "compact"} for r in records + compared)
    assert len({uid for r in records + compared for uid in r["jobs"].values()}) == 52
    partial = [r for r in records if r["status"] == "partial"]
    assert len(partial) == 14 and sum(r["count"] for r in partial) == 2119
    assert sum(r["scalar_count"] for r in partial) == 2102
    assert all(r["max_abs_error"] == 0 for r in partial if r["scalar_count"])
    assert len(compared) == 7 and sum(r["count"] for r in compared) == 1427
    for r in partial:
        if r["parameters"]["selector"]["entity_type"] in ("shell", "solid"):
            assert r["q03"]["count"] == r["count"] and r["q03"]["max_abs_error"] == 0


def test_unavailable_part_links_remain_unknown_and_unsafe_queries_refused():
    for name in ("ansys-axial", "lasso-axial", "uqpy-1", "uqpy-2", "uqpy-3", "projectile-deleted"):
        row = CASES[name]
        assert row["part_id_scope"] == "unconfirmed_title_ids" and row["unknown_part_count"] == row["count"]
    assert CASES["projectile-deleted"]["deleted"] == 614
    assert CASES["bolt-reference"]["count"] == 17 and CASES["bolt-deformed"]["count"] == 51
    assert CASES["bolt-sphere"]["count"] == 2 and CASES["bolt-parts"]["count"] == 7
    shell = [CASES[f"uqpy-{i}"] for i in range(1, 4)]
    assert len({r["ids_i64le_sha256"] for r in shell}) == 1
    assert len({r["values_f64le_sha256"] for r in shell}) == 3
    for name in ("no-ordinal-beam", "no-ordinal-shell", "no-average", "outside-stored", "no-truncation"):
        row = CASES[name]
        assert row["status"] == "failed" and row["error"] and "count" not in row
