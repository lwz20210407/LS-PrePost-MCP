"""The 4.13 historical pilots include two successful process exits with wrong values."""

import hashlib
import json
import re
from pathlib import Path

import pytest

from examples.workflows import inventory_calibration
from ls_prepost_mcp.domain.results import lasso_backend as lb

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "docs/decisions/evidence/q01-inventory/channels.json"
EVIDENCE = json.loads(FILE.read_bytes())


def test_historical_calibration_keeps_three_distinct_native_processes():
    assert hashlib.sha256(FILE.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == (
        "adf087a13c0a8b960301fcce4fbc5709e7c8dddafaaf1bcf8ac79c8a6bda0247")
    assert EVIDENCE["native_run"] is True and EVIDENCE["counts"] == dict(nodes=24, elements=6, states=3)
    runs = EVIDENCE["runs"]
    assert [r["probe"] for r in runs] == ["id_argument", "no_separator", "separated"]
    assert len({r["job_id"] for r in runs}) == len({r["pid"] for r in runs}) == 3
    assert len({r["sha256"]["observed.json"] for r in runs}) == 3
    assert len({r["executable_sha256"] for r in runs}) == len({r["config_sha256"] for r in runs}) == 1
    for r in runs:
        assert r["returncode"] == 0 and r["graphics"] is False and r["version"] == "4.13.0.1"
        assert re.fullmatch("[0-9a-f]{40}", r["source_tree"])
        assert re.fullmatch("[0-9a-f]{32}", r["job_id"])
        assert all(re.fullmatch("[0-9a-f]{64}", v) for v in r["sha256"].values())


def test_three_distinct_channels_reject_both_aliases(tmp_path):
    pytest.importorskip("lasso.dyna")
    source = inventory_calibration.write(tmp_path / "source")
    assert {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in source.parent.iterdir()} == EVIDENCE["family"]
    arrays = lb._arrays(source)
    controls = EVIDENCE["runs"]
    for name, selectors in {"solid": ["1"], "shell": ["MIDDLE", "LOWER", "UPPER"]}.items():
        ids, _, _, history, _, effective = lb.FAMILIES[name]
        by_id, bare, correct = [run["channels"][name] for run in controls]
        assert arrays[ids].tolist() == by_id["ids"] == bare["ids"] == correct["ids"]
        assert arrays[history].shape == (3, 3, len(selectors), 3)
        for point, label in enumerate(selectors):
            eps = arrays[effective][-1, :, point].tolist()
            assert bare[f"effective_plastic_strain.{label}"] == bare[f"historyvar.{label}"] == eps
            for channel in (1, 2, 3):
                expected = arrays[history][-1, :, point, channel - 1].tolist()
                assert by_id[f"{channel}.{label}"] == bare[f"historyvar{channel}.{label}"] == eps != expected
                for sep in (" ", "#", "_", ":"):
                    assert correct[f"historyvar{sep}{channel}.{label}"] == expected
