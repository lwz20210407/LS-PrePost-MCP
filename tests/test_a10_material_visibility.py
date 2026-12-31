"""A10. Check the search replay after updating API line references and KI-048."""

import math
from collections import Counter

from tests.test_a10_current_replay_evidence import SEGMENT, _check_replay_files

# Compare two frozen captures even when the active public index advances.
MATERIAL_VISIBILITY = SEGMENT.parent / "a10-material-visibility"


def test_restored_six_call_examples_and_model_directory_note_preserve_retrieval():
    old = _check_replay_files(SEGMENT, "20fb59e9800b2092a07351f1ab85eb8c07211a258cf2e3a3d4bfd239d1fa83d0")
    new = _check_replay_files(MATERIAL_VISIBILITY, "4a55475db2f549d264dfa350141914da95f12a8198b211215f2308fce08aa2c9")
    assert new["actual_git_revision"] == new["index"]["build"]["actual_git_revision"] == (
        "6cbe9745386fc71ff5f40dfc85f983bf87920988"
    )
    assert new["index"]["sha256"] == "0186024bddff456991c8a685d1dc3b9706a436b0464018c4ddcc8eadb1f2c5e1"
    assert old["index"]["visibility"] == new["index"]["visibility"] == {"public": 68385}
    assert old["index"]["categories"] == new["index"]["categories"]
    assert new["index"]["categories"]["api"] == 25
    assert old["runner_source_identity"] == new["runner_source_identity"]
    cards = "src/ls_prepost_mcp/domain/model/cards.py"
    issues = "docs/KNOWN_ISSUES.md"
    for first, second, count, changes in (
        (old["product_source_identity"], new["product_source_identity"], 33,
         {cards, "src/ls_prepost_mcp/knowledge_api.py"}),
        (old["index"]["build"]["input_source_identity"], new["index"]["build"]["input_source_identity"], 93,
         {cards, issues, "src/ls_prepost_mcp/embedded.py"}),
        (old["test_source_identity"], new["test_source_identity"], 6, {"tests/test_a10_current_replay_evidence.py"}),
    ):
        a, b = ({row["path"]: row for row in rows} for rows in (first, second))
        assert len(first) == len(second) == len(a) == len(b) == count and a.keys() == b.keys()
        assert {path for path in a if a[path] != b[path]} == changes

    # Compare at the original position in each response. Never sort away a ranking change.
    delta = Counter()
    assert len(new["sets"]) == 4 and sum(group["run"]["queries"] for group in new["sets"].values()) == 98
    for name, group in new["sets"].items():
        rows = old["sets"][name]["run"]["results"]
        for before, after in zip(rows, group["run"]["results"], strict=True):
            for x, y in zip(before["returned"], after["returned"], strict=True):
                if x["score"] != y["score"]:
                    assert math.isfinite(y["score"])
                    delta["score"] += 1
                    x["score"] = y["score"]
                if x["id"] != y["id"]:
                    source = x["source_id"]
                    assert source == y["source_id"] and source in ("project-scripting-examples", issues)
                    delta[source] += 1
                    if source == "project-scripting-examples":
                        assert x["reference"]["locator"] == "repo://src/ls_prepost_mcp/embedded.py"
                        assert x["version"] == "sha256:bf8b03e605128a874c46c9afe1834b2e788440e2066dc5044fb1582c675b9512"
                        assert y["version"] == "sha256:3b8a47fef3975a0ad35f1de8abfabdb1d6b6c847b8b94af1bca75bf35701a179"
                        x["version"] = y["version"]
                    elif x["text_sha256"] != y["text_sha256"]:
                        assert x["reference"]["title"] == "KI-048 4.10 队列会话的模型目录读回"
                        assert y["reference"]["title"] == "KI-048 4.10 和 4.12 的会话模型目录读回"
                        assert x["version"] == "sha256:" + x["text_sha256"]
                        assert y["version"] == "sha256:" + y["text_sha256"]
                        x["version"] = y["version"]
                        delta["KI-048"] += 1
                        x["reference"]["title"] = y["reference"]["title"]
                        x["text_sha256"] = y["text_sha256"]
                    x["id"] = y["id"]
    assert delta == {"score": 264, "project-scripting-examples": 6, issues: 17, "KI-048": 1}
    assert old["sets"] == new["sets"]
