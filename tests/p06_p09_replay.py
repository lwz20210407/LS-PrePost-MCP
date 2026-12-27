"""Exact bindings for the D59 -> D62 host replay. This is not a native rerun."""
import hashlib
import json
from functools import lru_cache
from pathlib import Path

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
    assert digest((ROOT / path).read_bytes()) == measured, path
