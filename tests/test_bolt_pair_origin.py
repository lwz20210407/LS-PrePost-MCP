"""The registered Bolt B source is an eight-process MPP result, with no SMP pair here."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/decisions/evidence/q06-native-binout-refresh"


def test_registered_bolt_inputs_and_mpp_outputs_are_identified_separately():
    blob = (FOLDER / "bolt-pair-source.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(blob).hexdigest() == "826ef2bf9b6105ebc35eeaf24157500ce1c211a58a670bd754c24da7500d4ea7"
    source = json.loads(blob)
    assert source["corpus"] == "mpp_binout" and source["smp_reference"] is None
    assert source["branches"]["main"] == "8e89e01394267a2b18dc314cc3b01461c5735839"
    assert source["main"]["tree"] == "746f8f9645e50f113baef8a8898fc210a6cdafee"
    assert source["main"]["files"] == 131 and source["duplicate_d3plot"]["files"] == 103
    assert source["observed_run"] == {
        "mode": "MPP", "version": "R12.1-190-gadfcdf9018", "precision": "I4R4", "processes": 8,
    }
    assert {Path(name).name for name in source["inputs"]["files"]} == {
        "bolted_connection_b.k", "control_explicit.k", "includes.k", "mainboltbexpl.k",
    }
    files = source["source_files"]
    assert files["d3hsp"]["lines"]["processors"] == 5385 and files["mes0000"]["lines"]["processors"] == 698
    binary = json.loads((FOLDER / "binary-56.json").read_bytes())
    assert {k: v["sha256"] for k, v in files.items() if k.startswith("binout")} == binary["sources"]["bolt"]
    manifest = (ROOT / "tests/corpus/manifest.yaml").read_text("utf8")
    assert "- id: mpp_binout\n  path: public-results/hu-shuhan__editOpeniGame/" in manifest
    assert source["main"]["path"] in manifest
