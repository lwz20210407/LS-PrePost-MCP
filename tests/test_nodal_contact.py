"""Q06 NCFORC named channels, sides and native readback admission."""

import copy
import csv
from pathlib import Path

import numpy as np
import pytest

from examples.workflows import nodal_contact as client
from examples.workflows import nodal_contact_scl as scl
from ls_prepost_mcp.config import Settings
from ls_prepost_mcp.core.contracts import JobResult
from ls_prepost_mcp.domain.results import mpp_shards
from ls_prepost_mcp.service import Service

BRANCHES = {"master": "master_00012", "slave": "slave_12"}
IDS = {"master": [101, 202], "slave": [21, 22, 23]}
REQUEST = {"master": [202], "slave": [23, 21]}
CLOCK = [0., 0.5, 1.]


def fixture(directory, *, overlap=False, shifted=False):
    pytest.importorskip("lasso.dyna")
    from lasso.dyna.lsda_py3 import Lsda

    directory.mkdir()
    path = directory / "binout"
    file = Lsda(str(path), "w")
    for side, branch in BRANCHES.items():
        ids = [101, 22, 23] if overlap and side == "slave" else IDS[side]
        key = "/ncforc/" + branch
        file.cd(key + "/metadata", 1)
        file.write("ids", Lsda.I4, ids)
        file.write("date", Lsda.I1, list(b"generated"))
        for i, t in enumerate(CLOCK, 1):
            file.cd(key + f"/d{i:06d}", 1)
            file.write("time", Lsda.R8, [t + (0.1 if shifted and side == "slave" else 0.)])
            file.write("y_force", Lsda.R8, [uid * t * (1 if side == "master" else -1) for uid in ids])
    file.close()
    return path


def test_stored_branches_and_scattered_nodes_match_reader(tmp_path):
    source = fixture(tmp_path / "source")
    work = tmp_path / "work"
    client_files = client.family(source, lambda path: None)
    names, owner = client.branches(mpp_shards.catalog(source)["entries"], 12)
    assert names == BRANCHES and owner == "binout"
    records = client.reference(source, names, "y_force", REQUEST)
    assert records["slave"]["ids"] == [21, 23]
    assert records["slave"]["stored_columns"] == [0, 2]
    service = Service(Settings(work, allowed_roots=(source.parent,)))
    for side, record in records.items():
        job = JobResult.model_validate(service.extract_database(
            str(source), "ncforc", "y_force", "N", branch=names[side], entity_ids=record["ids"], time_units="ms"))
        info = client.verify_reader(job, work, source, "y_force", "N", "ms", record)
        assert info["nonzero"] == 2 * len(record["ids"])
        assert info["samples"] == 3 * len(record["ids"])
        assert info["registered"] == len(IDS[side])
        changed = copy.deepcopy(record)
        changed["values"][0, -1] += 0.1
        with pytest.raises(ValueError, match="differ from stored"):
            client.verify_reader(job, work, source, "y_force", "N", "ms", changed)
        with pytest.raises(ValueError, match="metadata"):
            client.verify_reader(job, work, source, "y_force", "N", "s", record)
    assert client.family(source, lambda path: None) == client_files


@pytest.mark.parametrize("changes,reason", [
    ({"overlap": True}, "both sides"),
    ({"shifted": True}, "time axes differ"),
])
def test_reject_ambiguous_cross_side_records(tmp_path, changes, reason):
    source = fixture(tmp_path / "source", **changes)
    with pytest.raises(ValueError, match=reason):
        client.reference(source, BRANCHES, "y_force", {"master": None, "slave": None})


@pytest.mark.parametrize("branches", [
    {"master_12": ["b"]},
    {"master_12": ["b"], "slave_11": ["b"]},
    {"master_12": ["b"], "slave_12": ["c"]},
    {"master_12": ["b"], "slave_12": ["b", "c"]},
    {"master_12": ["b"], "master_012": ["b"], "slave_12": ["b"]},
])
def test_missing_duplicate_or_split_contact_is_rejected(branches):
    with pytest.raises(ValueError):
        client.branches({"ncforc/" + key: value for key, value in branches.items()}, 12)


@pytest.mark.parametrize("values,wanted", [
    ([1., 2.], None), ([2, 2], None), ([0, 4], None), ([[1, 2]], None), ([3], [True]),
    ([2], [2, 2]), ([1, 2], [9]), ([3], []), ([], None), ([3_000_000_000], None),
])
def test_node_registry_is_never_inferred_by_position(values, wanted):
    with pytest.raises(ValueError):
        client.selection(np.asarray(values), wanted)


def records():
    return {side: dict(ids=list(values), registry=list(values), time=CLOCK) for side, values in IDS.items()}


def test_scl_uses_declared_contact_and_two_independent_buffers():
    script = scl.program(Path("contact-input"), 12, "y_force", records())
    assert 'SCLBinoutOpen("contact-input")' in script
    for name in ("samples.csv", "registry.csv"):
        assert script.index(f'fopen("{name}","w")') < script.index("SCLBinoutOpen(")
    assert script.count("p.cid=12;") == 2
    for side in client.SIDES:
        assert f"BINOUT_NCFORC_NUM_{side.upper()}ID" in script
        assert f"BINOUT_NCFORC_{side.upper()}_IDS" in script
    assert "BINOUT_NCFORC_FORCE_Y" in script
    assert script.count("unwritten_or_unstable_array") == 4
    assert 'fprintf(reg,"%d,1,%d\\n"' in script and 'fprintf(reg,"%d,0,%d\\n"' in script
    assert "BINOUT_RCFORC" not in script
    assert max(map(len, script.splitlines())) <= 240


@pytest.mark.parametrize("key,value", [
    ("contact", True), ("contact", 0), ("component", "x_force;exit"), ("component", "x_moment"),
    ("staged", Path("a" * 210)), ("staged", Path("bad\ninput")),
])
def test_scl_rejects_unsafe_or_unsupported_input(key, value):
    args = dict(staged=Path("contact-input"), contact=12, component="pressure", records=records())
    args[key] = value
    with pytest.raises(ValueError):
        scl.program(**args)


@pytest.mark.parametrize("replacement", [None, [13, 1, 101], [12, 0, 101], [12, 1, 202], [12, 1, 999]])
def test_registry_binds_each_node_to_one_side_and_contact(tmp_path, replacement):
    path = tmp_path / "registry.csv"
    rows = [[12, scl.SIDE[side], uid] for side in client.SIDES for uid in IDS[side]]

    def write(values):
        with path.open("w", newline="", encoding="utf8") as stream:
            csv.writer(stream).writerows([["contact", "side", "node_id"], *values])

    write(rows[::-1])
    scl.verify_registry(path, 12, records())
    write(rows[1:] + ([replacement] if replacement else []))
    with pytest.raises(ValueError):
        scl.verify_registry(path, 12, records())
