"""P04.4. The part set is already sorted on first read. Never certify it as input order."""
import copy
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

import pytest

from ls_prepost_mcp.export_order import read_sets
from tests import test_mixed_set_receipts as mixed
from tools import verify_mixed_set_slots as verifier

ROOT = Path(__file__).resolve().parents[1]
OBSERVATIONS = ROOT / "docs/decisions/evidence/p04-mixed-slot-order/observations.json"
REGISTRY = {"node": mixed.NODES, "shell": list(mixed.SHELLS), "solid": list(mixed.SOLIDS), "part": mixed.PARTS}
READER = '''import sys
import json
import DataCenter as dc
if sys.version_info[:2] < (3, 10):
    raise ValueError("Unsupported native Python vector ABI")
ids = REGISTRY
sids = SETS
report = dict(python=list(sys.version_info[:3]), types=[name for name in dir(dc.Type) if name.isupper()],
              registry={}, mapping={}, slots={}, unavailable=[])
for name in sids:
    kind = getattr(dc.Type, name.upper(), None)
    if kind is None:
        report["unavailable"].append([name, "type"])
        continue
    if name in ids:
        if name == "node":
            registry = list(dc.get_data("node_ids"))
        elif name == "part":
            registry = list(dc.get_data("validpart_ids"))
        else:
            registry = list(dc.get_data("element_ids", type=kind))
        if not all(type(i) is int for i in registry) or sorted(registry) != ids[name]:
            raise ValueError("Inconsistent user ID table")
        report["registry"][name] = registry
        mapping = []
        for uid in registry:
            try:
                pos = dc.get_data("internal_id", type=kind, id=uid)
                if type(pos) is int and 0 <= pos < len(registry):
                    user = dc.get_data("user_id", type=kind, id=pos)
                    mapping.append([uid, pos, user if type(user) is int else None])
                else:
                    mapping.append([uid, pos if type(pos) is int else None, None])
            except Exception as exc:
                report["unavailable"].append([name, "internal_id", type(exc).__name__])
                break
        report["mapping"][name] = mapping
    target = {}
    for sid in sids[name]:
        try:
            vec = list(dc.get_data("ids_inset", type=kind, id=sid))
            if len(vec) > 128 or any(type(v) is not int for v in vec):
                raise ValueError("Unverified native vector")
            target[str(sid)] = vec
        except Exception as exc:
            report["unavailable"].append([name, "ids_inset", sid, type(exc).__name__])
            break
    report["slots"][name] = target
with open("set-slot-ids.json", "w") as stream:
    json.dump(report, stream, allow_nan=False)
'''


def controls():
    result = mixed.entities()
    for group, (kind, ids) in enumerate(REGISTRY.items(), 31):
        for i, uid in enumerate(ids, 1):
            result.append(dict(op="create_set", kind=kind, sid=100*group+i, ids=[uid]))
    for i, face in enumerate(mixed.DIRECT[115], 3501):
        result.append(dict(op="create_set", kind="segment", sid=i, ids=[face]))
    for i, eid in enumerate(sorted(mixed.SHELLS), 3504):
        query = dict(entity_type="shell", predicate=dict(kind="ids", ids=[eid]))
        result.append(dict(op="create_set", kind="segment", sid=i, direction=[0, 0, -1], angle=1, selector=query))
    return result


def program():
    registry = {k: sorted(v) for k, v in REGISTRY.items()}
    tables = {k: [op["sid"] for op in controls() if op["kind"] == k] for k in mixed.KEYS}
    return READER.replace("REGISTRY", repr(registry)).replace("SETS", repr(tables))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def archive():
    raw = OBSERVATIONS.read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == "84d5fc6002ade1eca0e1bc3c09f1563f5e894bccc4bef98c0b744a1ed3933888"
    data = json.loads(raw)
    head = data["header"]
    assert head["head"] == "fa95be45cdcd25868549bc2e7f4ec1ce3fc82162"
    assert head["snapshot"] == "b4b262112a57f4af645666f0b5c98c359f731d9c2aee7654bf27df47124a5580"
    assert head["count"] == 1513 and head["binary"] == verifier.BUILD and head["version"] == "4.13.0.1"
    assert not head["solver"] and not re.search(rb"(?i)[a-z]:[\\/]|\\\\|pythonwoking|appdata|users/", raw)
    assert data["common"]["ops"] == controls()
    return data


def fixture(tmp_path):
    common = archive()["common"]
    model, saved, first, last, before, after = [
        tmp_path / name for name in ("mixed.k", "saved.k", "first.k", "last.k", "initial.json", "final.json")]
    for p, q, key in ((model, saved, "source_lines"), (first, last, "projected_export")):
        payload = ("\n".join(common[key])+"\n").encode("ascii")
        p.write_bytes(payload)
        q.write_bytes(payload)
        mixed.geometry(mixed.cards(payload))
    for p in (before, after):
        p.write_bytes(json.dumps(common["observed"]).encode("ascii"))
    assert verifier.digest(model) == common["model"] and common["raw"] == sha(mixed.fixture())
    return model, saved, before, after, first, last


def test_full_and_compact_reopen_capture_contracts():
    proof = archive()
    common = proof["common"]
    assert sha(program().replace("\n", "\r\n").encode()) == common["bundle"]
    assert common["commands"] == ["new", 'open keyword "input_data"', 'runpython "bootstrap.py"',
                                  'save keyword "script-model.k"', 'runscript "complete.scl"', "exit"]
    expected_slots = sha(json.dumps(common["observed"]).encode("ascii"))
    times, jobs, exports = [], set(), set()
    for sample, profile in zip(proof["profiles"], ("full", "compact"), strict=True):
        assert profile == sample["profile"]
        save = sample["save"]
        assert save["raw_reopen"] and save["root"] == "mixed.k"
        assert save["counts"] == dict(nodes=24, elements=6, states=1) and save["part_ids"] == sorted(mixed.PARTS)
        jobs.update([sample["create"], sample["prepare"], save["save_job"]])
        assert save["native_jobs"] == [r["job"] for r in sample["jobs"][1:3]]
        for i, run in enumerate(sample["jobs"]):
            jobs.add(run["job"])
            assert run["status"] == "succeeded" and run["engine_status"] == "unverified"
            assert run["warnings"] == run["diagnostics"] == run["exit"] == 0 and run["graphics"] is False
            assert run["input"] == common["model"] and run["isolation"] == "windows_job"
            times.append((datetime.fromisoformat(run["start"]), datetime.fromisoformat(run["end"])))
            for key in ("request", "response", "manifest", "engine"):
                assert re.fullmatch("[a-f0-9]{64}", run[key])
            if i in (1, 2):
                assert run["role"] == "inspect_model"
            else:
                assert run["role"] == "execute_native_program"
                checks = run["files"]
                assert checks["input_data"] == run["input"] and checks["program.py"] == common["bundle"]
                assert checks["job.json"] == run["manifest"] and checks["engine-result.json"] == run["engine"]
                assert checks["set-slot-ids.json"] == expected_slots
                exports.add(checks["script-model.k"])
    assert len(jobs) == 14 and all(re.fullmatch("[a-f0-9]{32}", uid) for uid in jobs)
    assert len(exports) == 4 and len(times) == 8 and all(a < b for a, b in times)
    assert all(a[1] <= b[0] for a, b in zip(times, times[1:]))


def test_every_direct_selector_and_control_set_with_original_faces(tmp_path):
    files = fixture(tmp_path)
    model, _, before, _, projected, _ = files
    common = archive()["common"]
    original = read_sets(model, verifier.digest(model))
    exported = read_sets(projected, verifier.digest(projected))
    resolved = verifier.read_order(json.loads(before.read_bytes()), original, verifier.BUILD)
    assert len(original) == len(exported) == 52 and len(resolved) == 44
    for sid, members in mixed.EXPECTED.items():
        kind = list(mixed.KEYS)[sid % 10 - 1]
        assert json.loads(json.dumps(original[kind, sid])) == members
        assert json.loads(json.dumps(exported[kind, sid])) == mixed.EXPORTED[sid]
        if kind != "segment":
            assert resolved[kind, sid] == mixed.EXPORTED[sid]
    assert [key for key in original if original[key] != exported[key]] == [("part", 114)]
    assert [key for key in resolved if resolved[key] != original[key]] == [("part", 114)]
    for i, face in enumerate(mixed.DIRECT[115]+mixed.SELECTED[215], 3501):
        assert original["segment", i] == exported["segment", i] == [tuple(face)]
    result = verifier.verify(*files, verifier.BUILD)
    assert result["stable_on_reopen"] and not result["definition_order_preserved"]
    assert result["native_set_count"] == 44 and result["segment_set_exports"] == 8
    assert result["segment_slots_checked"] is False
    for observation in result["exports"]:
        assert observation["input_sets"] == observation["output_sets"] == 52
        assert observation["differences"] == common["difference"] and observation["difference_count"] == 1


def test_creation_reproduces_both_captured_input_hashes(tmp_path):
    pytest.importorskip("ansys.dyna.core")
    from ls_prepost_mcp.config import Settings
    from ls_prepost_mcp.service import Service

    source = tmp_path / "mixed.k"
    source.write_bytes(mixed.fixture())
    result = Service(Settings(tmp_path)).create_entities(str(source), controls())
    assert result["status"] == "succeeded" and not result["data"]["new_dangling"]
    assert source.read_bytes() == mixed.fixture()
    assert verifier.digest(Path(result["data"]["main"])) == archive()["common"]["model"]


def test_synthetic_input_already_ordered_as_native_slots(tmp_path):
    files = fixture(tmp_path)
    for path in files[:2]:
        raw = path.read_bytes()
        path.write_bytes(raw.replace(mixed.fields(mixed.PARTS).encode(),
                                     mixed.fields(sorted(mixed.PARTS)).encode(), 1))
        assert path.read_bytes() != raw
    result = verifier.verify(*files, verifier.BUILD)
    assert result["definition_order_preserved"] and not result["segment_slots_checked"]


def test_reused_or_ambiguous_observation_cannot_prove_reopen(tmp_path):
    files = fixture(tmp_path)
    for i in (1, 3, 5):
        paths = list(files)
        paths[i] = paths[i - 1]
        with pytest.raises(ValueError, match="distinct"):
            verifier.verify(*paths, verifier.BUILD)
    capture = files[3]
    capture.write_bytes(b'{"registry": {},' + capture.read_bytes()[1:])
    with pytest.raises(ValueError, match="Duplicate"):
        verifier.verify(*files, verifier.BUILD)


@pytest.mark.parametrize("fault", ["node_id", "table", "registry", "control", "missing", "extra",
                                    "slot", "boolean", "part", "order", "segment", "version", "file"])
def test_incomplete_mappings_reordered_rows_and_reversed_faces_cannot_pass(tmp_path, fault):
    files = fixture(tmp_path)
    _, saved, _, after, _, output = files
    obs = copy.deepcopy(json.loads(after.read_bytes()))
    slots = obs["slots"]
    binary = verifier.BUILD
    if fault == "node_id":
        slots["node"]["111"] = mixed.DIRECT[111]
    elif fault == "table":
        obs["mapping"]["part"][2][2] = 71
    elif fault == "registry":
        obs["registry"]["solid"].reverse()
    elif fault == "control":
        slots["shell"]["3202"] = [147]
    elif fault == "missing":
        slots["part"].pop("3404")
    elif fault == "extra":
        slots["solid"]["1"] = [303]
    elif fault == "slot":
        slots["solid"]["113"] = [3, 1, 2]
    elif fault == "boolean":
        slots["node"]["3117"] = [True]
    elif fault == "part":
        slots["part"]["114"] = mixed.PARTS
    elif fault == "order":
        slots["shell"]["112"].reverse()
    elif fault == "segment":
        raw = output.read_bytes()
        output.write_bytes(raw.replace(mixed.fields(mixed.DIRECT[115][1]).encode(),
                                       mixed.fields(mixed.SELECTED[215][-1]).encode(), 1))
        assert output.read_bytes() != raw
    elif fault == "version":
        binary = "a"*64
    elif fault == "file":
        saved.write_bytes(saved.read_bytes()+b"\n")
    after.write_bytes(json.dumps(obs).encode())
    with pytest.raises(ValueError):
        verifier.verify(*files, binary)
