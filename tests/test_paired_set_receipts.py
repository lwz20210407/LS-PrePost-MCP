"""G03 field evidence for the explicit keyword-to-d3plot set path."""

import hashlib
import json
import re
import struct
import subprocess
from pathlib import Path

import pytest

from tests.mixed_pick_evidence import before_mixed_picks

PROJECT = Path(__file__).resolve().parents[1]
EV = PROJECT / "docs/decisions/evidence"
OBS = EV / "g03-paired-sets/observations.json"
DATA = json.loads(OBS.read_bytes())
AUDIT = EV / "g03-paired-audit/observations.json"
REPLAY = json.loads(AUDIT.read_bytes())
PHYSICAL_PATH = EV / "g03-paired-physical/observations.json"
CURRENT = EV / "g03-paired-quality/observations.json"
QUALITY = json.loads(CURRENT.read_bytes())
RECENT = CURRENT.with_name("observations-62.json")
CONTACT = json.loads(RECENT.read_bytes())
READER_PATH = CURRENT.with_name("observations-68.json")
READER = json.loads(READER_PATH.read_bytes())
GEOMETRY_PATH = CURRENT.with_name("observations-69r.json")
GEOMETRY = json.loads(GEOMETRY_PATH.read_bytes())
SAVE_PATH = CURRENT.with_name("observations-74.json")
SAVE = json.loads(SAVE_PATH.read_bytes())
ENDPOINT_PATH = CURRENT.with_name("observations-80.json")
ENDPOINT = json.loads(ENDPOINT_PATH.read_bytes())
PHYSICAL = json.loads(PHYSICAL_PATH.read_bytes())
SELECTOR_PATH = EV / "g03-paired-selector/observations.json"
SELECTOR = json.loads(SELECTOR_PATH.read_bytes())
SOURCE = "src/ls_prepost_mcp/"
SCENARIOS = ("keyword", "keyword-plane", "unpaired", "reference", "reference-plane", "deformed",
             "deformed-plane", "reference-mismatch", "owners-mismatch", "ordered-mismatch", "orientation-mismatch")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def token(value):
    return sha(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode())


def test_bolt_set_pair_provenance_and_all_107_input_digests():
    assert sha(OBS.read_bytes().replace(b"\r\n", b"\n")) == "94c2de8fbae9681318c7c822694265f3e8bc1d3b1c32156ae1056413e5dac7b5"
    assert DATA["task"] == "G03" and DATA["native"] is DATA["solver"] is False
    assert DATA["source"] == dict(
        head="d51793f69de4d1d9583213d4cfa2b663af6d2208", tree="16b391224304c4fc7207ba75297a7f4e58b4cd15",
        snapshot="2b9bbd97f91ad04e5c709dff618d5ebae3e9fd325b534221389f560878666dba", count=1212,
    )
    names = {"tests/test_paired_result_sets.py", "examples/workflows/engineering_request.py"}
    names |= {SOURCE + file for file in (
        "entity_query.py", "model_target_tools.py", "paired_sets.py", "domain/model/selectors.py",
        "domain/model/node_sets.py", "domain/model/geometry.py", "domain/model/_identity.py",
        "domain/results/lasso_backend.py", "domain/results/family.py", "result_entities.py", "core/contracts.py",
    )}
    assert sha(AUDIT.read_bytes().replace(b"\r\n", b"\n")) == "c4b08db197d0596e63c625b0f3a8bbc7bed596aab41a320bdf77d44a316901eb"
    assert REPLAY["source"] == dict(
        head="b01da85d37537780e38dd9ed6b0ebbef50b1a003", tree="b6c8b9bf9fcf1ba85445f0dd9cf2046b42ec1f77",
        snapshot="e8a4f69b9a48e6a93efd3c418a75587a222155c2be985eaf2e379cc3020b6938", count=1254,
    )
    assert sha(PHYSICAL_PATH.read_bytes().replace(b"\r\n", b"\n")) == "17a898050376a8fd3fa55ebc5d2303c790fd815af090ba0186e71f1a5b56e11a"
    assert PHYSICAL["source"] == dict(
        head="2b639fafde8049342b796d389fd52a68b3f0bb22", tree="13c19bc59e7451af88adbbf41e32613264735bd2",
        snapshot="0739c7e7ba92ab87e4c6d74f9044574826856cd4af6dec6ecbdaa9c10ce1c62d", count=1277,
    )
    assert sha(CURRENT.read_bytes().replace(b"\r\n", b"\n")) == "d9a864a503f454dd3e88e288a8eb39bc556a2d2c68a9f9bfdb853af100f3e62f"
    assert QUALITY["source"] == dict(
        head="a443cb2110d84ec6e51b8ea3cbd551f17d9368cd", tree="44c2ceabddab922de1da85e5093cf109f612443e",
        snapshot="c1d1535d233ce516cdb6c4f7da41403715ca8322be6e16b8d8b1044e1c5c260e", count=1282,
    )
    assert set(PHYSICAL["files_lf"]) == names
    assert {n for n in names if QUALITY["files_lf"][n] != PHYSICAL["files_lf"][n]} == {
        SOURCE + "model_target_tools.py"
    }
    assert sha(RECENT.read_bytes().replace(b"\r\n", b"\n")) == "f5605ba60707a069163ff7ebef2a68a488bc1a169ec3a897e3a46ec8a6318ab6"
    assert CONTACT["source"] == dict(
        head="426616d8770b2c9db0ccd2f9e13104891230b436", tree="84fa9528b71db30271b98daa337c49fe61ac10dc",
        snapshot="fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7", count=1295,
    )
    assert set(QUALITY["files_lf"]) == names
    assert {n for n in names if CONTACT["files_lf"][n] != QUALITY["files_lf"][n]} == {
        SOURCE + "model_target_tools.py", SOURCE + "domain/model/geometry.py",
    }
    assert sha(READER_PATH.read_bytes().replace(b"\r\n", b"\n")) == "cf74cf138c96fda2d394dba7c1a4caf62d3f04a51cd540f38b33b6cf7154eec4"
    assert READER["source"] == dict(
        head="ee5d35c810e1eec60c47a9795940f082dfe33741", tree="887b47436ef1bd6127a2e9150dc469e8d9575bd4",
        snapshot="ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1", count=1333,
    )
    assert set(CONTACT["files_lf"]) == names
    assert {n for n in names if CONTACT["files_lf"][n] != READER["files_lf"][n]} == {
        SOURCE + "domain/results/lasso_backend.py"
    }
    assert sha(GEOMETRY_PATH.read_bytes().replace(b"\r\n", b"\n")) == "41fe59b39d80cdf5917071a05089db0ba0fc9394214f95bccb5ea3d51d8e7c26"
    assert GEOMETRY["source"] == dict(
        head="b4574709761d16d133ba3e86a6c622023f97fef5", tree="a65b482710788d1c2250d84d62d5384235b52ff0",
        snapshot="bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496", count=1349,
    )
    assert set(READER["files_lf"]) == names
    assert {n for n in names if GEOMETRY["files_lf"][n] != READER["files_lf"][n]} == {
        SOURCE + "domain/model/geometry.py"
    }
    assert sha(SAVE_PATH.read_bytes().replace(b"\r\n", b"\n")) == "b7bcf76f31c7eb77902520c6b9847a921247ccbdc04b8d153313cae26821ec9c"
    assert SAVE["source"] == dict(
        head="5e3412a86e86a682b83b30334c798104d2e32ad5", tree="75dc6a763e2188c69f6e2e7442d1053b79d3720c",
        snapshot="d052d1b8054efedda0d7fae17d925ae77aa2d01fc28a3ccb81575c962405ae82", count=1367,
    )
    assert GEOMETRY["files_lf"].keys() == SAVE["files_lf"].keys()
    assert {n for n in names if SAVE["files_lf"][n] != GEOMETRY["files_lf"][n]} == {SOURCE + "model_target_tools.py"}
    assert sha(ENDPOINT_PATH.read_bytes().replace(b"\r\n", b"\n")) == "f686bc17cb2175efabe793180af81077bc355e867efd0a1ca8fc4320fa67e2e4"
    assert ENDPOINT["source"] == dict(
        head="3b497c6068c2c70b976ac9592892546dedab384b", tree="b24aa2a8a5b1b4373bc6ec1ecfc644e084ff6417",
        snapshot="3e04c8da4e7e6fe5f10268387ee2007a600004e847fa8d65664a8868dc4dacf1", count=1407,
    )
    assert ENDPOINT["files_lf"].keys() == SAVE["files_lf"].keys()
    assert {n for n in names if ENDPOINT["files_lf"][n] != SAVE["files_lf"][n]} == {
        SOURCE + "entity_query.py", SOURCE + "domain/model/selectors.py",
    }
    assert ENDPOINT["files_lf"] == {n: sha(before_mixed_picks(PROJECT / n)) for n in names}
    assert set(REPLAY["files_lf"]) == names
    assert {n for n in names if PHYSICAL["files_lf"][n] != REPLAY["files_lf"][n]} == {
        SOURCE + "model_target_tools.py", SOURCE + "domain/results/lasso_backend.py"
    }
    assert sha(SELECTOR_PATH.read_bytes().replace(b"\r\n", b"\n")) == "1aea3d4d10677e5dd241f5a483c3dad44af341bacbb8ef62747c55c362f3adf6"
    assert SELECTOR["source"] == dict(
        head="e2d2d955d80acf9cccbd96d9871aa30ef209c9cc", tree="576dbf519536ddabd1978c8104509c5c2a1095e9",
        snapshot="161e6cceee604cae07299cf59851a2c5bffb7addd3d077eb8d6e87eafa89b5a8", count=1240,
    )
    assert set(DATA["files_lf"]) == set(SELECTOR["files_lf"]) == names
    assert {n for n in names if DATA["files_lf"][n] != SELECTOR["files_lf"][n]} == {
        SOURCE + "domain/model/selectors.py"
    }
    assert {n for n in names if SELECTOR["files_lf"][n] != REPLAY["files_lf"][n]} == {
        SOURCE + "model_target_tools.py", SOURCE + "domain/model/geometry.py"
    }
    assert {n for n in names if DATA["files_lf"][n] != REPLAY["files_lf"][n]} == {
        SOURCE + "model_target_tools.py", SOURCE + "domain/model/geometry.py", SOURCE + "domain/model/selectors.py"
    }
    original = EV / "g03-selector-states"
    src = json.loads((original / "evidence.json").read_bytes())["sources"]["Bolt_B_Explicit"]
    provenance = json.loads((original / "source-check.json").read_bytes())["Bolt_B_Explicit"]
    assert DATA["upstream"] == src["source"] and provenance["every_blob_matched"] is True
    assert provenance["commit"] == "8e89e01394267a2b18dc314cc3b01461c5735839"
    assert DATA["source_keyword_sha256"] == src["keyword_sha256"][src["model"]]
    assert DATA["file_count"] == provenance["file_count"] == 107 and len(src["keyword_sha256"]) == 4
    inventory = json.loads((EV / "i01-result-family/evidence.json").read_bytes())
    assert inventory["title_runs"]
    for replay in inventory["title_runs"]:
        bolt, = [r for r in replay["cases"] if r["source_id"].endswith("Bolt_B_Explicit")]
        assert sorted(bolt["keyword_input_sha256"]) == sorted(src["keyword_sha256"].values())
        results = bolt["result_family_sha256"]
        assert len(results) == src["result_files"] == 103
        assert DATA["result_sha256"] == token(results)
        assert DATA["inputs"] == SELECTOR["inputs"] == REPLAY["inputs"] == PHYSICAL["inputs"]
        assert PHYSICAL["inputs"] == token({**src["keyword_sha256"], **results})


def test_explicit_pairs_preserve_the_prior_failure_and_reject_four_distinct_wrong_meshes():
    red = DATA["pilot"]
    assert red["head"] == "697188c77e727eee002844d48a96843b3463853b"
    old = red["source_lf"]
    assert old[SOURCE + "entity_query.py"] != DATA["files_lf"][SOURCE + "entity_query.py"]
    assert old[SOURCE + "model_target_tools.py"] != DATA["files_lf"][SOURCE + "model_target_tools.py"]
    assert old[SOURCE + "result_entities.py"] == DATA["files_lf"][SOURCE + "result_entities.py"]
    assert len(red["cases"]) == 6
    jobs = [r["job"] for r in red["cases"] if "job" in r] + [r["job"] for r in DATA["requests"]]
    assert len(set(jobs)) == len(jobs) == 26 and all(re.fullmatch("[a-f0-9]{32}", job) for job in jobs)
    messages = {
        "unpaired": "sets requires an explicit paired keyword model",
        "reference-mismatch": "Paired reference coordinates differ at stored precision",
        "owners-mismatch": "Paired shell connectivity or ownership differs",
        "ordered-mismatch": "Paired solid connectivity or ownership differs",
        "orientation-mismatch": "Paired beam connectivity, orientation or ownership differs",
    }
    for profile in ("full", "compact"):
        baseline = {r["case"]: r for r in red["cases"] if r["profile"] == profile}
        assert baseline["paired"]["tool_error"] and baseline["paired"]["code"] == "extra_forbidden"
        assert baseline["keyword"]["status"] == "succeeded" and baseline["keyword"]["count"] == 17
        assert baseline["unpaired"]["status"] == "failed" and baseline["unpaired"]["message"] == messages["unpaired"]
        group = {r["scenario"]: r for r in DATA["requests"] if r["profile"] == profile}
        assert tuple(group) == SCENARIOS
        for key, message in messages.items():
            failed = group[key]
            assert failed["status"] == "failed" and "count" not in failed
            assert failed["error"] == {"type": "ValueError", "message": message}
        assert len({group[key]["changed_include_sha256"] for key in messages if key != "unpaired"}) == 4


def test_state_intersection_moves_all_seventeen_nodes_without_certifying_material_metadata():
    frame = DATA["reference_frames"]
    expected_ids = [200034, 200039, 200044, 200050, 200057, 200065, 200074, 200206, 200211, 200216,
                    200222, 200229, 200237, 200246, 200435, 200613, 200614]
    assert frame["ids"] == expected_ids
    assert frame["state"] == 102 and frame["state_time"] == 5.00006628036499
    assert frame["keyword"] == json.loads((EV / "g03-selector-states/sets.json").read_bytes())
    assert frame["keyword"]["predicate"] == dict(kind="sets", set_type="node", ids=[20])
    plane = dict(kind="plane", normal=[1., 0., 0.], origin=[77.5, 0., 0.], side="positive", tolerance=0.)
    assert frame["intersection"] == dict(entity_type="node", predicate=dict(
        kind="boolean", operator="intersection", operands=[frame["keyword"]["predicate"], plane]))
    assert [point[0] for point in frame["reference"]] == [75.] * 17
    assert [point[0] for point in frame["deformed"]] == [80.] * 17
    paired = frame["paired"]
    assert paired["mesh"] == dict(nodes=2126, parts=7, beams=70, solids=784, shells=648,
                                  part_move=None, coordinate_dtype="float32")
    assert paired["files"] == 4 and paired["sha256"] == DATA["source_keyword_sha256"]
    assert paired["resolved_sets"] == [dict(
        set_type="node", ids=[20], member_type="node", count=17, ids_sha256=sha(struct.pack("<17q", *expected_ids)))]
    rows = DATA["requests"]
    assert len(rows) == 22
    for first, second in zip(rows[:11], rows[11:], strict=True):
        assert first["profile"] == "full" and second["profile"] == "compact"
        assert first.keys() == second.keys()
        assert {k for k in first if first[k] != second[k]} == {"profile", "job", "receipt_sha256", "exchange_sha256"}
        if first["status"] == "failed":
            continue
        keyword = first["scenario"].startswith("keyword")
        assert first["status"] == ("succeeded" if keyword else "partial")
        assert first["count"] == (0 if first["scenario"] in ("keyword-plane", "reference-plane") else 17)
        assert first["input_count"] == (4 if keyword else 107)
        assert first["checks"]["input_bytes_unchanged"] == "passed"
        if keyword:
            assert first["checks"]["requested_properties"] == "passed" and not first["warnings"]
        else:
            assert first["checks"]["paired_reference_mesh"] == "passed"
            assert first["checks"]["requested_properties"] == "missing"
            assert any("material/section" in value for value in first["warnings"])


@pytest.mark.parametrize("capture", [SELECTOR, REPLAY, PHYSICAL, QUALITY, CONTACT, READER, GEOMETRY, SAVE, ENDPOINT],
                         ids=["selector", "audit", "physical", "quality", "contact", "reader", "geometry", "save", "endpoint"])
def test_paired_set_replay_renews_all_requests_without_changing_a_result_or_pilot(capture):
    assert DATA.keys() == capture.keys()
    changed = {"source", "files_lf", "requests"}
    if capture is READER:
        assert capture["controller"] == "7d660483f65c18c36560519acd1ebbd22dd172d35cd541627337361500063cbe"
        changed.add("controller")
    assert {k for k in DATA if DATA[k] != capture[k]} == changed
    fresh = {"job", "receipt_sha256", "exchange_sha256"}
    first, second = DATA["requests"], capture["requests"]
    assert len(first) == len(second) == 22
    for before, after in zip(first, second, strict=True):
        assert before.keys() == after.keys()
        assert {k for k in before if before[k] != after[k]} == fresh
        assert re.fullmatch("[a-f0-9]{32}", after["job"])
        for k in ("receipt_sha256", "exchange_sha256"):
            assert re.fullmatch("[a-f0-9]{64}", after[k])
    for k in fresh:
        assert len({item[k] for item in first + second}) == 44
        assert len({item[k] for group in (DATA, SELECTOR, REPLAY, PHYSICAL, QUALITY, CONTACT, READER, GEOMETRY, SAVE, ENDPOINT)
                    for item in group["requests"]}) == 220
    pilot_jobs = {r["job"] for r in DATA["pilot"]["cases"] if "job" in r}
    assert len(pilot_jobs) == 4 and pilot_jobs.isdisjoint(item["job"] for item in second)


def test_paired_set_all_source_commits_match_the_public_records():
    def git(*args):
        return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=PROJECT, timeout=45)

    if not (PROJECT / ".git").exists() or git("rev-parse", "--is-shallow-repository").strip() == b"true":
        pytest.skip("The historical Git trees require a full checkout")
    for capture in (DATA, SELECTOR, REPLAY, PHYSICAL, QUALITY, CONTACT, READER, GEOMETRY, SAVE, ENDPOINT):
        source = capture["source"]
        assert git("rev-parse", source["head"] + "^{tree}").decode().strip() == source["tree"]
        names = list(capture["files_lf"])
        for name in names:
            content = git("show", source["head"] + ":" + name)
            assert sha(content.replace(b"\r\n", b"\n")) == capture["files_lf"][name]
