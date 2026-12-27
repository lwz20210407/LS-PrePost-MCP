"""P06. Bind the opt-in check_model calls to prior explicit-recipe captures."""

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAPTURE = ROOT / "docs/decisions/evidence/p06-contact-endpoints"


def read(filename, expected):
    raw = (CAPTURE / filename).read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == expected
    return json.loads(raw)


def test_two_routes_match_each_original_job_and_table_without_sharing_an_invocation():
    pairs = read("entry.json", "16ce6c9b5fac846577f98ddc0f95481a9cad37bb0a20eb5c0179c29595a1dcc2")
    reference = read("recipes.json", "6bef3f2ee318c04d2369fc21d697ea677daecd7667842365ca5c1c242232f17a")
    assert pairs["heads"] == [
        "2ff49dce12ec213b0e5f0959ad4149cbeb2840ef",
        "6b5baf01ebd042d0d9962f0a6f2cb607f285869d",
    ]
    rows = {(row["file_version"], row["recipe"]): row for row in reference["runs"]}
    expected = {(v, k, mode) for v, k in rows for mode in ("gap", "overlap")}
    assert len(expected) == len(pairs["cases"]) == 50
    identifiers = set()
    for item in pairs["cases"]:
        build, form, mode = item["build"], item["form"], item["configuration"]
        key = ("4." + build[1:] + ".0.1", "contact_check_" + form)
        expected.remove((*key, mode))
        old = rows[key]
        explicit, automatic = item["explicit"], item["automatic"]
        assert explicit["profile"] == old["profile"]
        assert {explicit["profile"], automatic["profile"]} == {"full", "compact"}
        assert item["parameters"] == old["parameters"]
        assert explicit["receipt"] == old[mode]["recipe_result_sha256"] != automatic["receipt"]
        assert item["max_component_error"] <= 1.1e-5
        assert item["nodes"] == len(old[mode]["nodes"]) == (0 if mode == "gap" else 9 + (form != "nodes"))
        assert len(automatic["jobs"]) == 1 + int(mode == "overlap")
        for index, (a, b, step) in enumerate(zip(explicit["jobs"], automatic["jobs"], old[mode]["steps"], strict=True)):
            assert a["id"] == step["job_id"] and a["log"] == step["native_log_sha256"]
            assert a["program"] == b["program"] == step["program_sha256"]
            assert a["dump"] == b["dump"] == (old[mode]["report_sha256"] if index else None)
            assert item["model"] == step["model_sha256"] and pairs["executables"][build] == step["executable_sha256"]
            assert item["nodes"] == step["count"] and item["max_depth"] == step["max_depth"]
            for job in (a, b):
                assert re.fullmatch("[0-9a-f]{32}", job["id"]) and re.fullmatch("[0-9a-f]{64}", job["log"])
                identifiers.add(job["id"])
    assert not expected and pairs["total_jobs"] == len(identifiers) == 150
