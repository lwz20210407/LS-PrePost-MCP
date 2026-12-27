"""Reconstruct the educational excerpt, without counting it as a runnable tutorial macro."""

import hashlib
import json
import math
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "docs/decisions/evidence/a05-fragment-review"
PANEL = ROOT / "examples/native/part_sets/panel.mac"
MODEL = PANEL.with_name("panels.k")
PRIOR = HERE.parent / "a05-direct-macro/observations.json"
RAW = (HERE / "observations.json").read_bytes().replace(b"\r\n", b"\n")
RUN = json.loads(RAW)
DIRECT = json.loads(PRIOR.read_bytes())["runs"]
# CUMT_Blaster, https://www.jishulink.com/post/1943414, §§ 2.1 and 2.2(7).
# Join the header and one command. The full original program was unavailable.
FRAGMENT = "*lsprepost macro command file\n*macro begin dealwithd3plot2\nmeasure dist {}\n*macro end\n"
PAIRS = ("N145790/0 N290391/0 ;", "N145790/0 N290391/0", "N11/0 N37/0", "N11 N37")
LABELS = ("literal_terminator", "one_line_only", "project_substitution", "project_explicit",
          "observed_0", "observed_1", "project_unsafe_suffix")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def test_recorded_profiles_bind_only_the_preparation_evidence():
    assert sha(RAW) == "6ce621302e690face983645193292c979acd7aee6ada3d78035237355a679acc"
    assert RUN["measured"]["head"] == "e4a759614b7c245a4ab585e2f3783d4b28644208"
    assert RUN["raw_files"] == 94 and RUN["teaching_examples_added"] == 0
    assert not RUN["native_launched"] and not RUN["solver_launched"] and not RUN["public_file_complete"]
    for key, path in (("prior", PRIOR), ("panel", PANEL), ("mesh", MODEL)):
        assert sha(path.read_bytes().replace(b"\r\n", b"\n")) == RUN[key]
    rows = RUN["cases"]
    assert [(r["profile"], r["label"]) for r in rows] == [
        (profile, label) for profile in ("full", "compact") for label in LABELS
    ]
    assert len({r["job"] for r in rows if r["prepared"]}) == 10
    assert len({r["response"] for r in rows}) == 14
    for full, compact in zip(rows[:7], rows[7:]):
        for key in ("label", "source", "program", "prepared", "reason", "line", "legacy_job", "checked_distance"):
            assert full.get(key) == compact.get(key)


@pytest.mark.parametrize("index", range(7), ids=LABELS)
def test_fragment_and_project_examples_are_reproducible_without_launch(tmp_path, index):
    record = RUN["cases"][index]
    source = PANEL.read_text(encoding="ascii")
    name = "Inspect"
    kwargs = {}
    if index < 4:
        source = FRAGMENT.format(PAIRS[index])
        name = "dealwithd3plot2"
    elif index == 6:
        source = source.replace("N&{mend}", "N&{mend} ;")
    else:
        example = DIRECT[index - 4]
        kwargs = dict(parameters=example["overrides"], expected_counts=example["counts"],
                      outputs=[dict(name=example["bindings"]["dst"], kind="keyword")])
    assert sha(source.encode()) == record["source"]
    path = tmp_path / "input.mac"
    path.write_bytes(source.encode())
    service = Service(Settings(tmp_path))
    if index in (0, 6):
        assert not record["prepared"] and record["line"] == (3 if index == 0 else 13)
        with pytest.raises(ValueError, match=rf"line {record['line']}: .*one command per line"):
            service.prepare_native_program("macro", path=str(path), macro_name=name, **kwargs)
        return
    result = service.prepare_native_program("macro", path=str(path), macro_name=name, **kwargs)
    assert result["status"] == "prepared" and record["prepared"]
    program = (Path(result["job_directory"]) / "program.cfile").read_bytes()
    assert sha(program) == record["program"] == result["data"]["source_sha256"]
    if index < 4:
        assert program == f"measure dist {PAIRS[index]}\n".encode()
    else:
        assert record["legacy_job"] == example["job"] and record["program"] == example["program_sha256"]
        assert math.hypot(*example["delta"]) == record["checked_distance"]
        assert abs(record["checked_distance"] - example["distance_printed"]) <= 5e-6
    assert not list(tmp_path.rglob("engine-result.json"))
