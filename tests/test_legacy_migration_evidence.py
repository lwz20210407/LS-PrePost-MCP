"""Cross-check the Windows A08 evidence against both historical sources offline."""

import hashlib
import itertools
import json
import re
from pathlib import Path

from examples.workflows import bundle_scale, legacy_box
from ls_prepost_mcp.program_bundle import identity

EVIDENCE = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/a08-legacy-yaml/observations.json"
SHA = "f1e1012113f63cfd3a2fe9f61a1889a1db7d8967ed857a005cda23ab489e9556"


def digest(b):
    return hashlib.sha256(b).hexdigest()


def test_windows_archived_migrations():
    raw = EVIDENCE.read_bytes().replace(b"\r\n", b"\n")
    assert digest(raw) == SHA
    assert b"\\" not in raw and not re.search(rb"[a-zA-Z]:/|/Users/|/home/", raw)
    doc = json.loads(raw)
    assert doc["tree"] == "e293f201a66c4f4687f432e0b1ad261ee9d4dea7"
    assert doc["version"] == "4.13" and doc["file_version"] == "4.13.0.1"
    assert doc["model_sha256"] == digest(bundle_scale.MODEL)
    assert doc["changed_source_sha256"] == digest(b'{"base":99}')
    rows = doc["runs"]
    assert len(rows) == len({row["job_id"] for row in rows}) == 6
    assert len({row["native_echo_sha256"] for row in rows}) == 6
    entries = {(r["context"], r["key"]): r for r in rows}
    assert set(entries) == {
        ("batch", "scale0"),
        ("batch", "scale1"),
        ("batch", "box0"),
        ("batch", "box1"),
        ("session", "scale0"),
        ("session", "scale1"),
    }
    # The old helper file and native Python program used Windows CRLF. The YAML
    # candidate and cfile payload used literal LF. Do not use host os.linesep.
    files = {
        "pkg/helper.py": bundle_scale.HELPER.replace("\n", "\r\n").encode("ascii"),
        "pkg/__init__.py": b"",
        "data/config.json": b'{"base":5}',
    }
    deps = [dict(name=n, size=len(data), sha256=digest(data)) for n, data in files.items()]
    assert set(doc["migrated"]) == {"batch", "session"}
    for context, templates in doc["migrated"].items():
        assert set(templates) == {"box", "scale"}
        for label, recipe in templates.items():
            scale = label == "scale"
            original = bundle_scale.DEF if scale else legacy_box.archived_request()
            text = original["code"].replace("{{factor}}", "PARAMETERS['factor']")
            record = recipe["migration"]
            assert record["recipe_id"] == "legacy_" + record["source_sha256"][:20]
            assert record["source_code_sha256"] == digest(original["code"].encode("ascii"))
            assert record["template_sha256"] == digest(text.encode("ascii"))
            assert record["native_status"] == "unverified" and record["executed"] is False
            assert record["legacy_source_modified"] is False
            assert record["dependencies"] == (deps if scale else [])
            assert record["channel"] == original["language"]
            for index, value in enumerate((2, 4) if scale else (5, 7)):
                key = label + str(index)
                if not scale and context == "session":
                    assert (context, key) not in entries
                    if index == 0:
                        assert recipe["prepared_sha256"] == entries["batch", key]["bundle_sha256"]
                    continue
                row = entries[context, key]
                assert row["counts"] == {"nodes": 8, "elements": 1, "states": 1}
                assert row["declared_contract_verified"] is True and row["recipe_id"] == record["recipe_id"]
                assert row["parameters"] == {"factor" if scale else "width": value}
                if index == 0:
                    assert row["parameters"] == original["defaults"]
                    assert row["bundle_sha256"] == recipe["prepared_sha256"]
                if scale:
                    content = text.replace("\n", "\r\n").encode("ascii")
                    contract = dict(
                        language="python",
                        dependencies=deps,
                        outputs=original["outputs"],
                        expected_counts=original["expected_counts"],
                        python_parameters={"factor": value},
                    )
                    assert row["bundle_sha256"] == identity(content, contract)
                    assert row["bundle_sha256"] == entries["batch", key]["bundle_sha256"]
                    assert type(row["observed"]) is int and row["observed"] == 5 * value
                    assert row["output_sha256"] == digest(str(5 * value).encode("ascii"))
                else:
                    content = text.replace("{{width}}", str(value)).encode("ascii")
                    assert row["bundle_sha256"] == digest(content)
                    assert row["observed"] == dict(
                        node_ids=list(range(1, 9)),
                        xyz=[[x, y, z] for z, y, x in itertools.product((0, 4), (0, 3), (0, value))],
                        solid=1,
                        part=1,
                        connectivity=[1, 2, 4, 3, 5, 6, 8, 7],
                    )
                assert row["program_sha256"] == digest(content)
