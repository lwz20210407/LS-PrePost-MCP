"""Check P03.1 against both keyword aliases, the registry and the actual written fixed-width rows."""
import hashlib
import io
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from examples.workflows import fixture_roundtrip, include_card_edits
from ls_prepost_mcp import model_recipes
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.domain.model import KeywordDeck
from ls_prepost_mcp.domain.model.keyword_docs import keyword_doc
from ls_prepost_mcp.domain.model.schema import _pydyna_class
from ls_prepost_mcp.service import Service

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "docs/decisions/evidence"
ROUTING = ARCHIVE / "p02-p03-material-routing"
CODES = ("MAT_001", "MAT_003", "MAT_015", "MAT_020", "MAT_024", "MAT_098", "EOS_001", "EOS_004")
FAILED = ("1-vp", "2-vp", "2-rateop", "2-it", "3-couple", "3-cmo", "4-vp")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def stable(item):
    return sha(json.dumps(item, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")).encode())


@pytest.fixture(scope="module")
def proof():
    raw = (ARCHIVE / "p03-field-sources/evidence.json").read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == "29cf9dafa682fffa20954d55be5a1b7de0f1e98c1f5f361727d70fb45eec082f"
    return json.loads(raw)


def check_git_sources(head, paths, hashes):
    queries = "".join(f"{head}:{path}\n" for path in paths.values()).encode()
    stream = io.BytesIO(subprocess.check_output(["git", "cat-file", "--batch"], input=queries, cwd=ROOT, timeout=30))
    for key in paths:
        _, kind, size = stream.readline().split()
        assert kind == b"blob" and sha(stream.read(int(size))) == hashes[key], key
        assert stream.read(1) == b"\n"
    assert not stream.read()


def test_both_clean_sources_and_enum_counterexamples(proof):
    assert proof["task"] == "P03.1" and proof["status"] == "partial"
    assert not any(proof[key] for key in ("native_started", "solver_started", "acceptance_changed"))
    assert proof["public_inputs"] == include_card_edits.SOURCE
    assert len(proof["source_paths"]) == len(proof["source_lf"]) == 25
    assert proof["earlier"]["prior_cards"] != proof["source_lf"]["cards"]
    for version, head, state in (
        ("earlier", "cf44648d60addcd9d855e334d1b8db2527072d17", "created"),
        ("current", "081ffd6a2a36467ff82427853b5eeefcf9b36db4", "failed"),
    ):
        item = proof[version]
        assert item["source"]["head"] == head and item["source"]["dirty"] is False
        hashes = dict(proof["source_lf"])
        if version == "earlier":
            hashes["cards"] = item["prior_cards"]
        check_git_sources(head, proof["source_paths"], hashes)
        assert set(item["profiles"]) == {"full", "compact"}
        for run in item["profiles"].values():
            assert run["requests"] == 27 and run["success"] == 18
            assert run["failures"] == {"invalid-" + key: state for key in FAILED}
            assert all(re.fullmatch("[a-f0-9]{64}", run[name + "_sha256"]) for name in (
                "jobs", "requests_responses", "job_manifests", "captured_catalog"))


def test_all_nine_references_recomputed_from_both_source_sets(proof):
    recipes, types, provider, sources = model_recipes.load_registry()
    assert provider == proof["provider"] and not provider["private_manual_used"]
    assert {k: v["locator"].removeprefix("repo://") for k, v in sources.items()} == proof["source_paths"]
    assert {k: v["sha256_lf"] for k, v in sources.items()} == proof["source_lf"]
    expected = [row["id"] for row in proof["fields"]] + ["model:johnson-cook-solid-part"]
    selected = [r for r in recipes.values() if r["family"] in ("material", "eos", "assembly")]
    assert [row["id"] for row in selected] == expected and len(expected) == 9
    transitions = json.loads((ROUTING / "enum-fields.json").read_bytes())
    for i, recipe in enumerate(selected):
        desc = model_recipes.describe(recipe, types, provider, sources)
        key = recipe["id"]
        assert desc["tier"] == "candidate" and desc["verification_level"] == "L1"
        assert desc["contexts"] == ["host"] and not desc["native_executed"] and not desc["versions_verified"]
        signature = dict(recipe=recipe, provider_snapshot=provider, parameters=desc["parameters"])
        current = stable(dict(signature, source_versions=proof["source_lf"]))
        prior = stable(dict(signature, source_versions=dict(proof["source_lf"], cards=proof["earlier"]["prior_cards"])))
        assert current == proof["current"]["refs"][key] != proof["earlier"]["refs"][key] == prior
        for profile in ("full", "compact"):
            entry = transitions["runs"][profile]["rows"][i]
            assert entry["reference"] == desc["reference"] == key + "@" + current
            assert entry["stale"] == key + "@" + prior
            assert entry["output"] == proof["verified_outputs"][f"impact{i}"]


def test_only_the_nine_impact_steps_link_to_the_five_earlier_native_runs(proof):
    raw = (ROUTING / "native-d74.json").read_bytes().replace(b"\r\n", b"\n")
    assert sha(raw) == proof["earlier_native_lf"]
    runs = json.loads(raw)["runs"]["p03"]
    assert len(runs) == 5 and {r["build"] for r in runs} == {"410", "411", "412", "413", "414"}
    current = json.loads((ROUTING / "enum-fields.json").read_bytes())["runs"]
    host = current["full"]["bindings"]
    assert stable(host) == stable(current["compact"]["bindings"]) == proof["material_readback_sha256"]
    for row in runs:
        assert [item["output"] for item in row["edits"]] == [
            {"impact.k": proof["verified_outputs"][f"impact{i}"]} for i in range(9)]
        assert row["saves"][0]["main_sha256"] == proof["verified_outputs"]["impact8"]
        # D74 serializes these four exact integral floats as JSON integers.
        native = row["readback"]
        assert stable(native) == "b664dac3fd47b8a7f0e26bbc8c9a887b56d3fd710663f3755e29e1336b302d2d"
        assert native == host
        for index, name in ((6, "con1"), (6, "con2"), (10, "c"), (12, "c")):
            assert type(native["cards"][index]["fields"][name]) is int
            assert type(host["cards"][index]["fields"][name]) is float
        assert row["readback"]["parts"] == [[1, 1, 1, 0], [2, 41, 31, 51]]


def field_facts(keyword, source):
    doc = keyword_doc(keyword)
    assert doc["source"] == {"fields": "ansys-dyna-core 0.12.1", "manual": "not configured"}
    assert doc["manual"] is None
    cls, _ = _pydyna_class(keyword)
    assert cls.__module__ == source["module"] and cls.__name__ == source["provider_class"]
    raw = Path(sys.modules[cls.__module__].__file__).read_bytes()
    assert sha(raw.replace(b"\r\n", b"\n")) == source["module_lf"]
    return {field["name"]: dict(kind=card["kind"], option=card["option"], card=card["card"],
                                columns=field["columns"], type=field["type"])
            for card in doc["cards"] for field in card["fields"]}


def test_assembly_field_sources(proof, monkeypatch):
    pytest.importorskip("ansys.dyna.core")
    monkeypatch.delenv("LSPP_MANUAL_INDEX", raising=False)
    assert set(proof["assembly"]) == {"*SECTION_SOLID", "*PART"}
    for keyword, source in proof["assembly"].items():
        fields = field_facts(keyword, source)
        assert {name: fields[name] for name in source["fields"]} == source["fields"]


@pytest.mark.parametrize("i", range(8), ids=CODES)
def test_numeric_and_named_schema_match_real_fixed_width_output(proof, i, monkeypatch, tmp_path):
    pytest.importorskip("ansys.dyna.core")
    monkeypatch.delenv("LSPP_MANUAL_INDEX", raising=False)
    row = proof["fields"][i]
    assert row["numeric"] == "*" + CODES[i]
    fields = field_facts(row["keyword"], row["named_provider"])
    assert fields == field_facts(row["numeric"], row["numeric_provider"])
    recipes, types, provider, sources = model_recipes.load_registry()
    desc = model_recipes.describe(recipes[row["id"]], types, provider, sources)
    schema = desc["parameters"]
    assert stable(schema) == row["schema_sha256"]
    ident = "mid" if i < 6 else "eosid"
    assert row["required_identity"] == ident and schema["required"] == ["units", ident, "params"]
    params = schema["properties"]["params"]
    assert not params["additionalProperties"] and not schema["additionalProperties"]
    assert params["required"] == row["parameter_required"]
    assert set(fields) == set(params["properties"]) | {ident, "title"} == set(row["probe_values"]) == set(row["fields"])
    assert len(params["properties"]) == (5, 10, 30, 16, 28, 12, 9, 9)[i]
    probe = row["probe_values"]
    values = {"units": "mm-t-s", ident: probe[ident], "title": probe["title"],
              "params": {key: probe[key] for key in params["properties"]}}
    curves = b"".join(f"*DEFINE_CURVE\n{n}\n0,0\n1,1\n".encode() for n in (8101, 8102, 8103))
    source = tmp_path / "test.k"
    original = fixture_roundtrip.fixture().replace(b"*END", curves + b"*END")
    source.write_bytes(original)
    result = Service(Settings(tmp_path)).run_recipe(desc["reference"], values, str(source))
    assert source.read_bytes() == original and result["status"] == "succeeded"
    output = Path(result["data"]["main"])
    assert output != source and sha(output.read_bytes()) == proof["verified_outputs"][f"probe{i}"]
    deck = KeywordDeck.load(output)
    assert not deck.warnings and not deck.references(True).dangling()
    block, = deck.blocks(row["keyword"] + "_TITLE")
    assert {field.name: field.value for field in deck.fields(block)} == probe
    lines = [number for number, _ in block.data()]
    layout = deck.layout(block)
    for name, (index, columns, kind) in row["fields"].items():
        fact = fields[name]
        assert [fact["card"], fact["columns"], fact["type"]] == [index, columns, kind]
        assert fact["option"] == ("TITLE" if name == "title" else None)
        prop = (schema if name in (ident, "title") else params)["properties"][name]
        assert prop["type"] == {"int": "integer", "str": "string", "float": "number"}[kind] and "default" not in prop
        info = layout.lookup(name)
        slot = info.slot
        assert info.kind == kind and slot.token is None
        assert lines.index(slot.line) == (0 if name == "title" else index + 1)
        end = slot.offset + slot.width
        assert f"{slot.offset + 1}-{end}" == columns
        field = deck.get(block, name)
        assert field.raw.strip() and field.raw == block.lines[slot.line][slot.offset:end].rstrip("\r\n")
