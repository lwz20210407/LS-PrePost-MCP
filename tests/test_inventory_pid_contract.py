"""Q01 Part identity must survive downstream Q03/Q05 requests without any native process."""

import csv
import hashlib
import json
import os
import re
from itertools import product
from pathlib import Path

import pytest

from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.service import Service

PROOF = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/q01-inventory"
CASES = {
    "projectile": "result.ansys__example-data.result_files.d3plot_projectile",
    "bolt": "result.hu-shuhan__editOpeniGame.test.Format_Validation_Test.lsdyna.Bolt_B_Explicit",
}
PARTS = [110, 101, 120, 20]


def test_full_and_compact_reject_uncertified_title_ids_and_preserve_nonmonotone_part_ids():
    raw = (PROOF / "pid.json").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == "f5151b319d8a757f1357c5f2c8b4e98b6da241d7cd1500f7d038324261b062d0"
    receipt = json.loads(raw)
    older = json.loads((PROOF / "mcp413.json").read_bytes())["runs"]
    assert receipt["head"] == "20131ff2fbde4a017b1e871f561f9405f9fcb234" and receipt["native"] is False
    assert receipt["snapshot"] == "8aa794538b025f4505905ad3e89b9a03ebfa4a333ae306bd610fc4ce2f6401eb"
    runs = receipt["runs"]
    assert len(runs) == len({r["job_id"] for r in runs}) == len({r["sha256"] for r in runs}) == 8
    assert {(r["case"], r["profile"], r["operation"]) for r in runs} == set(
        product(CASES, ("full", "compact"), ("extract_history", "extract_field"))
    )
    files = {}
    for run in runs:
        previous = older[run["case"]]
        assert run["family_sha256"] == previous["family_sha256"]
        if run["case"] == "projectile":
            assert previous["part_id_scope"] == "unconfirmed_title_ids"
            assert run["status"] == "failed" and run["part_ids"] == [2]
            assert run["error"]["type"] == "ResultsError"
            assert "Part user IDs are unconfirmed" in run["error"]["message"]
            assert not run["artifact_sha256"] and run["checked_values"] == 0
        else:
            assert previous["part_title_mapping"] == "internal_ordinal"
            assert run["status"] == "succeeded" and run["error"] is None
            history = run["operation"] == "extract_history"
            assert run["part_ids"] == (PARTS if history else [10])
            assert run["checked_values"] == (102 * 4 if history else 784 * 6)
            assert len(run["artifact_sha256"]) == len(run["part_ids"])
            for name, digest in run["artifact_sha256"].items():
                assert re.fullmatch("[0-9a-f]{64}", digest) and files.setdefault(name, digest) == digest
    assert set(files) == {"stress.csv", *(f"part_{uid}_internal_energy.csv" for uid in PARTS)}


@pytest.mark.parametrize("case", CASES)
def test_public_part_filter_and_history_use_the_same_identity_as_result_info(tmp_path, case):
    root = os.environ.get("LSPP_CORPUS_DIR")
    if not root:
        pytest.skip("Set LSPP_CORPUS_DIR to verify Q01 Part identity against the registered public inputs")
    dyna = pytest.importorskip("lasso.dyna")
    from tools.fetch_corpus import entries, load_registry, plain_path, resolve

    source = plain_path(resolve(entries(load_registry())[CASES[case]], Path(root)))
    if source.is_dir():
        source = source / "d3plot"
    expected = json.loads((PROOF / "mcp413.json").read_bytes())["runs"][case]
    service = Service(Settings(tmp_path / "work", allowed_roots=(source.parent,)))
    arrays = dyna.D3plot(str(source)).arrays
    known = case == "bolt"
    overview = service.result_info(str(source))
    assert overview["status"] == expected["reader_status"]
    assert overview["data"]["part_id_scope"] == expected["part_id_scope"]
    assert overview["data"]["part_title_mapping"] == expected["part_title_mapping"]
    assert ("part_ids" in arrays) == known
    history = service.extract_history(str(source), "part", "internal_energy", PARTS if known else [2],
                                      units="model_energy", time_units="model_time")
    tensor = service.extract_field(str(source), "solid", "stress", state="last", stored_point=1,
                                   units="model_stress", part_ids=[10] if known else [2])
    assert not list(tmp_path.rglob("engine-result.json"))
    if not known:
        assert arrays["part_titles_ids"].tolist() == [1, 2]
        assert arrays["part_internal_energy"][-1, 1] != 0
        for result in (history, tensor):
            assert result["status"] == "failed" and not result["data"] and not result["artifacts"]
            assert "Part user IDs are unconfirmed" in result["error"]["message"]
        assert not list(tmp_path.rglob("*.csv"))
        return

    assert arrays["part_titles_ids"].tolist() == list(range(1, 8))
    pids = arrays["part_ids"].tolist()
    assert pids == [10, 20, 100, 110, 120, 101, 310]
    assert history["status"] == tensor["status"] == "succeeded"
    for uid, artifact in zip(PARTS, history["artifacts"], strict=True):
        assert artifact["metadata"]["entity_id"] == uid
        with Path(artifact["path"]).open(newline="", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        assert [float(r["time"]) for r in rows] == arrays["timesteps"].tolist()
        assert [float(r["value"]) for r in rows] == arrays["part_internal_energy"][:, pids.index(uid)].tolist()
    artifact, = tensor["artifacts"]
    assert artifact["metadata"]["part_ids"] == [10] and artifact["metadata"]["state"] == 102
    with Path(artifact["path"]).open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(line for line in stream if not line.startswith("#")))
    index = {int(uid): i for i, uid in enumerate(arrays["element_solid_ids"])}
    assert len(rows) == len(index) == 784 and {int(line["id"]) for line in rows} == set(index)
    for row in rows:
        i = index[int(row["id"])]
        assert pids[arrays["element_solid_part_indexes"][i]] == 10
        assert row["alive"] == "1" and arrays["element_solid_is_alive"][-1, i] != 0
        components = [float(row[name]) for name in ("sxx", "syy", "szz", "sxy", "syz", "szx")]
        assert components == arrays["element_solid_stress"][-1, i, 0].tolist()
