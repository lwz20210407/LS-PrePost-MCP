"""Check the independent review against its measured jobs, including negative controls."""
import hashlib
import json
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/v05-review-round7"


def read(name):
    return json.loads((EVIDENCE / name).read_bytes())


def test_independent_reviews_and_receipts_stay_bound_to_the_reviewed_tree():
    manifest = read("files.json")
    assert {"P11.md", "Q03-Q09.md", "Q12.md", "q03.json", "q03masks.json", "p11.json", "q09.json",
            "q12.json", "q12live.json"} <= manifest.keys()
    for name, digests in manifest.items():
        assert Path(name).name == name
        raw = (EVIDENCE / name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(raw).hexdigest() == digests["git_lf_sha256"], name
    for name, tasks in [("Q03-Q09.md", ("Q03", "Q09")), ("P11.md", ("P11",)), ("Q12.md", ("Q12",))]:
        review = (EVIDENCE / name).read_text(encoding="utf8")
        assert "9e1e244abb59247175f762d1e10e35ea686d72eb" in review
        for task in tasks:
            for number in (1, 2, 3):
                row, = [line for line in review.splitlines() if line.startswith(f"| {task}.{number} ")]
                assert "| 满足 |" in row
        for key in manifest:
            if key.endswith(".json") and key in review:
                assert manifest[key]["original_sha256"] in review


def test_reviewed_tensor_samples_exclude_unmatched_layers_and_conserve_entity_ids():
    data = read("q03.json")
    batches = [r for r in data if "procs" in r]
    assert len(batches) == 18 and len(data) == 25
    assert len({p["job"] for r in batches for p in r["procs"]}) == 108
    assert sum(r["rows"] for r in batches) * 6 == 551700
    assert {r["family"] for r in batches} == {"solid", "shell"}
    assert all(0 <= r["max_fraction"] < 0.005523 for r in batches)
    assert all(r["reason"] and "rows" not in r for r in data if "procs" not in r)
    assert {(r["group"], r["rows"], r["excluded"]) for r in read("q03masks.json")} == {
        ("aliveS", 453090, 4), ("deadS", 4, 453090)
    }


def test_reviewed_movies_match_the_same_independent_endpoints_per_version():
    data = read("q09.json")
    assert len({r["job"] for r in data}) == len(data) == 10
    assert {(r["version"], r["format"]) for r in data} == {
        (version, fmt) for version in range(410, 415) for fmt in ("gif", "mp4")
    }
    controls = defaultdict(list)
    for record in data:
        gif = record["format"] == "gif"
        frames = record["frames"]
        assert [f["state"] for f in frames] == ([37, 38, 39] if gif else [37, 39])
        assert [Fraction(f["pts"]) for f in frames] == [Fraction(i, 25 if gif else 20) for i in range(len(frames))]
        assert all(f["distance"] <= int(gif) and 0 <= f["mae"] <= (0.631 if gif else 0) for f in frames)
        for f in (frames[0], frames[-1]):
            controls[record["version"], f["state"]].append((f["time"], f["static_native"]))
    assert len(controls) == 10 and all(len(pair) == 2 and pair[0] == pair[1] for pair in controls.values())
    ids = {pair[0][1]["job"] for pair in controls.values()}
    assert len(ids) == 10 and ids.isdisjoint(r["job"] for r in data)


def test_reviewed_energy_uses_explicit_limits_and_a_separate_native_reference():
    data = read("q12.json")
    assert len(data) == len({r["proc"]["job"] for r in data}) == 35
    assert sum(r["points"] for r in data) == 644385 and sum(r["part_rows"] for r in data) == 82880
    live = read("q12live.json")
    assert len(live) == 6 and len({r["job"] for r in live}) == 6
    for profile in ("full", "compact"):
        cases = {r["limit"]: r["passed"] for r in live if r["profile"] == profile}
        assert cases == {None: None, 0.125: True, 0.124: False}
    assert all(r["residuals"] == [0, 2, -1] for r in live)
    assert len({(r["global_table"], r["parts_table"]) for r in live}) == 1


def test_reviewed_saves_distinguish_preflight_rejections_from_reopen_mismatches():
    data = read("p11.json")
    assert len(data) == len({r["job"] for r in data}) == 80
    assert len({p["job"] for r in data for p in r["native"]}) == 140
    assert Counter(r["key"] for r in data) == dict.fromkeys(
        ["valid", "edited", "count", "part", "elements", "nodes", "part_ids", "empty"], 10
    )
    for record in data:
        if record["key"] in {"valid", "edited"}:
            assert not record["differences"]
            assert {item["phase"] for item in record["native"]} == {"before_save", "after_reopen"}
            for native in record["native"]:
                assert native["counts"]["nodes"] == 1946 and native["counts"]["elements"] == 1341
                assert native["parts"] == [10, 20, 100]
        else:
            phase = "before_save" if record["key"] in {"count", "part"} else "after_reopen"
            assert {d["phase"] for d in record["differences"]} == {phase}
            assert all(d["actual"] != d["expected"] for d in record["differences"])


def test_reviewed_inventory_and_history_do_not_count_refusals_as_curves():
    cases = read("q01.json")
    assert len(cases) == len({row["job"] for row in cases}) == 50
    assert [sum(row["states"] for row in group) for group in (cases[:25], cases[25:])] == [750, 20635]
    assert Counter(row["status"] for row in cases) == {"succeeded": 35, "partial": 15}
    assert len({row["native"]["job"] for row in cases}) == 50
    histories = read("q05.json")
    assert len(histories) == len({row["job"] for row in histories}) == 58
    assert Counter(row["case"] for row in histories) == {"d3plot": 25, "binout": 28, "wrong_layer": 5}
    assert all("native" not in r and "samples" not in r for r in histories if r["case"] == "wrong_layer")
    for name, count, kinds in (("binout", 41656, {"part", "global"}), ("d3plot", 530, {"node", "shell", "solid"})):
        group = [row for row in histories if row["case"] == name]
        assert {row["domain"] for row in group} == kinds
        assert sum(row["samples"] for row in group) == count
        assert all(row["samples"] > 0 and row["curves"] > 0 for row in group)
