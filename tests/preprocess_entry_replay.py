"""Join the original unchanged stdio records to a second pair of isolated MCP workspaces."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEAD = "e2d2d955d80acf9cccbd96d9871aa30ef209c9cc"
TREE = "576dbf519536ddabd1978c8104509c5c2a1095e9"
SNAPSHOT = "161e6cceee604cae07299cf59851a2c5bffb7addd3d077eb8d6e87eafa89b5a8"


def _digest(data):
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def _sources(revision, files):
    """Resolve all recorded bytes from the measured revision in a single Git subprocess."""
    names = list(files)
    requests = "".join(f"{revision}:{path}\n" for path in names).encode()
    blobs = subprocess.check_output(["git", "cat-file", "--batch"], input=requests, cwd=ROOT, timeout=30)
    for name in names:
        header, blobs = blobs.split(b"\n", 1)
        _, kind, size = header.split()
        assert kind == b"blob"
        end = int(size)
        assert _digest(blobs[:end]) == files[name] and blobs[end:end + 1] == b"\n", name
        blobs = blobs[end + 1:]
    assert blobs == b""


def check_host_replay(path, expected, original, category):
    raw = path.read_bytes()
    assert _digest(raw) == expected
    new = json.loads(raw)
    assert new["schema"] == original["schema"] == 1
    assert category in ("profiles", "runs")
    loads = category == "profiles"
    if loads:
        prior, current = original["source_files"], new["source_files"]
        previous_head = original["head"]
        assert (new["head"], new["tree"], new["snapshot"], new["source_count"]) == (HEAD, TREE, SNAPSHOT, 1240)
        assert len(current) == 10
        variable = {"head", "tree", "snapshot", "source_files", "source_count", "drivers",
                    "context_sha256", "completion_sha256", "profiles"}
        manifest_key, response_key = "job_sha256", "reply_sha256"
    else:
        prior, current = original["source"]["files"], new["source"]["files"]
        previous_head = original["source"]["head"]
        assert new["source"] == dict(head=HEAD, tree=TREE, snapshot=SNAPSHOT, count=1240, dirty=False, files=current)
        assert len(current) == 12
        variable = {"source", "completion_sha256", "runs"}
        manifest_key, response_key = "manifest_sha256", "response_sha256"
    assert original.keys() == new.keys()
    assert {key for key in new if new[key] != original[key]} == variable
    assert current.keys() == prior.keys()
    assert {k for k in current if current[k] != prior[k]} == {
        "src/ls_prepost_mcp/domain/model/operations.py", "src/ls_prepost_mcp/model_target_tools.py"}
    _sources(previous_head, prior)
    _sources(HEAD, current)
    if loads:
        _load_reference_replay(path.with_name("reference-replay.json"), new, original)
    else:
        _contact_transaction_replay(path.with_name("transaction-replay.json"), new, original)
    _check_calls(new, original, category, loads, manifest_key, response_key)


def _check_calls(new, original, category, loads, manifest_key, response_key, *, added_checks=False):
    assert set(new[category]) == {"full", "compact"}
    assert new["native"] is False and new["transport"] == "stdio"
    fields = {"request_sha256", response_key, "job_id", manifest_key}
    ids, jobs, requests = set(), set(), set()
    for profile, run in new[category].items():
        old = original[category][profile]
        assert {**run, "calls": old["calls"], "summary_sha256": old["summary_sha256"]} == old
        assert run["summary_sha256"] != old["summary_sha256"]
        assert run["calls"].keys() == old["calls"].keys()
        for label, call in run["calls"].items():
            before = old["calls"][label]
            assert call.keys() == before.keys()
            # Saved jobs have new UUIDs. For direct checks only diagnostics with
            # absolute deck locations change after relocating the workspace.
            changed = {"request_sha256"}
            if "job_id" in call:
                changed = fields
            elif added_checks or (loads and label in {"collision", "unresolved"}):
                changed.add(response_key)
            assert {k for k in call if call[k] != before[k]} == changed, label
            for key in ("request_sha256", response_key):
                assert re.fullmatch("[0-9a-f]{64}", call[key])
            requests.update((call["request_sha256"], before["request_sha256"]))
            if "job_id" in call:
                assert re.fullmatch("[0-9a-f]{32}", call["job_id"])
                assert re.fullmatch("[0-9a-f]{64}", call[manifest_key])
                jobs.update((call[manifest_key], before[manifest_key]))
                ids.update((call["job_id"], before["job_id"]))
    assert len(requests) == (76 if loads else 340)
    assert len(ids) == len(jobs) == (60 if loads else 204)


def _load_reference_replay(path, previous, original):
    """Check the later duplicate diagnostics on the same 38 host requests."""
    raw = path.read_bytes()
    assert _digest(raw) == "66a1fe1f22da3c93a6455058fa597718ecd6758166e8b6827c7e05ce8e8a1dfe"
    new = json.loads(raw)
    assert new["schema"] == 2 and new["source_count"] == 1282
    assert new["head"] == "a443cb2110d84ec6e51b8ea3cbd551f17d9368cd"
    assert new["tree"] == "44c2ceabddab922de1da85e5093cf109f612443e"
    assert new["snapshot"] == "c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e"
    assert new.keys() == previous.keys()
    assert {k for k in new if new[k] != previous[k]} == {
        "schema", "head", "tree", "snapshot", "source_count", "source_files", "drivers",
        "context_sha256", "completion_sha256", "profiles",
    }
    measured = new["source_files"]
    assert measured.keys() == previous["source_files"].keys()
    assert {k for k in measured if measured[k] != previous["source_files"][k]} == {
        "src/ls_prepost_mcp/domain/model/operations.py",
        "src/ls_prepost_mcp/domain/model/references.py",
        "src/ls_prepost_mcp/model_target_tools.py",
        "src/ls_prepost_mcp/server.py",
    }
    _sources(new["head"], measured)
    _check_argument_replay(path.with_name("argument-replay.json"), new, previous, original)

    other = json.dumps([previous, original])
    ids, jobs, requests = set(), set(), set()
    assert new["profiles"].keys() == previous["profiles"].keys()
    for label, run in new["profiles"].items():
        older = previous["profiles"][label]
        assert {**run, "calls": older["calls"], "summary_sha256": older["summary_sha256"]} == older
        assert run["summary_sha256"] != older["summary_sha256"]
        assert run["calls"].keys() == older["calls"].keys()
        for key, item in run["calls"].items():
            old = older["calls"][key]
            assert old.keys() <= item.keys()
            for name in ("request_sha256", "reply_sha256"):
                assert re.fullmatch("[0-9a-f]{64}", item[name])
            assert item["request_sha256"] not in other
            requests.add(item["request_sha256"])
            changed = {"request_sha256", "reply_sha256"}
            if "job_id" in old:
                assert item.keys() == old.keys()
                changed.update(("job_id", "job_sha256"))
                assert re.fullmatch("[0-9a-f]{32}", item["job_id"])
                assert re.fullmatch("[0-9a-f]{64}", item["job_sha256"])
                assert item["job_id"] not in other and item["job_sha256"] not in other
                ids.add(item["job_id"])
                jobs.add(item["job_sha256"])
            else:
                # A curve becomes used once the valid load is added. The initial
                # unused-curve check now fails without an objective input defect.
                assert item.keys() - old.keys() == {"complete", "unused", "failed_checks"}
                assert item["complete"] is True and item["ok"] == (key in ("input", "readback"))
                assert item["unused"] == dict(section=[], material=[], eos=[], hourglass=[],
                                              curve=[] if key == "readback" else [1])
                assert item["failed_checks"] == {
                    "input": ["unused_definitions"], "readback": [],
                    "collision": ["objective_defects", "unused_definitions", "defect:duplicate_ids"],
                    "unresolved": ["objective_defects", "unused_definitions", "defect:dangling_references"],
                }[key]
                assert item["check_status"] == ("failed" if item["failed_checks"] else "passed")
                if key == "input":
                    changed.add("check_status")
            assert {k for k in old if old[k] != item[k]} == changed, key
    assert len(ids) == len(jobs) == 30 and len(requests) == 38


def _contact_transaction_replay(path, previous, original):
    """Replay all five contact definitions including successful writes and rejected requests."""
    raw = path.read_bytes()
    assert _digest(raw) == "4094c2e6412bf0e0df80918cb63d2aea6a0632fb7158a67ec530aee7f420a04b"
    new = json.loads(raw)
    measured = new["source"]["files"]
    assert new["source"] == dict(head="648be4db083f78f8b7304190093100e4593787ae",
                                 tree="5539dd7f3ac035c7c8cfbe19e358713a4439050a",
                                 snapshot="4cd698456e62e7d08a9dc6a5798407cd0c23349a9f89732956d5642c51e00e47",
                                 count=1286, dirty=False, files=measured)
    assert previous.keys() == new.keys()
    assert {k for k in previous if previous[k] != new[k]} == {"source", "completion_sha256", "runs"}
    old = previous["source"]["files"]
    assert len(measured) == len(old) == 12 and measured.keys() == old.keys()
    assert {k for k in measured if old[k] != measured[k]} == {
        "src/ls_prepost_mcp/domain/model/contacts.py",
        "src/ls_prepost_mcp/domain/model/geometry.py",
        "src/ls_prepost_mcp/domain/model/operations.py",
        "src/ls_prepost_mcp/domain/model/references.py",
        "src/ls_prepost_mcp/model_target_tools.py",
        "src/ls_prepost_mcp/server.py",
    }
    _sources(new["source"]["head"], measured)
    _typed_contact_replay(path.with_name("typed-replay.json"), new, original, previous)
    details = path.with_name("transaction-checks.json").read_bytes()
    assert _digest(details) == "f7e3a3b769d1d35d6f4fddb6e2af2370c542cd6c29f4b7ebbc531384cad54e7a"
    summary = json.loads(details)
    assert summary["count"] == 68 and summary["current"] == _digest(raw)
    assert summary["changed"] == [".checks", ".data.ok_scope"]
    assert summary["added_checks"] == [
        dict(name="quality_coverage", status="not_applicable", required=False, source_path=[]),
        dict(name="caller_quality_limits", status="not_applicable", required=False, source_path=[]),
        dict(name="unused_definitions", status="passed", required=False, source_path=["data", "references", "unused"]),
    ]
    for earlier in (original, previous):
        _check_calls(new, earlier, "runs", False, "manifest_sha256", "response_sha256", added_checks=True)
    assert len(new["cards"]) == 33 and len(new["errors"]) == 16


def _typed_contact_replay(path, previous, first, second):
    """Recreate each target with strict transform and selection handling in force."""
    from tests import p06_p09_replay as audit

    proof = audit.replay()
    assert proof["old_five"] == _digest(path.with_name("transaction-replay.json").read_bytes())
    raw = path.read_bytes()
    assert _digest(raw) == proof["five"] == "fa095b73a98b8cc144a216d191d7b2eb021de39a3ddd7e38d91d8716773c5865"
    latest = json.loads(raw)
    assert latest.keys() == previous.keys()
    assert {k for k in previous if previous[k] != latest[k]} == {"source", "completion_sha256", "runs"}
    current = latest["source"]["files"]
    assert latest["source"] == dict(head=audit.HEAD, tree=audit.TREE, snapshot=audit.SNAPSHOT,
                                    count=1295, dirty=False, files=current)
    prior = previous["source"]["files"]
    assert current.keys() == prior.keys()
    assert {k for k in prior if current[k] != prior[k]} == {
        "src/ls_prepost_mcp/domain/model/geometry.py", "src/ls_prepost_mcp/domain/model/operations.py",
        "src/ls_prepost_mcp/model_target_tools.py", "src/ls_prepost_mcp/server.py",
    }
    _sources(audit.HEAD, current)
    for name, token in prior.items():
        audit.assert_after_host(name, token)
        audit.check_after_d62(name, current[name])
    for earlier in (first, second, previous):
        _check_calls(latest, earlier, "runs", False, "manifest_sha256", "response_sha256",
                     added_checks=earlier is not previous)

    record = audit.card_edits()
    fresh = path.with_name("card-edits-replay.json").read_bytes()
    assert _digest(fresh) == record["five"] == "b88e9af0d4bd91f561c7fa27f03a953ee4f61d02651fb92320b16bac8d65e246"
    sealed = json.loads(fresh)
    assert sealed["source"] == dict(head=record["head"], tree=record["tree"], count=record["count"],
                                    snapshot=record["snapshot"], dirty=False, files=sealed["source"]["files"])
    assert sealed["source"]["files"].keys() == current.keys()
    _sources(record["head"], sealed["source"]["files"])
    for name, token in sealed["source"]["files"].items():
        audit.check_after_d68(name, token)
    _check_calls(sealed, latest, "runs", False, "manifest_sha256", "response_sha256")

    sets = audit.set_edits()
    body = path.with_name("set-edits-replay.json").read_bytes()
    assert _digest(body) == sets["five"] == "e1d6982d8fd7995ad5a6cce3ae209dc446e2f4c1193abe79eb200dc1a15b4445"
    updated = json.loads(body)
    assert updated.keys() == sealed.keys()
    assert {k for k in sealed if sealed[k] != updated[k]} == {"source", "completion_sha256", "runs"}
    active = updated["source"]["files"]
    assert updated["source"] == dict(head=sets["head"], tree=sets["tree"], count=sets["count"],
                                     snapshot=sets["snapshot"], dirty=False, files=active)
    assert active.keys() == sealed["source"]["files"].keys()
    assert {n for n, v in active.items() if v != sealed["source"]["files"][n]} == {
        "src/ls_prepost_mcp/compact_server.py", "src/ls_prepost_mcp/domain/model/geometry.py",
        "src/ls_prepost_mcp/domain/model/operations.py", "src/ls_prepost_mcp/domain/model/references.py",
        "src/ls_prepost_mcp/domain/model/sets.py",
    }
    _sources(sets["head"], active)
    _check_calls(updated, sealed, "runs", False, "manifest_sha256", "response_sha256")

    validation = audit.reference_validation()
    body = path.with_name("reference-validation.json").read_bytes()
    assert _digest(body) == validation["five"] == "c53772e41f07de3f32c86c5ca7280b095816c82fbfe25cc3a2eebaa59d55c9f0"
    fresh = json.loads(body)
    assert fresh.keys() == updated.keys()
    assert {k for k in fresh if fresh[k] != updated[k]} == {"source", "completion_sha256", "runs"}
    files = fresh["source"]["files"]
    assert fresh["source"] == dict(head=validation["head"], tree=validation["tree"], count=validation["count"],
                                  snapshot=validation["snapshot"], dirty=False, files=files)
    assert files.keys() == active.keys()
    assert [n for n, v in files.items() if v != active[n]] == ["src/ls_prepost_mcp/domain/model/references.py"]
    _sources(validation["head"], files)
    _check_calls(fresh, updated, "runs", False, "manifest_sha256", "response_sha256")

    properties = audit.property_fields()
    body = path.with_name("property-fields.json").read_bytes()
    assert _digest(body) == properties["five"] == "3cda725a57a06f5a0baa9b648b1ecd014bee05be60594eea0e64357674339c7a"
    latest = json.loads(body)
    assert latest.keys() == fresh.keys()
    assert {k for k in latest if latest[k] != fresh[k]} == {"source", "completion_sha256", "runs"}
    current = latest["source"]["files"]
    assert latest["source"] == dict(head=properties["head"], tree=properties["tree"], count=properties["count"],
                                   snapshot=properties["snapshot"], dirty=False, files=current)
    assert current.keys() == files.keys()
    assert [n for n, v in current.items() if v != files[n]] == ["src/ls_prepost_mcp/model_target_tools.py"]
    _sources(properties["head"], current)
    for name, token in current.items():
        assert _digest((ROOT / name).read_bytes()) == token
    _check_calls(latest, fresh, "runs", False, "manifest_sha256", "response_sha256")


def _check_argument_replay(path, baseline, previous, original):
    """Compare every call after argument validation with its recorded D58 counterpart."""
    raw = path.read_bytes()
    assert _digest(raw) == "3f3baf8de33758f09e60542697e6ab212e98156cfb6e5bb1b5fa493f76c4aebf"
    current = json.loads(raw)
    assert current["schema"] == 3 and current["source_count"] == 1295
    assert current["head"] == "426616d8770b2c9db0ccd2f9e13104891230b436"
    assert current["tree"] == "84fa9528b71db30271b98daa337c49fe61ac10dc"
    assert current["snapshot"] == "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7"
    assert current.keys() == baseline.keys()
    assert {k for k in current if current[k] != baseline[k]} == {
        "schema", "head", "tree", "snapshot", "source_count", "source_files", "drivers",
        "context_sha256", "completion_sha256", "profiles",
    }
    measured = current["source_files"]
    assert measured.keys() == baseline["source_files"].keys()
    assert {k for k in measured if measured[k] != baseline["source_files"][k]} == {
        "src/ls_prepost_mcp/domain/model/operations.py",
        "src/ls_prepost_mcp/model_target_tools.py",
        "src/ls_prepost_mcp/server.py",
    }
    _sources(current["head"], measured)
    _compare_load_profiles(current, baseline, [original, previous, baseline])
    latest_path = path.with_name("card-replay.json")
    raw = latest_path.read_bytes()
    assert _digest(raw) == "f425b8b9ecc757e00afbc346a00777a42409c0e231a8eda299ab4f7f9fcad606"
    latest = json.loads(raw)
    assert latest["schema"] == 3 and latest["source_count"] == 1333
    assert latest["head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert latest["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert latest["snapshot"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    assert latest.keys() == current.keys()
    assert {k for k in latest if latest[k] != current[k]} == {
        "head", "tree", "snapshot", "source_count", "source_files", "drivers",
        "context_sha256", "completion_sha256", "profiles",
    }
    files = latest["source_files"]
    assert files.keys() == measured.keys()
    assert {k for k in measured if measured[k] != files[k]} == {
        "src/ls_prepost_mcp/domain/model/operations.py",
        "src/ls_prepost_mcp/domain/model/references.py",
        "src/ls_prepost_mcp/domain/model/deck.py",
    }
    _sources(latest["head"], files)
    _compare_load_profiles(latest, current, [original, previous, baseline, current])
    guard_path = path.with_name("boundary-replay.json")
    raw = guard_path.read_bytes()
    assert _digest(raw) == "a0226e293018defb7d8c28053f50458ca97cecb2df1229c600d54771d619524e"
    candidate = json.loads(raw)
    assert candidate["schema"] == 3 and candidate["source_count"] == 1344
    assert candidate["head"] == "ac0032ef9c150d93397ac839c71ffc1e3eca97bd"
    assert candidate["tree"] == "b77cbf08fe1f0ac16a634a42beba4bbe55911771"
    assert candidate["snapshot"] == "1e487e37ee5e92e11a436e41ffcedf6373bd71af8962f143fe9b47a6ddb82723"
    assert candidate.keys() == latest.keys()
    assert {k for k in candidate if candidate[k] != latest[k]} == {
        "head", "tree", "snapshot", "source_count", "source_files", "drivers",
        "context_sha256", "completion_sha256", "profiles",
    }
    active = candidate["source_files"]
    assert active.keys() == files.keys()
    assert {k for k in files if files[k] != active[k]} == {
        "src/ls_prepost_mcp/domain/model/operations.py",
        "src/ls_prepost_mcp/domain/model/references.py",
        "src/ls_prepost_mcp/domain/model/loads.py",
        "src/ls_prepost_mcp/compact_server.py",
    }
    _sources(candidate["head"], active)
    _compare_load_profiles(candidate, latest, [original, previous, baseline, current, latest])
    raw = path.with_name("reference-validation.json").read_bytes()
    assert _digest(raw) == "16d83ff08074a1e38fc72dc59feb87b381f99773c0d589fc9f40d220b3c44073"
    fresh = json.loads(raw)
    assert fresh["head"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert fresh["tree"] == "a65b482710788d1c2250d84d62d5384235b52ff0"
    assert fresh["snapshot"] == "bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496"
    assert fresh["source_count"] == 1349 and fresh.keys() == candidate.keys()
    assert {k for k in fresh if fresh[k] != candidate[k]} == {
        "head", "tree", "snapshot", "source_count", "source_files", "drivers",
        "context_sha256", "completion_sha256", "profiles",
    }
    bound = fresh["source_files"]
    assert bound.keys() == active.keys()
    assert [k for k in active if active[k] != bound[k]] == ["src/ls_prepost_mcp/domain/model/references.py"]
    _sources(fresh["head"], bound)
    _compare_load_profiles(fresh, candidate, [original, previous, baseline, current, latest, candidate])
    raw = path.with_name("property-fields.json").read_bytes()
    assert _digest(raw) == "b3e89356af1c5549353861b3a39e0402ff0e6e15459df019ae8ba509a869531b"
    properties = json.loads(raw)
    assert properties["head"] == "2d5d432e0bab94fb94d7b771a25aef5d08738874"
    assert properties["tree"] == "256242729c50f184b4c1bdc64b631ebfb2a61b85"
    assert properties["snapshot"] == "d80d00a2951fc179ad88442faa4878a2594b1b4d1c5c97dd47a239badc6c11d5"
    assert properties["source_count"] == 1353 and properties.keys() == fresh.keys()
    assert {k for k in properties if properties[k] != fresh[k]} == {
        "head", "tree", "snapshot", "source_count", "source_files", "drivers",
        "context_sha256", "completion_sha256", "profiles",
    }
    files = properties["source_files"]
    assert files.keys() == bound.keys()
    assert [k for k in bound if bound[k] != files[k]] == ["src/ls_prepost_mcp/model_target_tools.py"]
    _sources(properties["head"], files)
    for name, value in files.items():
        assert _digest((ROOT / name).read_bytes()) == value, name
    _compare_load_profiles(properties, fresh, [original, previous, baseline, current, latest, candidate, fresh])


def _compare_load_profiles(current, baseline, earlier):
    history = json.dumps(earlier)
    requests, ids, jobs = set(), set(), set()
    assert current["profiles"].keys() == baseline["profiles"].keys()
    for profile, run in current["profiles"].items():
        prior = baseline["profiles"][profile]
        assert {**run, "summary_sha256": prior["summary_sha256"], "calls": prior["calls"]} == prior
        assert run["summary_sha256"] != prior["summary_sha256"]
        assert run["calls"].keys() == prior["calls"].keys()
        for key, item in run["calls"].items():
            old = prior["calls"][key]
            assert old.keys() == item.keys()
            changed = {"request_sha256"}
            if key not in ("input", "readback"):
                changed.add("reply_sha256")
            if "job_id" in old:
                changed.update(("job_id", "job_sha256"))
                assert re.fullmatch("[0-9a-f]{32}", item["job_id"])
                assert re.fullmatch("[0-9a-f]{64}", item["job_sha256"])
                assert item["job_id"] not in history and item["job_sha256"] not in history
                ids.add(item["job_id"])
                jobs.add(item["job_sha256"])
            assert {k for k in item if item[k] != old[k]} == changed
            assert all(re.fullmatch("[0-9a-f]{64}", item[k]) for k in ("request_sha256", "reply_sha256"))
            assert item["request_sha256"] not in history
            requests.add(item["request_sha256"])
    assert len(requests) == 38 and len(ids) == len(jobs) == 30
