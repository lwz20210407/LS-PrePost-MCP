"""Check source identities across successive offline replays from D59 through D75."""
import hashlib
import json
from functools import lru_cache
from pathlib import Path

from tests.quality_source_evidence import check_after_d75
from tests.save_schema_evidence import assert_save_schema_extension

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/decisions/evidence"
HERE = EVIDENCE / "p06-p09-entry-scope"
HEAD = "426616d8770b2c9db0ccd2f9e13104891230b436"
PREVIOUS = "648be4db083f78f8b7304190093100e4593787ae"
TREE = "84fa9528b71db30271b98daa337c49fe61ac10dc"
SNAPSHOT = "fa33dc98ff8771bfdbf3e931e3aaedfaaf72957e670af0933ae4025ef39373b7"


def digest(raw):
    return hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()


@lru_cache
def replay():
    blob = (HERE / "stdio-d62.json").read_bytes()
    assert digest(blob) == "531e3b3a799b5a3f176052d2b5e284fc762cbe0ec534a049d800312a0ba615fe"
    item = json.loads(blob)
    assert (item["schema"], item["head"], item["previous"], item["tree"], item["snapshot"], item["count"]) == (
        1, HEAD, PREVIOUS, TREE, SNAPSHOT, 1295)
    assert not item["native_executed"] and not item["solver_executed"]
    assert item["previous_routes"] == digest((HERE / "contact-replay.json").read_bytes())
    assert item["previous_logs"] == digest((HERE / "contact-logs.json").read_bytes())
    return item


def assert_after_host(path, measured):
    """Compare unchanged modules directly, and both exact digests for reviewed changes."""
    delta = replay()["changed"].get(path)
    if delta:
        assert measured == delta["before"] != delta["after"], path
        measured = delta["after"]
    check_after_d62(path, measured)


@lru_cache
def card_edits():
    blob = (HERE / "stdio-d68.json").read_bytes()
    assert digest(blob) == "12d42c7e794713bc828cb3cad0decee7a1cf5f18c0009fe68adc94e314bebfdf"
    item = json.loads(blob)
    assert item["head"] == "ee5d35c810e1eec60c47a9795940f082dfe33741"
    assert item["tree"] == "887b47436ef1bd6127a2e9150dc469e8d9575bd4"
    assert item["snapshot"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    assert item["schema"] == 2 and item["count"] == 1333
    assert item["previous"] == HEAD and item["previous_digest"] == digest((HERE / "stdio-d62.json").read_bytes())
    assert not item["native_executed"] and not item["solver_executed"]
    return item


@lru_cache
def set_edits():
    blob = (HERE / "stdio-d69.json").read_bytes()
    assert digest(blob) == "201a9e38b67bbff593c100d8430e5c03e707d629d22fb01783282651346e3dc7"
    item = json.loads(blob)
    assert item["head"] == "ac0032ef9c150d93397ac839c71ffc1e3eca97bd"
    assert item["tree"] == "b77cbf08fe1f0ac16a634a42beba4bbe55911771"
    assert item["snapshot"] == "1e487e37ee5e92e11a436e41ffcedf6373bd71af8962f143fe9b47a6ddb82723"
    assert item["schema"] == 3 and item["count"] == 1344
    assert item["previous"] == card_edits()["head"]
    assert item["previous_digest"] == digest((HERE / "stdio-d68.json").read_bytes())
    assert not item["native_executed"] and not item["solver_executed"]
    return item


@lru_cache
def reference_validation():
    blob = (HERE / "stdio-d69r.json").read_bytes()
    assert digest(blob) == "fa4f83eeb6fe587b37c6f293ce8fef95d86d333c1f89e47ae2fc3053d9c481d8"
    item = json.loads(blob)
    assert item["head"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert item["tree"] == "a65b482710788d1c2250d84d62d5384235b52ff0"
    assert item["snapshot"] == "bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496"
    assert item["schema"] == 3 and item["count"] == 1349
    assert item["previous"] == set_edits()["head"]
    assert item["previous_digest"] == digest((HERE / "stdio-d69.json").read_bytes())
    assert not item["native_executed"] and not item["solver_executed"]
    return item


@lru_cache
def property_fields():
    blob = (HERE / "stdio-d72.json").read_bytes()
    assert digest(blob) == "2be60290d49eec420ab0abecfce4dbfcccd54c730040689975b2feee17c5b6ac"
    item = json.loads(blob)
    assert item["head"] == "2d5d432e0bab94fb94d7b771a25aef5d08738874"
    assert item["tree"] == "256242729c50f184b4c1bdc64b631ebfb2a61b85"
    assert item["snapshot"] == "d80d00a2951fc179ad88442faa4878a2594b1b4d1c5c97dd47a239badc6c11d5"
    assert item["schema"] == 3 and item["count"] == 1353
    assert item["previous"] == reference_validation()["head"]
    assert item["previous_digest"] == digest((HERE / "stdio-d69r.json").read_bytes())
    assert not item["native_executed"] and not item["solver_executed"]
    return item


@lru_cache
def save_output():
    blob = (HERE / "stdio-d75.json").read_bytes()
    assert digest(blob) == "43ab14ef0d786e0db15ea749db913bae656812ab9badfefbfb7c344a911872d5"
    item = json.loads(blob)
    assert item["head"] == "a6dde2a55e0040b92b77af25596cbc47468134ff"
    assert item["tree"] == "be2ab9229f102e3fc7f9c220a7ad6f9c835c8a5b"
    assert item["snapshot"] == "29726996091591bd0f262cab244e1126d9ae3facea7c022f40c761a635c75734"
    assert item["schema"] == 3 and item["count"] == 1381
    assert item["previous"] == property_fields()["head"]
    assert item["previous_digest"] == digest((HERE / "stdio-d72.json").read_bytes())
    assert not item["native_executed"] and not item["solver_executed"]
    return item


def check_after_d68(path, measured):
    delta = set_edits()["changed"].get(path)
    if delta:
        assert measured == delta["before"] != delta["after"], path
        measured = delta["after"]
    check_after_d69(path, measured)


def check_after_d69(path, measured):
    delta = reference_validation()["changed"].get(path)
    if delta:
        assert measured == delta["before"] != delta["after"], path
        measured = delta["after"]
    check_after_d69r(path, measured)


def check_after_d69r(path, measured):
    delta = property_fields()["changed"].get(path)
    if delta:
        assert measured == delta["before"] != delta["after"], path
        measured = delta["after"]
    check_after_d72(path, measured)


def check_after_d72(path, measured):
    """Keep both measured source hashes when checking pre-save receipts."""
    if path == "src/ls_prepost_mcp/model_target_tools.py":
        assert_save_schema_extension(ROOT / path, measured)
    if path in {"src/ls_prepost_mcp/model_target_tools.py", "src/ls_prepost_mcp/automation/recipes.py",
                "src/ls_prepost_mcp/domain/model/persist.py"}:
        delta = save_output()["changed"][path]
        assert measured == delta["before"] != delta["after"], path
        measured = delta["after"]
    check_after_d75(path, measured)


def check_after_d62(path, measured):
    if path == "tests/test_contact_check_recipe.py":
        # Only the offline fake-engine test gained a display-precision assertion.
        check = (b'        if not fault:\n'
                 b'            assert [p["peak_token"] for p in row["passes"]] == ["0.400000", "0.400000"]\n')
        raw = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
        assert raw.count(check) == 1
        assert measured == "7dcb2428e4a1c6196c58d25f0f2cb171de1663cc8af0606498bf6b362b4a036a"
        previous = raw.replace(check, b"")
        assert digest(previous) == measured
        prefix, body = previous.split(b"async def exercise(")
        assert digest(prefix) == "21c8ddb1ceffb3d607ee53a93a88e16c2682090c66ed4b19bcaa28cae384e2bb"
        assert raw.split(b"async def exercise(")[1] == body
        assert digest(raw) == "bca75aee5577f29fb6dcdbbc1afdb634dcd566d4865fba12d2c2d1a5ebcc2469"
        return
    delta = card_edits()["changed"].get(path)
    if delta:
        assert measured == delta["before"] != delta["after"], path
        measured = delta["after"]
    check_after_d68(path, measured)
