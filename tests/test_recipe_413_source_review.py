"""Reconstruct the original 4.13 snapshots offline. Execute this file to check all Git witnesses."""

import hashlib
import io
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs/decisions/evidence"
RAW = (BASE / "a08-413-source-review/sources.json").read_bytes().replace(b"\r\n", b"\n")
DATA = json.loads(RAW)
ARCHIVE = (BASE / "a08-413/observations.json").read_bytes().replace(b"\r\n", b"\n")
HISTORY = json.loads(ARCHIVE)
SCOPE = DATA["scope"]
PIN = DATA["reviewed_files"]
MATCHES = DATA["history_matches"]
DISPATCH = DATA["dispatch_paths"]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def snapshots():
    yield DATA["baseline"], DATA["source_files"]
    for group, changes in DATA["deltas"].items():
        result = DATA["source_files"].copy()
        for path, value in changes.items():
            assert result.get(path) != value
            if value is None:
                del result[path]
            else:
                result[path] = value
        yield group, result


def test_nine_original_manifests_and_thirty_node_identities_without_git():
    assert digest(RAW) == "e129bcaaf3dacccde8a1b9686c74a63ffd9f70fc570a8cc56e78f46923092b7e"
    assert digest(ARCHIVE) == DATA["archive_lf"] == "fe2ac748467f6e1a86ba8cf5944a796eff472b7c67130763f82ece48dd868cc5"
    sources = HISTORY["sources"]
    files = dict(snapshots())
    assert files.keys() == sources.keys() and len(files) == 9
    for group, manifest in files.items():
        assert len(manifest) == sources[group]["source_files"]
        assert digest(json.dumps(manifest, sort_keys=True).encode()) == sources[group]["source_snapshot_sha256"]
        assert all(re.fullmatch("[a-f0-9]{64}", value) for value in manifest.values())
    assert Counter(sources[item["group"]]["working_tree_dirty"] for item in HISTORY["recipes"].values()) == {
        None: 19, True: 7, False: 4,
    }
    for desc in sources.values():
        assert (desc["actual_git_head"] is None) == (desc["working_tree_dirty"] is None)
    assert len(DISPATCH) == 10 and len(PIN) == 76 and PIN.keys() == MATCHES.keys()
    assert [p.removeprefix("src/ls_prepost_mcp/") for p in DISPATCH[:4]] == [
        "automation/recipes.py", "server.py", "programs.py", "data/operations.json",
    ]
    expected = {p: {table[p] for table in files.values()} for p in DISPATCH}
    for path in DISPATCH[:4]:
        assert len(expected[path]) == 1
        for original in expected[path]:
            witness = MATCHES[path][original]
            assert witness["format"] == "crlf" and witness["same"] is False
            assert witness["sha256_lf"] != PIN[path]["sha256_lf"]
    for name, receipt in HISTORY["recipes"].items():
        folder = "src/ls_prepost_mcp/native/recipes/" + name + "/"
        template, = [p for p in PIN if p.startswith(folder) and not p.endswith("recipe.yaml")]
        for kind, path in (
            ("driver", receipt["case"].split("::")[0]),
            ("definition", folder + "recipe.yaml"),
            ("template", template),
        ):
            original = receipt[kind + "_original"]
            assert original == files[receipt["group"]][path]
            assert PIN[path]["sha256_lf"] == receipt[kind + "_lf"]
            expected.setdefault(path, set()).add(original)
    assert expected == {p: set(items) for p, items in MATCHES.items()}
    counts = Counter()
    for path, values in MATCHES.items():
        if path in DISPATCH:
            continue
        kind = "driver" if path.startswith("tests/") else "definition" if path.endswith("yaml") else "template"
        for match in values.values():
            counts[kind, match["same"] if match else None] += 1
    assert counts == {
        ("template", True): 30, ("definition", None): 20, ("definition", False): 10,
        ("driver", True): 1, ("driver", False): 2, ("driver", None): 6,
    }


def test_review_anchors_and_common_src_tree():
    revisions = SCOPE["revisions"]
    assert SCOPE["software"] == HISTORY["review_source"]
    assert revisions[0] == {"commit": HISTORY["review_source"], "tree": HISTORY["review_tree"]}
    assert revisions[-1] == {
        "commit": "26943e102ae9ebcd07805679f0db268fbaa9fff0", "tree": "2c6b77f4469df38fc55e42175313ebafe346518e",
    }
    assert revisions[-1]["commit"] == SCOPE["review"]
    assert len(revisions) == len({rev["commit"] for rev in revisions}) == 34
    assert revisions[20]["commit"] == SCOPE["scorer"] == "8b32a4f739a760a9f419f23b635c5f0dc8dac70a"
    assert SCOPE["src_tree"] == "552630ed3c85d0324351e81e8a21f59a74d9a52f"


def git(*args, data=None):
    return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=ROOT, input=data)


def git_blobs(ids):
    stream = io.BytesIO(git("cat-file", "--batch", data=b"".join(k.encode() + b"\n" for k in ids)))
    result = {}
    for key in ids:
        oid, kind, length = stream.readline().decode().split()
        raw = stream.read(int(length))
        assert kind == "blob" and len(raw) == int(length) and stream.read(1) == b"\n"
        result[key] = oid, raw
    assert stream.read() == b""
    return result


def versions(raw):
    normal = raw.replace(b"\r\n", b"\n")
    return {"git": raw, "lf": normal, "crlf": normal.replace(b"\n", b"\r\n")}


def verify_history():
    assert git("rev-parse", "--is-shallow-repository").strip() == b"false"
    review = SCOPE["review"]
    span = SCOPE["software"] + ".." + review
    commits = [SCOPE["software"], *git("rev-list", "--reverse", span).decode().splitlines()]
    assert commits == [row["commit"] for row in SCOPE["revisions"]]
    revs = git("rev-parse", *(spec for h in commits for spec in (h + "^{tree}", h + ":src"))).decode().splitlines()
    assert revs[::2] == [row["tree"] for row in SCOPE["revisions"]]
    assert revs[1::2] == [SCOPE["src_tree"]] * len(commits)
    assert git("rev-list", "--count", span, "--", "src").strip() == b"0"
    records = {name: set() for name in PIN}
    log = git("log", "--full-history", "-m", "--no-renames", "--format=%H", "--raw", "--no-abbrev",
              review, "--", *sorted(PIN))
    revisions = set()
    for line in log.decode().splitlines():
        if line.startswith(":"):
            columns, path = line.split("\t")
            oid = columns.split()[3]
            if oid != "0" * 40:
                records[path].add(oid)
        elif line:
            revisions.add(line)
    ids = sorted(set().union(*records.values()))
    assert len(ids) == DATA["history_blobs"] == 237
    data = git_blobs(ids)
    reviewed = git_blobs([review + ":" + p for p in PIN])
    witnesses = git_blobs([m["seen_at"] + ":" + p for p, rows in MATCHES.items() for m in rows.values() if m])
    for path, desc in PIN.items():
        oid, raw = reviewed[review + ":" + path]
        assert oid == desc["git_blob"]
        assert all(digest(versions(raw)[k]) == desc["sha256_" + k] for k in ("lf", "crlf"))
        for original, match in MATCHES[path].items():
            if match is None:
                assert all(original != digest(b) for o in records[path] for b in versions(data[o][1]).values())
                continue
            ref = match["seen_at"]
            witness_id, content = witnesses[ref + ":" + path]
            assert ref in revisions and witness_id == match["git_blob"] and witness_id in records[path]
            assert digest(versions(content)[match["format"]]) == original
            assert digest(versions(content)["lf"]) == match["sha256_lf"]
            assert match["same"] is (versions(content)["lf"] == versions(raw)["lf"])


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Use Python without -O")
    test_nine_original_manifests_and_thirty_node_identities_without_git()
    test_review_anchors_and_common_src_tree()
    verify_history()
    print("Verified nine snapshots, 76 reviewed files and 237 distinct Git blobs")
