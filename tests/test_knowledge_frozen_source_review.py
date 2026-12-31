"""Check the unchanged A10 software and grouped review without opening any questions or external texts."""

import hashlib
import json
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs/decisions/evidence"
PUBLIC = BASE / "a10-frozen-20"
RAW = (BASE / "a10-frozen-source-review/review.json").read_bytes().replace(b"\r\n", b"\n")
DATA = json.loads(RAW)
AUDIT = json.loads((PUBLIC / "audit.json").read_bytes())
SUMMARY = json.loads((PUBLIC / "summary.json").read_bytes())
EVALUATOR = "tools/evaluate_knowledge_profiles.py"
MATCHER = "tools/evaluate_knowledge.py"
VERIFIER = "tools/verify_frozen_knowledge.py"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def lf(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def identity(raw):
    return dict(
        git_blob=hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw, usedforsecurity=False).hexdigest(),
        sha256_lf=sha(raw),
        sha256_crlf=sha(raw.replace(b"\n", b"\r\n")),
    )


def tree_id(files, mode):
    """Encode a Git tree using Git's directory sorting order and raw object names."""
    children = {}
    entries = []
    for name, oid in files.items():
        prefix, sep, rest = name.partition("/")
        if sep:
            children.setdefault(prefix, {})[rest] = oid
        else:
            entries.append((name, mode, oid))
    entries.extend((name + "/", "40000", tree_id(group, mode)) for name, group in children.items())
    raw = b"".join(
        (kind + " " + name.rstrip("/")).encode() + b"\0" + bytes.fromhex(oid)
        for name, kind, oid in sorted(entries)
    )
    return hashlib.sha1(b"tree " + str(len(raw)).encode() + b"\0" + raw, usedforsecurity=False).hexdigest()


def test_release_file_bindings_are_portable_without_git():
    from tools.refresh_knowledge_evidence import PRODUCT_PATHS

    assert sha(RAW) == "454243dd8f66b9d2b1227152fd6c058b80ecce1f9b89f9cade5bdd1614c0ef82"
    # The archived review predates the extra inputs for attributed search.
    # Bind each review to its own exact inventory, including both cardinalities.
    frozen = set(DATA["product"])
    assert len(frozen) == 15
    current = json.loads((BASE / "a10-attributed-search/evidence.json").read_bytes())
    active = current["product_source_identity"]
    assert len(active) == len(PRODUCT_PATHS) == 33
    assert frozen < set(PRODUCT_PATHS) == {entry["path"] for entry in active}
    archive = json.loads((BASE / "a10-contact-endpoints-refresh/evidence.json").read_bytes())
    products = archive["product_source_identity"]
    assert len(products) == 15 and {v["path"] for v in products} == frozen
    raw_tree = lf(BASE / "a10-frozen-source-review/tree.json")
    assert sha(raw_tree) == "d96e12cacdadc72784d7f3cd0d2ae7ae4372014aa47c890c04da0a75800ebfac"
    tree = json.loads(raw_tree)
    assert len(tree["files"]) == 325 and tree["mode"] == "100644"
    assert tree_id(tree["files"], tree["mode"]) == tree["tree"] == DATA["src_tree"]
    for entry in products:
        path = entry["path"]
        expected = DATA["product"][path]
        assert entry == dict(path=path, git_blob=expected["git_blob"], sha256_lf=expected["sha256_lf"])
        assert tree["files"][path.removeprefix("src/")] == expected["git_blob"], path
    for path, key in ((EVALUATOR, "evaluator_sha256"), (MATCHER, "matcher_sha256")):
        assert identity(lf(ROOT / path)) == DATA["scoring"][path]
        assert DATA["scoring"][path]["sha256_crlf"] == SUMMARY[key]
    inputs = DATA["audit_inputs"]
    assert inputs["verifier_sha256"] == sha(lf(ROOT / VERIFIER))
    assert inputs["summary_sha256"] == sha(lf(PUBLIC / "summary.json").replace(b"\n", b"\r\n"))
    assert inputs["ranking_digests"] == AUDIT["rankings_sha256"]
    assert inputs["software"] == AUDIT["software"] == DATA["anchors"]["software"]["head"]
    assert all(inputs[k] == SUMMARY[k] for k in ("index_sha256", "cases_sha256"))
    for name, digest in DATA["public_lf"].items():
        assert sha(lf(PUBLIC / name)) == digest
    assert DATA["local_review_sha256"] == "438e30501bab1575b427834e9dc1ed699f8feb924b6f858dcf1d52188e39281a"


def test_transitions_reproduce_each_original_category_total():
    grouped = DATA["results"]
    assert len(grouped) == 6 and "pairs" not in DATA
    totals = Counter()
    for category, result in grouped.items():
        changes = result["transitions"]
        totals.update(changes)
        for mode, key in (("public", "lost"), ("with_external", "gained")):
            observed = SUMMARY["modes"][mode]["categories"][category]
            assert sum(changes.values()) == observed["queries"]
            assert changes[key] + changes["retained"] == observed["hits_at_3"]
            for k in ("references", "private_references"):
                assert result[mode][k] == observed[k]
            assert observed["hits_at_3"] <= result[mode]["matching_references"] <= observed["references"]
            assert result[mode]["snippet_disagreements"] == 0
    assert totals == {"retained": 7, "gained": 3, "lost": 1, "missed": 9}
    assert grouped["api"]["transitions"]["gained"] == 1
    assert grouped["user_guide"]["transitions"]["gained"] == 2
    assert sum(m["references"] for m in SUMMARY["modes"].values()) == 78


def test_commands_recede_beyond_three_and_an_inline_phrase_does_not_score():
    from tools.evaluate_knowledge_profiles import identifier_match

    row = DATA["results"]["command"]
    assert row["transitions"] == dict(lost=1, gained=0, retained=0, missed=2)
    assert row["public"]["matching_references"] == row["public"]["references_with_phrase"] == 2
    assert row["with_external"]["references_with_phrase"] == 1
    assert row["with_external"]["matching_references"] == 0
    assert row["with_external"]["references"] == row["with_external"]["private_references"] == 4
    assert row["lost_hit"] == dict(
        correct_public_positions=[1, 3], positions_of_public_hits_at_10=[5, 7],
        private_at_3=3, phrase_at_positions=[1], line_anchored_matches_in_complete_blocks=0,
    )
    assert SUMMARY["limit"] == 3
    # Synthetic wording only. A phrase in prose is insufficient under the original matcher.
    assert not identifier_match("command", "examplecmd", dict(title="Note", snippet="Use examplecmd here"))
    assert identifier_match("command", "examplecmd", dict(title="Note", snippet="Example\n  EXAMPLECMD 5"))


def aggregate(observed):
    result = {}
    for category, declared in observed["category_transitions"].items():
        pairs = [item for item in observed["pairs"] if item["category"] == category]
        changes = dict(retained=0, gained=0, lost=0, missed=0)
        for item in pairs:
            if item["public"]["first"]:
                key = "retained" if item["with_external"]["first"] else "lost"
            else:
                key = "gained" if item["with_external"]["first"] else "missed"
            changes[key] += 1
        assert {k: v for k, v in changes.items() if v} == declared
        group = result[category] = dict(transitions=changes)
        for mode in ("public", "with_external"):
            rankings = [row for item in pairs for row in item[mode]["ranking"]]
            group[mode] = dict(
                references=len(rankings),
                private_references=sum(v["private"] for v in rankings),
                matching_references=sum(v["match"] for v in rankings),
                snippet_disagreements=sum(v["full_match"] != v["match"] for v in rankings),
            )
            if category == "command":
                group[mode]["references_with_phrase"] = sum(v["phrase_in_text"] for v in rankings)
    lost, = [item for item in observed["pairs"] if item["public"]["first"] and not item["with_external"]["first"]]
    assert lost["category"] == "command"
    command = result["command"]
    command["lost_hit"] = dict(
        correct_public_positions=[n for n, row in enumerate(lost["public"]["ranking"], 1) if row["match"]],
        positions_of_public_hits_at_10=lost["public_hit_positions_with_external_at_10"],
        private_at_3=sum(row["private"] for row in lost["with_external"]["ranking"]),
        phrase_at_positions=[n for n, row in enumerate(lost["with_external"]["ranking"], 1) if row["phrase_in_text"]],
        line_anchored_matches_in_complete_blocks=sum(row["full_match"] for row in lost["with_external"]["ranking"]),
    )
    return result


def git(*args):
    return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=ROOT)


def verify_history():
    assert git("rev-parse", "--is-shallow-repository").strip() == b"false"
    heads = {key: item["head"] for key, item in DATA["anchors"].items()}
    for path, expected in DATA["product"].items():
        assert identity(git("show", heads["software"] + ":" + path)) == expected, path
    for key, item in DATA["anchors"].items():
        ref = item["head"]
        assert git("rev-parse", ref + "^{tree}", ref + ":src").decode().splitlines() == [item["tree"], DATA["src_tree"]]
        if key == "review":
            assert ref == "26943e102ae9ebcd07805679f0db268fbaa9fff0"
        elif key == "scorer":
            assert ref.startswith(AUDIT["scorer_fix"])
        else:
            assert ref.startswith(AUDIT[key])
    for key, count in (("software", 33), ("scorer", 13)):
        span = heads[key] + ".." + heads["review"]
        assert int(git("rev-list", "--count", span)) == count
        assert git("rev-list", span, "--", "src") == b""
    old = git("show", heads["software"] + ":" + EVALUATOR)
    new = git("show", heads["scorer"] + ":" + EVALUATOR)
    assert identity(old)["git_blob"] == DATA["before_fix_git_blob"]
    changed = [i for i, (a, b) in enumerate(zip(old.splitlines(), new.splitlines(), strict=True), 1) if a != b]
    assert changed == [88]
    all_files = DATA["product"] | DATA["scoring"]
    for key, head in heads.items():
        paths = sorted(all_files)
        actual = git("rev-parse", *(head + ":" + p for p in paths)).decode().splitlines()
        for path, oid in zip(paths, actual, strict=True):
            if path == EVALUATOR and key in ("software", "protocol", "freeze"):
                assert oid == DATA["before_fix_git_blob"]
            else:
                assert oid == all_files[path]["git_blob"]


if __name__ == "__main__":
    import argparse

    if not __debug__:
        raise SystemExit("Use Python without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-review", type=Path)
    parser.add_argument("--historical-source", type=Path)
    args = parser.parse_args()
    if args.historical_source is None:
        verify_history()
        print("Verified the source history and scoring format correction")
    else:
        for path, expected in DATA["product"].items():
            assert identity(lf(args.historical_source / path)) == expected, path
        print("Verified the 15 original retrieval files")
    if args.local_review is not None:
        observed = json.loads(args.local_review.read_bytes())
        assert aggregate(observed) == DATA["results"]
        for key, digest in DATA["audit_inputs"].items():
            if key == "verifier_sha256":
                assert observed[key] in (digest, sha(lf(ROOT / VERIFIER).replace(b"\n", b"\r\n")))
            else:
                assert observed[key] == digest
        print("Verified grouped local observations")
