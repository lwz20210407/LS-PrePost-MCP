"""Preserve six-node native raw slots, explicit ADD versus LIST and the pre-save rejection."""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence/p04-native-order-guard"
MODEL = ROOT / "examples/native/node_order.k"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def test_six_node_order_guard_rejects_only_the_reordered_target():
    raw = (FOLDER / "observations.json").read_bytes().replace(b"\r\n", b"\n")
    assert digest(raw) == "946497bd547c0c3d695af53be94e5bd1f7f293945eab0563f4916df5013b0a03"
    report = json.loads(raw)
    assert report["head"] == "c8bf3998b8ae968bae8eeb64727ed2dea5487edd" and report["snapshot"] == "1e31f71b6da8722b8af26d77302b6feed91aa3bd8bf7b7dd665cdd714db6ab9e"
    assert report["executable"] == "ce76fdf75a2f14c0a3e94964809ddd178934d04381f7f31e1e1eb05592bd5414"
    assert report["version"] == "4.13" and not report["solver"]
    for name, value in report["sources"].items():
        assert digest((ROOT / name).read_bytes().replace(b"\r\n", b"\n")) == value
    model = MODEL.read_bytes().replace(b"\r\n", b"\n")
    # The recorded input had its source checkout's line endings.
    if report["newline"] == "CRLF":
        model = model.replace(b"\n", b"\r\n")
    assert digest(model) == report["input"]
    ids = [11, 37, 89, 121, 200, 260]
    first = [121, 37, 11, 89]
    witness = [260, 11, 121, 200, 37, 89]
    jobs = set()
    expected = [(303, "ADD", [101, 202], first), (304, "ADD", [202, 101], sorted(first)), (305, "LIST", first, first)]
    for row, (sid, form, operands, desired) in zip(report["cases"], expected, strict=True):
        assert row["sid"] == sid and row["profile"] == ("compact" if sid == 304 else "full")
        assert row["definition"] == dict(sid=sid, storage=form, operands=operands, members=desired,
                                         witness_sid=501, witness=witness, nodes=ids)
        assert row["program"]["counts"] == dict(nodes=6, elements=0)
        observed = row["before"]
        for item in [observed] if sid == 303 else [observed, row["after"]]:
            assert sorted(item["registry"]) == ids
            assert item["mapping"] == [[v, rank, v] for rank, v in enumerate(ids)]
            control, target = item["sets"]
            assert control == [501, [6, 1, 4, 5, 2, 3]] and target[0] == sid
            inverse = {internal+1: user for _, internal, user in item["mapping"]}
            assert [inverse[v] for v in control[1]] == witness
            assert [inverse[v] for v in target[1]] == (first if sid == 305 else sorted(first))
        actions = [x["action"] for x in row["native"]]
        assert row["native"][0]["job"] == observed["job"]
        if sid == 303:
            assert row["rejected_before_save"] and "after" not in row and "save_job" not in row
            assert actions == ["execute_native_program"] and desired != sorted(desired)
        else:
            assert not row["rejected_before_save"] and row["output"] == report["input"]
            assert actions == ["execute_native_program", "inspect_model", "inspect_model", "execute_native_program"]
            assert row["native"][-1]["job"] == row["after"]["job"]
            assert row["after"]["sets"] == observed["sets"]
            assert [ids[i-1] for i in observed["sets"][1][1]] == desired
        for job in row["native"]:
            assert re.fullmatch("[0-9a-f]{32}", job["job"]) and job["job"] not in jobs
            assert re.fullmatch("[0-9a-f]{64}", job["manifest"])
            jobs.add(job["job"])
    assert len(jobs) == 9
    prior = report["previous"]
    assert prior["head"] == "e27b1d38051d41fc1ae0d2d1896f9dd2491e9eb5"
    assert prior["snapshot"] == "0d379fa70020f64e1d58d2def179a700df27c1dd0bca2f205b3e91b586b49234"
    assert prior["count"] == 1466 and prior["input"] == report["input"]
    assert report["sources"].keys() == prior["sources"].keys()
    changed = {key for key, value in prior["sources"].items() if report["sources"][key] != value}
    assert changed == {"examples/workflows/native_node_order.py", "tests/test_native_node_order.py"}
    for current, old in zip(report["cases"], prior["cases"], strict=True):
        assert current["status"] == "passed" and current["exit_status"] == 0
        assert old["definition"] == current["definition"] and old["sid"] == current["sid"]
        assert old["profile"] == current["profile"] and old["rejected_before_save"] == current["rejected_before_save"]
        for phase in ["before"] if current["sid"] == 303 else ["before", "after"]:
            for key in ("registry", "mapping", "sets", "raw"):
                assert old[phase][key] == current[phase][key]
        if old["sid"] == 303:
            assert old["status"] == "failed" and old["exit_status"] == 1
            assert old["error"] == "ExceptionGroup wrapping OrderMismatch"
            assert old["result_log"] == "53579bf470fd4962a00a45471695318f2702834936899ab7b0cc06141cc3c5b4"
            assert "after" not in old and "save_job" not in old
        else:
            assert old["status"] == "passed" and old["exit_status"] == 0
            assert old["output"] == report["input"]
        assert [job["action"] for job in old["native"]] == [job["action"] for job in current["native"]]
        for job in old["native"]:
            assert re.fullmatch("[0-9a-f]{32}", job["job"]) and job["job"] not in jobs
            jobs.add(job["job"])
    assert len(jobs) == 18
